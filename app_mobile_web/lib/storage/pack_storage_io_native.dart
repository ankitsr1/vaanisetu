import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:crypto/crypto.dart';
import 'package:http/http.dart' as http;
import 'package:path_provider/path_provider.dart';

import 'pack_manager.dart';

PackStorageIo createPlatformPackStorageIo({String? overrideRootPath}) {
  return LocalFilePackStorageIo(overrideRootPath: overrideRootPath);
}

/// Resumable disk-backed PackStorageIo with streaming SHA-256 and safe .tar extraction.
class LocalFilePackStorageIo implements PackStorageIo {
  LocalFilePackStorageIo({this.overrideRootPath, http.Client? client}) : _httpClient = client;

  final String? overrideRootPath;
  final http.Client? _httpClient;
  Directory? _cachedRoot;
  final Map<String, Uri> _lastDownloadUrl = <String, Uri>{};
  final Map<String, BytesBuilder> _pendingWrite = <String, BytesBuilder>{};

  Future<Directory> resolveRootDir() async {
    if (_cachedRoot != null) return _cachedRoot!;
    final Directory dir;
    if (overrideRootPath != null && overrideRootPath!.trim().isNotEmpty) {
      dir = Directory(overrideRootPath!.trim());
    } else {
      final docs = await getApplicationDocumentsDirectory();
      dir = Directory('${docs.path}${Platform.pathSeparator}vaanisetu_packs');
    }
    if (!await dir.exists()) {
      await dir.create(recursive: true);
    }
    _cachedRoot = dir;
    return dir;
  }

  Future<Directory> resolveActiveDir() async {
    final root = await resolveRootDir();
    final active = Directory('${root.path}${Platform.pathSeparator}active');
    if (!await active.exists()) {
      await active.create(recursive: true);
    }
    return active;
  }

  Future<File> _stagingFile(String packId) async {
    final root = await resolveRootDir();
    final staging = Directory('${root.path}${Platform.pathSeparator}staging');
    if (!await staging.exists()) {
      await staging.create(recursive: true);
    }
    final safeId = packId.replaceAll(RegExp(r'[^a-zA-Z0-9_.-]'), '_');
    return File('${staging.path}${Platform.pathSeparator}$safeId.part');
  }

  Future<Directory> _packTargetDir(String packId) async {
    final active = await resolveActiveDir();
    final safeId = packId.replaceAll(RegExp(r'[^a-zA-Z0-9_.-]'), '_');
    return Directory('${active.path}${Platform.pathSeparator}$safeId');
  }

  @override
  Future<List<String>> listInstalledPackIds() async {
    final active = await resolveActiveDir();
    if (!await active.exists()) return const <String>[];
    final out = <String>[];
    await for (final entity in active.list(followLinks: false)) {
      if (entity is Directory) {
        final marker = File('${entity.path}${Platform.pathSeparator}.verified');
        if (await marker.exists()) {
          final name = entity.uri.pathSegments.where((s) => s.isNotEmpty).last;
          out.add(name);
        }
      }
    }
    return out;
  }

  @override
  Future<Stream<List<int>>> openRangeDownload(Uri url, {required int startByte}) async {
    final client = _httpClient ?? http.Client();
    final req = http.Request('GET', url);
    if (startByte > 0) {
      req.headers['Range'] = 'bytes=$startByte-';
    }
    final streamed = await client.send(req).timeout(const Duration(seconds: 60));
    if (streamed.statusCode != 200 && streamed.statusCode != 206) {
      throw HttpException('CDN HTTP ${streamed.statusCode} while downloading $url', uri: url);
    }
    // If CDN ignores Range and returns full 200 OK payload, wipe old .part before writing.
    if (startByte > 0 && streamed.statusCode == 200) {
      final matches = _lastDownloadUrl.entries
          .where((e) => e.value == url)
          .map((e) => e.key)
          .toList(growable: false);
      for (final id in matches) {
        final part = await _stagingFile(id);
        if (await part.exists()) {
          await part.delete();
        }
      }
    }
    return streamed.stream;
  }

  @override
  void noteDownloadUri(String packId, Uri url) {
    _lastDownloadUrl[packId] = url;
  }

  @override
  Future<void> appendChunk(String packId, Uint8List chunk) async {
    final file = await _stagingFile(packId);
    final raf = await file.open(mode: FileMode.append);
    try {
      await raf.writeFrom(chunk);
    } finally {
      await raf.close();
    }
  }

  @override
  Future<int> existingByteLength(String packId) async {
    final part = await _stagingFile(packId);
    if (await part.exists()) {
      return part.length();
    }
    return 0;
  }

  @override
  Future<Uint8List> readAllBytes(String packId) async {
    final part = await _stagingFile(packId);
    if (await part.exists()) {
      return part.readAsBytes();
    }
    return _pendingWrite[packId]?.toBytes() ?? Uint8List(0);
  }

  @override
  Future<String> computeStagingSha256Hex(String packId) async {
    final part = await _stagingFile(packId);
    if (!await part.exists()) {
      return '';
    }
    final digest = await sha256.bind(part.openRead()).first;
    return digest.toString();
  }

  @override
  Future<void> activateVerifiedPack(String packId) async {
    final part = await _stagingFile(packId);
    if (!await part.exists()) {
      throw StateError('Missing verified staging file for $packId');
    }
    final destDir = await _packTargetDir(packId);
    if (await destDir.exists()) {
      await destDir.delete(recursive: true);
    }
    await destDir.create(recursive: true);

    final urlPath = _lastDownloadUrl[packId]?.path ?? '';
    final isTar = urlPath.toLowerCase().endsWith('.tar') || await _looksLikePosixTar(part);
    if (isTar) {
      await extractSafePosixTar(part, destDir);
      await part.delete();
    } else {
      final rawName = urlPath.isNotEmpty
          ? urlPath.split('/').where((s) => s.isNotEmpty).last
          : '$packId.bin';
      final safeName = rawName.replaceAll(RegExp(r'[^a-zA-Z0-9._-]'), '_');
      await part.rename('${destDir.path}${Platform.pathSeparator}$safeName');
    }
    final marker = File('${destDir.path}${Platform.pathSeparator}.verified');
    await marker.writeAsString(DateTime.now().toUtc().toIso8601String(), flush: true);
  }

  @override
  Future<void> deletePackFiles(String packId) async {
    final part = await _stagingFile(packId);
    if (await part.exists()) {
      await part.delete();
    }
    final destDir = await _packTargetDir(packId);
    if (await destDir.exists()) {
      await destDir.delete(recursive: true);
    }
  }

  static Future<bool> _looksLikePosixTar(File file) async {
    final len = await file.length();
    if (len < 512) return false;
    final raf = await file.open(mode: FileMode.read);
    try {
      await raf.setPosition(257);
      final magic = await raf.read(5);
      return utf8.decode(magic, allowMalformed: true) == 'ustar';
    } finally {
      await raf.close();
    }
  }

  /// Safe pure-Dart ustar extractor preventing CWE-22 path traversal outside [destDir].
  static Future<void> extractSafePosixTar(File tarFile, Directory destDir) async {
    final resolvedRoot = destDir.resolveSymbolicLinksSync();
    final raf = await tarFile.open(mode: FileMode.read);
    try {
      while (true) {
        final header = await raf.read(512);
        if (header.length < 512) break;
        if (header.every((b) => b == 0)) break;

        final rawName = _readTarString(header, 0, 100);
        final prefix = _readTarString(header, 345, 155);
        final fullName = prefix.isNotEmpty ? '$prefix/$rawName' : rawName;
        final sizeOctal = _readTarString(header, 124, 12);
        final size = int.tryParse(sizeOctal, radix: 8) ?? 0;
        final typeFlag = header[156];

        if (fullName.startsWith('/') || fullName.contains('..')) {
          throw FormatException('Blocked unsafe tar member path: $fullName');
        }
        // Skip symlinks ('2') & hardlinks ('1') cleanly.
        final normalizedRel = fullName
            .replaceAll('\\', '/')
            .split('/')
            .where((p) => p.isNotEmpty && p != '.')
            .toList(growable: false);

        final paddedBlocks = ((size + 511) ~/ 512) * 512;
        if (typeFlag == 53 || fullName.endsWith('/')) {
          if (normalizedRel.isNotEmpty) {
            final dir = Directory('$resolvedRoot${Platform.pathSeparator}${normalizedRel.join(Platform.pathSeparator)}');
            if (!await dir.exists()) {
              await dir.create(recursive: true);
            }
          }
          if (paddedBlocks > 0) {
            await raf.setPosition((await raf.position()) + paddedBlocks);
          }
          continue;
        }

        if (typeFlag != 0 && typeFlag != 48) {
          if (paddedBlocks > 0) {
            await raf.setPosition((await raf.position()) + paddedBlocks);
          }
          continue;
        }

        if (normalizedRel.isEmpty) {
          if (paddedBlocks > 0) {
            await raf.setPosition((await raf.position()) + paddedBlocks);
          }
          continue;
        }

        final targetPath =
            '$resolvedRoot${Platform.pathSeparator}${normalizedRel.join(Platform.pathSeparator)}';
        final outFile = File(targetPath);
        await outFile.parent.create(recursive: true);
        final sink = outFile.openWrite();
        var remaining = size;
        while (remaining > 0) {
          final toRead = remaining > 65536 ? 65536 : remaining;
          final chunk = await raf.read(toRead);
          if (chunk.isEmpty) break;
          sink.add(chunk);
          remaining -= chunk.length;
        }
        await sink.flush();
        await sink.close();

        final skip = paddedBlocks - size;
        if (skip > 0) {
          await raf.setPosition((await raf.position()) + skip);
        }
      }
    } finally {
      await raf.close();
    }
  }

  static String _readTarString(List<int> buf, int offset, int length) {
    final slice = buf.sublist(offset, offset + length);
    final nulIdx = slice.indexOf(0);
    final trimmed = nulIdx >= 0 ? slice.sublist(0, nulIdx) : slice;
    return utf8.decode(trimmed, allowMalformed: true).trim();
  }
}
