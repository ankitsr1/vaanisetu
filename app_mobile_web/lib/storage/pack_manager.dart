import 'dart:convert';
import 'dart:typed_data';

import 'package:crypto/crypto.dart';
import 'package:http/http.dart' as http;

import '../models/s2s_models.dart';

enum PackCategory {
  all('all', 'All Packs', 'All Packs'),
  translation('translation', 'Translation · CT2 INT8', 'Translation Packs (CT2 INT8)'),
  asr('asr', 'Speech Recognition', 'Offline Speech Recognition'),
  voice('voice', 'Offline Voices', 'Offline Voices (Mithi / Indic-Speak)');

  const PackCategory(this.id, this.chipLabel, this.sectionTitle);
  final String id;
  final String chipLabel;
  final String sectionTitle;

  static PackCategory categoryForPack(EdgePack pack) {
    final role = pack.role.trim().toLowerCase();
    if (role == 'mt') return PackCategory.translation;
    if (role == 'tts') return PackCategory.voice;
    return PackCategory.asr;
  }
}

/// Abstract file writer + HTTP byte fetcher so PackManager works identically in CI and device IO.
abstract class PackStorageIo {
  Future<Stream<List<int>>> openRangeDownload(Uri url, {required int startByte});
  Future<void> appendChunk(String packId, Uint8List chunk);
  Future<int> existingByteLength(String packId);
  Future<Uint8List> readAllBytes(String packId);
  Future<void> activateVerifiedPack(String packId);
  Future<void> deletePackFiles(String packId);
  void noteDownloadUri(String packId, Uri url) {}
  Future<List<String>> listInstalledPackIds() async => const <String>[];
  Future<String> computeStagingSha256Hex(String packId) async =>
      sha256.convert(await readAllBytes(packId)).toString();
}

class InMemoryPackStorageIo implements PackStorageIo {
  final Map<String, BytesBuilder> _staging = <String, BytesBuilder>{};
  final Map<String, Uint8List> _active = <String, Uint8List>{};
  final Map<Uri, Uint8List> remotePayloads = <Uri, Uint8List>{};

  bool isActivated(String packId) => _active.containsKey(packId);

  @override
  Future<Stream<List<int>>> openRangeDownload(Uri url, {required int startByte}) async {
    final full = remotePayloads[url] ?? Uint8List(0);
    final slice = startByte >= full.length ? Uint8List(0) : Uint8List.sublistView(full, startByte);
    const chunkSize = 1024;
    final chunks = <List<int>>[];
    for (var offset = 0; offset < slice.length; offset += chunkSize) {
      final end = (offset + chunkSize).clamp(0, slice.length);
      chunks.add(slice.sublist(offset, end));
    }
    return Stream<List<int>>.fromIterable(chunks);
  }

  @override
  Future<void> appendChunk(String packId, Uint8List chunk) async {
    _staging.putIfAbsent(packId, BytesBuilder.new).add(chunk);
  }

  @override
  Future<int> existingByteLength(String packId) async {
    final active = _active[packId];
    if (active != null) return active.length;
    return _staging[packId]?.length ?? 0;
  }

  @override
  Future<Uint8List> readAllBytes(String packId) async {
    return _staging[packId]?.toBytes() ?? _active[packId] ?? Uint8List(0);
  }

  @override
  Future<void> activateVerifiedPack(String packId) async {
    final bytes = _staging.remove(packId)?.toBytes();
    if (bytes != null) {
      _active[packId] = bytes;
    }
  }

  @override
  void noteDownloadUri(String packId, Uri url) {}

  @override
  Future<List<String>> listInstalledPackIds() async => _active.keys.toList(growable: false);

  @override
  Future<String> computeStagingSha256Hex(String packId) async =>
      sha256.convert(await readAllBytes(packId)).toString();

  @override
  Future<void> deletePackFiles(String packId) async {
    _staging.remove(packId);
    _active.remove(packId);
  }
}

class PackVerificationException implements Exception {
  PackVerificationException(this.message);
  final String message;

  @override
  String toString() => 'PackVerificationException: $message';
}

/// Manages Hugging Face CDN pack downloads, Wi-Fi-only gating, SHA-256 verification & removal.
class PackManagerService {
  PackManagerService({
    required PackStorageIo storageIo,
    this.wifiOnly = true,
  }) : _io = storageIo;

  final PackStorageIo _io;
  bool wifiOnly;
  final Map<String, EdgePack> _installed = <String, EdgePack>{};
  final Map<String, double> downloadProgress = <String, double>{};

  Set<String> get installedPackIds => _installed.keys.toSet();
  int get installedTotalBytes => _installed.values.fold<int>(0, (sum, p) => sum + p.sizeBytes);

  static String computeSha256Hex(Uint8List bytes) => sha256.convert(bytes).toString();

  Future<void> restoreInstalledPacks(List<EdgePack> catalog) async {
    final activeIds = await _io.listInstalledPackIds();
    if (activeIds.isEmpty) return;
    final byId = <String, EdgePack>{for (final p in catalog) p.packId: p};
    for (final id in activeIds) {
      final pack = byId[id];
      if (pack != null) {
        _installed[id] = pack;
        downloadProgress[id] = 1.0;
      }
    }
  }

  static List<EdgePack> parseManifestJson(String rawJson) {
    final decoded = jsonDecode(rawJson) as Map<String, dynamic>;
    final list = (decoded['packs'] as List<dynamic>?) ?? const <dynamic>[];
    return list.map((e) => EdgePack.fromJson(e as Map<String, dynamic>)).toList(growable: false);
  }

  static Map<PackCategory, List<EdgePack>> groupPacksByCategory(List<EdgePack> packs) {
    final grouped = <PackCategory, List<EdgePack>>{
      PackCategory.translation: <EdgePack>[],
      PackCategory.asr: <EdgePack>[],
      PackCategory.voice: <EdgePack>[],
    };
    for (final pack in packs) {
      grouped[PackCategory.categoryForPack(pack)]!.add(pack);
    }
    return grouped;
  }

  static String compatibilityLabel(
    EdgePack pack, {
    required double deviceRamGb,
    required bool isWebPlatform,
  }) {
    if (isWebPlatform) {
      return 'Android/iOS Offline Pack';
    }
    if (deviceRamGb >= pack.minRamGb) {
      return 'Ready for your device';
    }
    return 'Needs ${pack.minRamGb.toStringAsFixed(0)} GB+ RAM';
  }

  /// Refreshes the pack catalog from the configured backend `/v1/edge/packs` or HF Hub CDN.
  static Future<List<EdgePack>?> fetchRemoteCatalog({
    String? backendBaseUrl,
    http.Client? client,
  }) async {
    final httpClient = client ?? http.Client();
    final ownsClient = client == null;
    try {
      final candidates = <Uri>[];
      final cleaned = (backendBaseUrl ?? '').trim();
      if (cleaned.isNotEmpty) {
        final parsed = Uri.tryParse(cleaned);
        if (parsed != null && parsed.host.isNotEmpty) {
          final httpScheme = (parsed.scheme == 'wss' || parsed.scheme == 'https') ? 'https' : 'http';
          candidates.add(parsed.replace(scheme: httpScheme, path: '/v1/edge/packs', queryParameters: const {}));
        }
      }
      candidates.add(Uri.parse(kHfEdgePacksManifestUrl));
      candidates.add(Uri.parse(kLegacyHfEdgePacksManifestUrl));

      for (final uri in candidates) {
        try {
          final resp = await httpClient.get(uri).timeout(const Duration(seconds: 6));
          if (resp.statusCode == 200 && resp.body.trim().isNotEmpty) {
            final parsed = parseManifestJson(resp.body);
            if (parsed.isNotEmpty) {
              return parsed;
            }
          }
        } catch (_) {
          // Try next source cleanly without crashing UI
        }
      }
      return null;
    } finally {
      if (ownsClient) {
        httpClient.close();
      }
    }
  }

  /// Downloads via Hugging Face Hub CDN with resume offset, verifying SHA-256 before activation.
  /// Automatically deletes corrupted downloads and throws [PackVerificationException].
  Future<void> downloadAndVerifyPack(
    EdgePack pack, {
    required bool isOnWifi,
    void Function(double progress)? onProgress,
  }) async {
    if (wifiOnly && !isOnWifi) {
      throw StateError('Wi-Fi-only mode enabled; connect to Wi-Fi or disable the guard to download.');
    }
    if (!pack.downloadUrl.startsWith('https://')) {
      throw ArgumentError('Only HTTPS CDN URLs are allowed: ${pack.downloadUrl}');
    }
    if (pack.license.toUpperCase().contains('CC-BY-NC')) {
      throw StateError('Blocked non-commercial pack license: ${pack.license}');
    }

    final url = Uri.parse(pack.downloadUrl);
    _io.noteDownloadUri(pack.packId, url);
    final offset = await _io.existingByteLength(pack.packId);
    var received = offset;
    final stream = await _io.openRangeDownload(url, startByte: offset);
    await for (final chunk in stream) {
      final bytes = Uint8List.fromList(chunk);
      await _io.appendChunk(pack.packId, bytes);
      received += bytes.length;
      final progress = pack.sizeBytes > 0 ? (received / pack.sizeBytes).clamp(0.0, 1.0) : 1.0;
      downloadProgress[pack.packId] = progress;
      onProgress?.call(progress);
    }

    final actualSha = await _io.computeStagingSha256Hex(pack.packId);
    if (actualSha.toLowerCase() != pack.sha256.toLowerCase()) {
      await _io.deletePackFiles(pack.packId);
      downloadProgress.remove(pack.packId);
      throw PackVerificationException(
        'SHA-256 mismatch for ${pack.packId}: expected ${pack.sha256}, got $actualSha',
      );
    }

    await _io.activateVerifiedPack(pack.packId);
    _installed[pack.packId] = pack;
    downloadProgress[pack.packId] = 1.0;
  }

  Future<void> deletePack(String packId) async {
    await _io.deletePackFiles(packId);
    _installed.remove(packId);
    downloadProgress.remove(packId);
  }
}
