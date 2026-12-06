import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:http/http.dart' as http;

import '../edge/hardware_router.dart';
import '../storage/app_settings.dart';

/// Pluggable WebSocket transport abstraction (backed by WebSocketChannel in app, mockable in tests).
abstract class S2STransport {
  Stream<dynamic> get incomingMessages;
  void sendText(String jsonText);
  void sendBinary(Uint8List pcm16Bytes);
  Future<void> close();
}

class MockS2STransport implements S2STransport {
  final StreamController<dynamic> _inbound = StreamController<dynamic>.broadcast();
  final List<String> sentTextFrames = <String>[];
  final List<Uint8List> sentBinaryFrames = <Uint8List>[];
  bool closed = false;

  void emitServerJson(Map<String, dynamic> payload) => _inbound.add(jsonEncode(payload));
  void emitServerPcm16(Uint8List audioBytes) => _inbound.add(audioBytes);

  @override
  Stream<dynamic> get incomingMessages => _inbound.stream;

  @override
  void sendText(String jsonText) => sentTextFrames.add(jsonText);

  @override
  void sendBinary(Uint8List pcm16Bytes) => sentBinaryFrames.add(pcm16Bytes);

  @override
  Future<void> close() async {
    closed = true;
    await _inbound.close();
  }
}

enum BackendWarmState {
  idle,
  waking,
  ready,
  offline,
}

class HealthProbeResult {
  const HealthProbeResult({
    required this.reachable,
    this.rttMs,
    this.brand,
    this.version,
    this.error,
  });

  final bool reachable;
  final int? rttMs;
  final String? brand;
  final String? version;
  final String? error;
}

class VoiceNoteTranslationResult {
  const VoiceNoteTranslationResult({
    required this.filename,
    required this.srcLang,
    required this.tgtLang,
    required this.asrText,
    required this.translatedText,
    required this.audioBytes,
    required this.sampleRate,
    required this.durationSec,
    required this.totalMs,
  });

  final String filename;
  final String srcLang;
  final String tgtLang;
  final String asrText;
  final String translatedText;
  final Uint8List audioBytes;
  final int sampleRate;
  final double durationSec;
  final double totalMs;

  factory VoiceNoteTranslationResult.fromJson(Map<String, dynamic> json) {
    final b64 = (json['audio_b64'] as String?) ?? '';
    return VoiceNoteTranslationResult(
      filename: (json['filename'] as String?) ?? 'voice_note.wav',
      srcLang: (json['src_lang'] as String?) ?? 'auto',
      tgtLang: (json['tgt_lang'] as String?) ?? 'hi',
      asrText: (json['asr_text'] as String?) ?? '',
      translatedText: (json['translated_text'] as String?) ?? '',
      audioBytes: b64.isNotEmpty ? base64Decode(b64) : Uint8List(0),
      sampleRate: (json['sample_rate'] as num?)?.toInt() ?? 24000,
      durationSec: (json['duration_sec'] as num?)?.toDouble() ?? 0.0,
      totalMs: (json['total_ms'] as num?)?.toDouble() ?? 0.0,
    );
  }
}

class TurnMetricsSummary {
  const TurnMetricsSummary({
    required this.asrMs,
    required this.mtMs,
    required this.ttsMs,
    required this.ttfaMs,
    this.profile = 'cloud_l4',
    this.domain = 'general',
  });

  final double asrMs;
  final double mtMs;
  final double ttsMs;
  final double ttfaMs;
  final String profile;
  final String domain;
}

/// Streaming client speaking exact /v1/s2s/stream JSON + binary PCM16 protocol with RTT failover.
class S2SWebSocketClient {
  S2SWebSocketClient({
    required this.transport,
    void Function(Uint8List pcm24k)? onAudioChunk,
    void Function(String detectedLang, double confidence)? onLid,
    void Function(String srcText, String lang)? onAsr,
    void Function(String tgtText, String tgtFlores)? onMt,
    void Function(double rttMs, bool shouldFailoverToEdge)? onRttUpdate,
    void Function(TurnMetricsSummary metrics)? onMetrics,
    void Function()? onBargeInAck,
    void Function(String message)? onIdleTimeout,
    void Function(String code, String message)? onError,
  })  : _onAudioChunk = onAudioChunk,
        _onLid = onLid,
        _onAsr = onAsr,
        _onMt = onMt,
        _onRttUpdate = onRttUpdate,
        _onMetrics = onMetrics,
        _onBargeInAck = onBargeInAck,
        _onIdleTimeout = onIdleTimeout,
        _onError = onError {
    _sub = transport.incomingMessages.listen(
      _handleFrame,
      onError: (Object err) => _onError?.call('ws_stream_error', err.toString()),
    );
  }

  final S2STransport transport;
  final void Function(Uint8List pcm24k)? _onAudioChunk;
  final void Function(String detectedLang, double confidence)? _onLid;
  final void Function(String srcText, String lang)? _onAsr;
  final void Function(String tgtText, String tgtFlores)? _onMt;
  final void Function(double rttMs, bool shouldFailoverToEdge)? _onRttUpdate;
  final void Function(TurnMetricsSummary metrics)? _onMetrics;
  final void Function()? _onBargeInAck;
  final void Function(String message)? _onIdleTimeout;
  final void Function(String code, String message)? _onError;

  late final StreamSubscription<dynamic> _sub;
  double rollingRttMs = 80.0;
  bool autoEdgeFailoverTriggered = false;

  static final Set<String> _warmedBaseUris = <String>{};

  static void resetWarmupCacheForTest() => _warmedBaseUris.clear();

  static Uri buildStreamUri({
    required String baseUrl,
    String? hometown,
    String? targetLang,
    String speaker = 'auto',
    String tone = 'natural',
    String domain = 'general',
    String asrMode = 'transcribe',
    String? apiKey,
  }) {
    final parsed = Uri.parse(baseUrl.trim());
    final wsScheme = parsed.scheme == 'https' || parsed.scheme == 'wss' ? 'wss' : 'ws';
    final query = <String, String>{
      'speaker': speaker,
      'tone': tone,
      'domain': domain,
      'asr_mode': asrMode,
    };
    if (hometown != null && hometown.trim().isNotEmpty) {
      query['hometown'] = hometown.trim();
    } else if (targetLang != null && targetLang.trim().isNotEmpty) {
      query['target_lang'] = targetLang.trim();
    }
    if (apiKey != null && apiKey.trim().isNotEmpty) {
      query['token'] = apiKey.trim();
    }
    return parsed.replace(scheme: wsScheme, path: '/v1/s2s/stream', queryParameters: query);
  }

  static Uri? normalizeHttpBaseUri(String rawUrl) {
    final sanitized = AppSettingsStore.sanitizeBackendUrl(rawUrl);
    if (sanitized.isEmpty) return null;
    final parsed = Uri.tryParse(sanitized);
    if (parsed == null || parsed.host.isEmpty) return null;
    final httpScheme = (parsed.scheme == 'wss' || parsed.scheme == 'https') ? 'https' : 'http';
    return Uri(
      scheme: httpScheme,
      host: parsed.host,
      port: parsed.hasPort ? parsed.port : null,
    );
  }

  static Future<HealthProbeResult> probeServerHealth(
    String baseUrl, {
    String? apiKey,
    http.Client? client,
  }) async {
    final baseUri = normalizeHttpBaseUri(baseUrl);
    if (baseUri == null) {
      return const HealthProbeResult(
        reachable: false,
        error: 'Enter a valid server URL (e.g. wss://your-tunnel.trycloudflare.com).',
      );
    }
    final httpClient = client ?? http.Client();
    final ownsClient = client == null;
    final watch = Stopwatch()..start();
    try {
      final headers = <String, String>{};
      if (apiKey != null && apiKey.trim().isNotEmpty) {
        headers['X-API-Key'] = apiKey.trim();
      }
      var activeBaseUri = baseUri;
      Future<http.Response> hitHealth(Uri target) => httpClient
          .get(target.replace(path: '/health'), headers: headers)
          .timeout(const Duration(seconds: 6));

      http.Response resp;
      try {
        resp = await hitHealth(activeBaseUri);
      } catch (err) {
        if (ownsClient && AppSettingsStore.isEphemeralQuickTunnelUrl(baseUrl)) {
          final fresh = await AppSettingsStore.refreshActiveBackendFromKv();
          final freshUri = fresh != null ? normalizeHttpBaseUri(fresh) : null;
          if (freshUri != null && freshUri.toString() != activeBaseUri.toString()) {
            activeBaseUri = freshUri;
            resp = await hitHealth(activeBaseUri);
          } else {
            rethrow;
          }
        } else {
          rethrow;
        }
      }
      if (ownsClient &&
          (resp.statusCode == 502 || resp.statusCode == 503 || resp.statusCode == 530) &&
          AppSettingsStore.isEphemeralQuickTunnelUrl(activeBaseUri.toString())) {
        final fresh = await AppSettingsStore.refreshActiveBackendFromKv();
        final freshUri = fresh != null ? normalizeHttpBaseUri(fresh) : null;
        if (freshUri != null && freshUri.toString() != activeBaseUri.toString()) {
          activeBaseUri = freshUri;
          resp = await hitHealth(activeBaseUri);
        }
      }
      watch.stop();
      if (resp.statusCode != 200) {
        return HealthProbeResult(
          reachable: false,
          rttMs: watch.elapsedMilliseconds,
          error: 'Server returned HTTP ${resp.statusCode}',
        );
      }
      final data = jsonDecode(resp.body) as Map<String, dynamic>;
      return HealthProbeResult(
        reachable: data['status'] == 'ok',
        rttMs: watch.elapsedMilliseconds,
        brand: data['brand'] as String?,
        version: data['version'] as String?,
      );
    } catch (err) {
      watch.stop();
      return HealthProbeResult(
        reachable: false,
        rttMs: watch.elapsedMilliseconds,
        error: AppSettingsStore.friendlyNetworkMessage(err),
      );
    } finally {
      if (ownsClient) {
        httpClient.close();
      }
    }
  }

  static Future<HealthProbeResult> probeServerWarmup(
    String baseUrl, {
    String? apiKey,
    http.Client? client,
    Duration timeout = const Duration(seconds: 45),
  }) async {
    final baseUri = normalizeHttpBaseUri(baseUrl);
    if (baseUri == null) {
      return const HealthProbeResult(
        reachable: false,
        error: 'No server URL configured.',
      );
    }
    final originKey = '${baseUri.toString()}::${apiKey?.trim() ?? ''}';
    if (client == null && _warmedBaseUris.contains(originKey)) {
      return probeServerHealth(baseUrl, apiKey: apiKey);
    }
    final httpClient = client ?? http.Client();
    final ownsClient = client == null;
    final watch = Stopwatch()..start();
    try {
      final headers = <String, String>{};
      if (apiKey != null && apiKey.trim().isNotEmpty) {
        headers['X-API-Key'] = apiKey.trim();
      }
      var activeBaseUri = baseUri;
      Future<http.Response> doWarmOrHealth(Uri target) async {
        var r = await httpClient
            .get(target.replace(path: '/warmup'), headers: headers)
            .timeout(timeout);
        if (r.statusCode == 404 || r.statusCode == 429) {
          if (client == null && r.statusCode == 429) {
            _warmedBaseUris.add('${target.toString()}::${apiKey?.trim() ?? ''}');
          }
          r = await httpClient
              .get(target.replace(path: '/health'), headers: headers)
              .timeout(timeout);
        }
        return r;
      }

      http.Response resp;
      try {
        resp = await doWarmOrHealth(activeBaseUri);
      } catch (err) {
        if (ownsClient && AppSettingsStore.isEphemeralQuickTunnelUrl(baseUrl)) {
          final fresh = await AppSettingsStore.refreshActiveBackendFromKv();
          final freshUri = fresh != null ? normalizeHttpBaseUri(fresh) : null;
          if (freshUri != null && freshUri.toString() != activeBaseUri.toString()) {
            activeBaseUri = freshUri;
            resp = await doWarmOrHealth(activeBaseUri);
          } else {
            rethrow;
          }
        } else {
          rethrow;
        }
      }
      if (ownsClient &&
          (resp.statusCode == 502 || resp.statusCode == 503 || resp.statusCode == 530) &&
          AppSettingsStore.isEphemeralQuickTunnelUrl(activeBaseUri.toString())) {
        final fresh = await AppSettingsStore.refreshActiveBackendFromKv();
        final freshUri = fresh != null ? normalizeHttpBaseUri(fresh) : null;
        if (freshUri != null && freshUri.toString() != activeBaseUri.toString()) {
          activeBaseUri = freshUri;
          resp = await doWarmOrHealth(activeBaseUri);
        }
      }
      watch.stop();
      if (resp.statusCode != 200) {
        return HealthProbeResult(
          reachable: false,
          rttMs: watch.elapsedMilliseconds,
          error: 'Server returned HTTP ${resp.statusCode}',
        );
      }
      final data = jsonDecode(resp.body) as Map<String, dynamic>;
      final status = (data['status'] as String?) ?? '';
      final reachable = status == 'ready' || status == 'warm' || status == 'ok';
      if (client == null && reachable) {
        _warmedBaseUris.add('${activeBaseUri.toString()}::${apiKey?.trim() ?? ''}');
      }
      return HealthProbeResult(
        reachable: reachable,
        rttMs: watch.elapsedMilliseconds,
        brand: data['brand'] as String?,
        version: data['version'] as String?,
      );
    } catch (err) {
      watch.stop();
      return HealthProbeResult(
        reachable: false,
        rttMs: watch.elapsedMilliseconds,
        error: AppSettingsStore.friendlyNetworkMessage(err),
      );
    } finally {
      if (ownsClient) {
        httpClient.close();
      }
    }
  }

  static Future<bool> submitPreferenceFeedback({
    required String baseUrl,
    required String srcLang,
    required String tgtLang,
    required String srcText,
    required String mtText,
    required String vote,
    String engineTier = 'CLOUD_STREAMING',
    String tone = 'natural',
    String? correctedText,
    String? apiKey,
    http.Client? client,
  }) async {
    final baseUri = normalizeHttpBaseUri(baseUrl);
    if (baseUri == null) return false;
    final httpClient = client ?? http.Client();
    final ownsClient = client == null;
    try {
      final headers = <String, String>{'Content-Type': 'application/json'};
      if (apiKey != null && apiKey.trim().isNotEmpty) {
        headers['X-API-Key'] = apiKey.trim();
      }
      final body = jsonEncode(<String, dynamic>{
        'src_lang': srcLang,
        'tgt_lang': tgtLang,
        'asr_text': srcText,
        'mt_text': mtText,
        'rating': vote,
        'engine_tier': engineTier,
        'tone': tone,
        if (correctedText != null && correctedText.trim().isNotEmpty)
          'corrected_mt_text': correctedText.trim(),
      });
      final resp = await httpClient
          .post(baseUri.replace(path: '/v1/feedback/preference'), headers: headers, body: body)
          .timeout(const Duration(seconds: 6));
      return resp.statusCode == 200;
    } catch (_) {
      return false;
    } finally {
      if (ownsClient) {
        httpClient.close();
      }
    }
  }

  static Future<VoiceNoteTranslationResult> translateAudioFile({
    required String baseUrl,
    required Uint8List bytes,
    required String filename,
    String targetLang = 'hi',
    String hometown = '',
    String srcLang = 'auto',
    String tone = 'natural',
    String domain = 'general',
    String? apiKey,
    http.Client? client,
    Duration timeout = const Duration(seconds: 45),
  }) async {
    final baseUri = normalizeHttpBaseUri(baseUrl);
    if (baseUri == null) {
      throw const FormatException('Configure a valid VaaniSetu backend URL first.');
    }
    final httpClient = client ?? http.Client();
    final ownsClient = client == null;
    try {
      Future<http.Response> sendTo(Uri targetBase) async {
        final uri = targetBase.replace(path: '/v1/s2s/translate-audio');
        final request = http.MultipartRequest('POST', uri);
        if (apiKey != null && apiKey.trim().isNotEmpty) {
          request.headers['X-API-Key'] = apiKey.trim();
        }
        request.fields['target_lang'] = targetLang;
        request.fields['hometown'] = hometown;
        request.fields['src_lang'] = srcLang;
        request.fields['tone'] = tone;
        request.fields['domain'] = domain;
        request.fields['response_format'] = 'json';
        request.files.add(
          http.MultipartFile.fromBytes('file', bytes, filename: filename),
        );
        final streamed = await httpClient.send(request).timeout(timeout);
        return http.Response.fromStream(streamed).timeout(timeout);
      }

      http.Response resp;
      try {
        resp = await sendTo(baseUri);
        if (ownsClient &&
            (resp.statusCode == 502 || resp.statusCode == 503 || resp.statusCode == 530) &&
            baseUri.host.contains('trycloudflare.com')) {
          final refreshed = await AppSettingsStore.refreshActiveBackendFromKv();
          final retryBase = refreshed == null ? null : normalizeHttpBaseUri(refreshed);
          if (retryBase != null && retryBase.host != baseUri.host) {
            resp = await sendTo(retryBase);
          }
        }
      } catch (err) {
        if (ownsClient && baseUri.host.contains('trycloudflare.com')) {
          final refreshed = await AppSettingsStore.refreshActiveBackendFromKv();
          final retryBase = refreshed == null ? null : normalizeHttpBaseUri(refreshed);
          if (retryBase != null && retryBase.host != baseUri.host) {
            resp = await sendTo(retryBase);
          } else {
            throw FormatException(AppSettingsStore.friendlyNetworkMessage(err));
          }
        } else {
          throw FormatException(AppSettingsStore.friendlyNetworkMessage(err));
        }
      }

      final bodyText = utf8.decode(resp.bodyBytes, allowMalformed: true);
      if (resp.statusCode != 200) {
        String detail = 'Server returned HTTP ${resp.statusCode}';
        try {
          final errJson = jsonDecode(bodyText);
          if (errJson is Map<String, dynamic> && errJson['detail'] != null) {
            detail = errJson['detail'].toString();
          }
        } catch (_) {}
        throw FormatException(detail);
      }
      final payload = jsonDecode(bodyText) as Map<String, dynamic>;
      return VoiceNoteTranslationResult.fromJson(payload);
    } on FormatException {
      rethrow;
    } catch (err) {
      throw FormatException(AppSettingsStore.friendlyNetworkMessage(err));
    } finally {
      if (ownsClient) {
        httpClient.close();
      }
    }
  }

  void sendPcm16Frame(Uint8List pcm16Bytes) {
    transport.sendBinary(pcm16Bytes);
  }

  void sendConfig({
    String? hometown,
    String? targetLang,
    String speaker = 'auto',
    String tone = 'natural',
    String domain = 'general',
    String asrMode = 'transcribe',
  }) {
    final payload = <String, dynamic>{
      'type': 'config',
      'speaker': speaker,
      'tone': tone,
      'domain': domain,
      'asr_mode': asrMode,
    };
    if (hometown != null && hometown.isNotEmpty) payload['hometown'] = hometown;
    if (targetLang != null && targetLang.isNotEmpty) payload['target_lang'] = targetLang;
    transport.sendText(jsonEncode(payload));
  }

  void sendFlush() {
    transport.sendText(jsonEncode(<String, String>{'type': 'flush'}));
  }

  void sendBargeIn() {
    transport.sendText(jsonEncode(<String, String>{'type': 'barge_in'}));
  }

  void recordMeasuredRtt(double rttMs) {
    rollingRttMs = (rollingRttMs * 0.6) + (rttMs * 0.4);
    autoEdgeFailoverTriggered = rollingRttMs > kNetworkFailoverRttMs;
    _onRttUpdate?.call(rollingRttMs, autoEdgeFailoverTriggered);
  }

  void _handleFrame(dynamic frame) {
    if (frame is Uint8List) {
      _onAudioChunk?.call(frame);
      return;
    }
    if (frame is List<int>) {
      _onAudioChunk?.call(Uint8List.fromList(frame));
      return;
    }
    if (frame is! String) return;

    final data = jsonDecode(frame) as Map<String, dynamic>;
    final type = (data['type'] as String? ?? '').toLowerCase();
    switch (type) {
      case 'lid':
        _onLid?.call(
          data['lang'] as String? ?? 'hi',
          (data['confidence'] as num? ?? 0.0).toDouble(),
        );
      case 'asr':
        _onAsr?.call(
          data['text'] as String? ?? '',
          data['lang'] as String? ?? 'hi',
        );
      case 'mt':
        _onMt?.call(
          data['text'] as String? ?? '',
          data['tgt_flores'] as String? ?? '',
        );
      case 'metrics':
        final ttfa = (data['ttfa_ms'] as num?)?.toDouble();
        if (ttfa != null) {
          recordMeasuredRtt(ttfa);
        }
        _onMetrics?.call(
          TurnMetricsSummary(
            asrMs: (data['asr_ms'] as num? ?? 0.0).toDouble(),
            mtMs: (data['mt_ms'] as num? ?? 0.0).toDouble(),
            ttsMs: (data['tts_ms'] as num? ?? 0.0).toDouble(),
            ttfaMs: ttfa ?? 0.0,
            profile: (data['profile'] as String? ?? 'cloud_l4'),
            domain: (data['domain'] as String? ?? 'general'),
          ),
        );
      case 'barge_in_ack':
        _onBargeInAck?.call();
      case 'idle_timeout':
      case 'session_limit':
        _onIdleTimeout?.call(
          data['message'] as String? ??
              'Session paused to save GPU; tap Speak to reconnect.',
        );
      case 'error':
        _onError?.call(
          data['code'] as String? ?? 'server_error',
          data['message'] as String? ?? 'Translation server returned an error.',
        );
      default:
        break;
    }
  }

  Future<void> dispose() async {
    await _sub.cancel();
    await transport.close();
  }
}
