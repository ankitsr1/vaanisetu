import 'dart:convert';
import 'dart:typed_data';

import 'package:http/http.dart' as http;

import '../storage/app_settings.dart';
import 's2s_ws_client.dart';

/// Unified client for VaaniSetu's 100% Own-Model Registry, Content Studio & Voice Agents APIs.
class PlatformStudioClient {
  const PlatformStudioClient();

  static Future<http.Response> _withKvSelfHeal(
    String backendUrl,
    Future<http.Response> Function(String activeUrl) requestFn, {
    http.Client? client,
  }) async {
    try {
      final resp = await requestFn(backendUrl);
      if (client == null &&
          (resp.statusCode == 502 || resp.statusCode == 503 || resp.statusCode == 530) &&
          AppSettingsStore.isEphemeralQuickTunnelUrl(backendUrl)) {
        final refreshed = await AppSettingsStore.refreshActiveBackendFromKv();
        if (refreshed != null && refreshed.isNotEmpty && refreshed != backendUrl) {
          return await requestFn(refreshed);
        }
      }
      return resp;
    } catch (_) {
      if (client == null && AppSettingsStore.isEphemeralQuickTunnelUrl(backendUrl)) {
        final refreshed = await AppSettingsStore.refreshActiveBackendFromKv();
        if (refreshed != null && refreshed.isNotEmpty && refreshed != backendUrl) {
          return await requestFn(refreshed);
        }
      }
      rethrow;
    }
  }

  static Uri buildEndpoint(String backendUrl, String path) {
    final normalized = S2SWebSocketClient.normalizeHttpBaseUri(backendUrl);
    if (normalized == null) {
      throw FormatException('Invalid backend URL: $backendUrl');
    }
    return normalized.replace(path: path);
  }

  static Map<String, String> _headers(String apiKey, {bool jsonBody = false}) {
    final headers = <String, String>{'Accept': 'application/json'};
    if (jsonBody) {
      headers['Content-Type'] = 'application/json';
    }
    if (apiKey.trim().isNotEmpty) {
      headers['X-API-Key'] = apiKey.trim();
    }
    return headers;
  }

  static Future<Map<String, dynamic>> fetchModelRegistry(
    String backendUrl, {
    String apiKey = '',
    http.Client? client,
  }) async {
    final httpClient = client ?? http.Client();
    try {
      final resp = await _withKvSelfHeal(
        backendUrl,
        (url) => httpClient
            .get(buildEndpoint(url, '/api/v1/models/registry'), headers: _headers(apiKey))
            .timeout(const Duration(seconds: 6)),
        client: client,
      );
      if (resp.statusCode != 200) {
        throw FormatException('HTTP ${resp.statusCode}');
      }
      return jsonDecode(resp.body) as Map<String, dynamic>;
    } finally {
      if (client == null) httpClient.close();
    }
  }

  static List<Map<String, dynamic>> normalizeStudioPersonas(dynamic rawPersonas) {
    if (rawPersonas is! List) return <Map<String, dynamic>>[];
    final out = <Map<String, dynamic>>[];
    for (final item in rawPersonas) {
      if (item is! Map) continue;
      final id = (item['id'] ?? '').toString().trim();
      if (id.isEmpty) continue;
      final name = (item['name'] ?? '').toString().trim();
      final style = (item['style'] ?? '').toString().trim();
      final explicitLabel = (item['label'] ?? '').toString().trim();
      final label = explicitLabel.isNotEmpty
          ? explicitLabel
          : (name.isNotEmpty ? (style.isNotEmpty ? '$name · $style' : name) : id);
      out.add(<String, dynamic>{
        ...Map<String, dynamic>.from(item),
        'id': id,
        'name': name.isNotEmpty ? name : id,
        'style': style,
        'label': label,
      });
    }
    return out;
  }

  static Future<Map<String, dynamic>> fetchStudioVoices(
    String backendUrl, {
    String apiKey = '',
    http.Client? client,
  }) async {
    final httpClient = client ?? http.Client();
    try {
      final resp = await _withKvSelfHeal(
        backendUrl,
        (url) => httpClient
            .get(buildEndpoint(url, '/api/v1/studio/voices'), headers: _headers(apiKey))
            .timeout(const Duration(seconds: 6)),
        client: client,
      );
      if (resp.statusCode != 200) {
        throw FormatException('HTTP ${resp.statusCode}');
      }
      final body = jsonDecode(resp.body) as Map<String, dynamic>;
      if (body['personas'] is List) {
        body['personas'] = normalizeStudioPersonas(body['personas']);
      }
      return body;
    } finally {
      if (client == null) httpClient.close();
    }
  }

  static Future<Uint8List> previewTtsAudio(
    String backendUrl, {
    required String text,
    required String targetLang,
    String voicePersona = 'charvi',
    double pace = 1.0,
    double pitch = 0.0,
    String apiKey = '',
    http.Client? client,
  }) async {
    final httpClient = client ?? http.Client();
    try {
      final resp = await _withKvSelfHeal(
        backendUrl,
        (url) => httpClient
            .post(
              buildEndpoint(url, '/api/v1/studio/tts-preview'),
              headers: _headers(apiKey, jsonBody: true),
              body: jsonEncode(<String, dynamic>{
                'text': text,
                'target_lang': targetLang,
                'voice_persona': voicePersona,
                'pace': pace,
                'pitch': pitch.clamp(-0.5, 0.5),
                'response_format': 'wav',
              }),
            )
            .timeout(const Duration(seconds: 25)),
        client: client,
      );
      if (resp.statusCode != 200) {
        throw FormatException('HTTP ${resp.statusCode}');
      }
      return resp.bodyBytes;
    } finally {
      if (client == null) httpClient.close();
    }
  }

  static Future<Map<String, dynamic>> translateOrTranslitText(
    String backendUrl, {
    required String text,
    String srcLang = 'en',
    required String targetLang,
    String mode = 'translate',
    String domain = 'general',
    String tone = 'natural',
    String apiKey = '',
    http.Client? client,
  }) async {
    final httpClient = client ?? http.Client();
    try {
      final resp = await _withKvSelfHeal(
        backendUrl,
        (url) => httpClient
            .post(
              buildEndpoint(url, '/api/v1/studio/translate-text'),
              headers: _headers(apiKey, jsonBody: true),
              body: jsonEncode(<String, dynamic>{
                'text': text,
                'src_lang': srcLang,
                'target_lang': targetLang,
                'mode': mode,
                'domain': domain,
                'tone': tone,
              }),
            )
            .timeout(const Duration(seconds: 20)),
        client: client,
      );
      if (resp.statusCode != 200) {
        throw FormatException('HTTP ${resp.statusCode}');
      }
      return jsonDecode(resp.body) as Map<String, dynamic>;
    } finally {
      if (client == null) httpClient.close();
    }
  }

  static Future<List<Map<String, dynamic>>> listAgents(
    String backendUrl, {
    String apiKey = '',
    http.Client? client,
  }) async {
    final httpClient = client ?? http.Client();
    try {
      final resp = await _withKvSelfHeal(
        backendUrl,
        (url) => httpClient
            .get(buildEndpoint(url, '/api/v1/agents'), headers: _headers(apiKey))
            .timeout(const Duration(seconds: 6)),
        client: client,
      );
      if (resp.statusCode != 200) {
        throw FormatException('HTTP ${resp.statusCode}');
      }
      final body = jsonDecode(resp.body) as Map<String, dynamic>;
      return ((body['agents'] as List<dynamic>?) ?? const <dynamic>[])
          .cast<Map<String, dynamic>>();
    } finally {
      if (client == null) httpClient.close();
    }
  }

  static Future<Map<String, dynamic>> getAgent(
    String backendUrl,
    String agentId, {
    String apiKey = '',
    http.Client? client,
  }) async {
    final httpClient = client ?? http.Client();
    try {
      final resp = await _withKvSelfHeal(
        backendUrl,
        (url) => httpClient
            .get(buildEndpoint(url, '/api/v1/agents/$agentId'), headers: _headers(apiKey))
            .timeout(const Duration(seconds: 6)),
        client: client,
      );
      if (resp.statusCode != 200) {
        throw FormatException('HTTP ${resp.statusCode}');
      }
      final body = jsonDecode(resp.body) as Map<String, dynamic>;
      return (body['agent'] as Map<String, dynamic>?) ?? body;
    } finally {
      if (client == null) httpClient.close();
    }
  }

  static Future<Map<String, dynamic>> autoBuildAgent(
    String backendUrl, {
    required String description,
    String language = 'hi',
    String domain = 'general',
    String voicePersona = 'charvi',
    String apiKey = '',
    http.Client? client,
  }) async {
    final httpClient = client ?? http.Client();
    try {
      final resp = await _withKvSelfHeal(
        backendUrl,
        (url) => httpClient
            .post(
              buildEndpoint(url, '/api/v1/agents/auto-build'),
              headers: _headers(apiKey, jsonBody: true),
              body: jsonEncode(<String, dynamic>{
                'description': description,
                'language': language,
                'domain': domain,
                'voice_persona': voicePersona,
              }),
            )
            .timeout(const Duration(seconds: 10)),
        client: client,
      );
      if (resp.statusCode != 200) {
        throw FormatException('HTTP ${resp.statusCode}');
      }
      final body = jsonDecode(resp.body) as Map<String, dynamic>;
      return (body['agent'] as Map<String, dynamic>?) ?? body;
    } finally {
      if (client == null) httpClient.close();
    }
  }

  static Future<void> deleteAgent(
    String backendUrl,
    String agentId, {
    String apiKey = '',
    http.Client? client,
  }) async {
    final httpClient = client ?? http.Client();
    try {
      final resp = await _withKvSelfHeal(
        backendUrl,
        (url) => httpClient
            .delete(buildEndpoint(url, '/api/v1/agents/$agentId'), headers: _headers(apiKey))
            .timeout(const Duration(seconds: 8)),
        client: client,
      );
      if (resp.statusCode != 200) {
        String detail = 'Delete failed (HTTP ${resp.statusCode})';
        try {
          final parsed = jsonDecode(resp.body);
          if (parsed is Map<String, dynamic> && parsed['detail'] != null) {
            detail = parsed['detail'].toString();
          }
        } catch (_) {}
        throw FormatException(detail);
      }
    } finally {
      if (client == null) httpClient.close();
    }
  }

  static Future<Map<String, dynamic>> publishAgentVersion(
    String backendUrl, {
    required String agentId,
    required int version,
    String apiKey = '',
    http.Client? client,
  }) async {
    final httpClient = client ?? http.Client();
    try {
      final resp = await _withKvSelfHeal(
        backendUrl,
        (url) => httpClient
            .post(
              buildEndpoint(
                url,
                '/api/v1/agents/$agentId/versions/$version/publish',
              ),
              headers: _headers(apiKey, jsonBody: true),
              body: '{}',
            )
            .timeout(const Duration(seconds: 8)),
        client: client,
      );
      if (resp.statusCode != 200) {
        throw FormatException('HTTP ${resp.statusCode}');
      }
      return jsonDecode(resp.body) as Map<String, dynamic>;
    } finally {
      if (client == null) httpClient.close();
    }
  }

  static Future<Map<String, dynamic>> fetchAgentInsights(
    String backendUrl,
    String agentId, {
    String apiKey = '',
    http.Client? client,
  }) async {
    final httpClient = client ?? http.Client();
    try {
      final resp = await _withKvSelfHeal(
        backendUrl,
        (url) => httpClient
            .get(buildEndpoint(url, '/api/v1/agents/$agentId/insights'), headers: _headers(apiKey))
            .timeout(const Duration(seconds: 6)),
        client: client,
      );
      if (resp.statusCode != 200) {
        throw FormatException('HTTP ${resp.statusCode}');
      }
      return jsonDecode(resp.body) as Map<String, dynamic>;
    } finally {
      if (client == null) httpClient.close();
    }
  }

  static Future<Map<String, dynamic>> runAbVerify(
    String backendUrl,
    String agentId, {
    String? variantBPrompt,
    String apiKey = '',
    http.Client? client,
  }) async {
    final httpClient = client ?? http.Client();
    try {
      final resp = await _withKvSelfHeal(
        backendUrl,
        (url) => httpClient
            .post(
              buildEndpoint(url, '/api/v1/agents/$agentId/ab-verify'),
              headers: _headers(apiKey, jsonBody: true),
              body: jsonEncode(<String, dynamic>{
                if (variantBPrompt != null) 'variant_b_prompt': variantBPrompt,
              }),
            )
            .timeout(const Duration(seconds: 10)),
        client: client,
      );
      if (resp.statusCode != 200) {
        throw FormatException('HTTP ${resp.statusCode}');
      }
      return jsonDecode(resp.body) as Map<String, dynamic>;
    } finally {
      if (client == null) httpClient.close();
    }
  }

  static Future<List<Map<String, dynamic>>> fetchTelephonyProviders(
    String backendUrl, {
    String apiKey = '',
    http.Client? client,
  }) async {
    final httpClient = client ?? http.Client();
    try {
      final resp = await _withKvSelfHeal(
        backendUrl,
        (url) => httpClient
            .get(buildEndpoint(url, '/api/v1/telephony/providers'), headers: _headers(apiKey))
            .timeout(const Duration(seconds: 6)),
        client: client,
      );
      if (resp.statusCode != 200) {
        throw FormatException('HTTP ${resp.statusCode}');
      }
      final body = jsonDecode(resp.body) as Map<String, dynamic>;
      final rawList = (body['providers'] as List<dynamic>?) ?? const <dynamic>[];
      final normalized = <Map<String, dynamic>>[];
      for (final entry in rawList) {
        if (entry is! Map) continue;
        final id = (entry['provider_id'] ?? entry['id'] ?? '').toString().trim();
        if (id.isEmpty) continue;
        final label = (entry['display_name'] ?? entry['label'] ?? id).toString().trim();
        normalized.add(<String, dynamic>{
          ...Map<String, dynamic>.from(entry),
          'provider_id': id,
          'id': id,
          'display_name': label,
          'label': label,
        });
      }
      return normalized;
    } finally {
      if (client == null) httpClient.close();
    }
  }

  static Future<Map<String, dynamic>> createAndStartCampaign(
    String backendUrl, {
    required String name,
    required String agentId,
    required String provider,
    required String csvContent,
    String? nowIstIso,
    String apiKey = '',
    http.Client? client,
  }) async {
    final httpClient = client ?? http.Client();
    try {
      final createResp = await _withKvSelfHeal(
        backendUrl,
        (url) => httpClient
            .post(
              buildEndpoint(url, '/api/v1/campaigns'),
              headers: _headers(apiKey, jsonBody: true),
              body: jsonEncode(<String, dynamic>{
                'name': name,
                'agent_id': agentId,
                'provider': provider,
                'csv_content': csvContent,
              }),
            )
            .timeout(const Duration(seconds: 8)),
        client: client,
      );
      if (createResp.statusCode != 200) {
        throw FormatException('HTTP ${createResp.statusCode}');
      }
      final created = (jsonDecode(createResp.body) as Map<String, dynamic>)['campaign']
          as Map<String, dynamic>;
      final cid = created['campaign_id'].toString();
      final startResp = await _withKvSelfHeal(
        backendUrl,
        (url) => httpClient
            .post(
              buildEndpoint(url, '/api/v1/campaigns/$cid/start'),
              headers: _headers(apiKey, jsonBody: true),
              body: jsonEncode(<String, dynamic>{
                if (nowIstIso != null) 'now_ist_iso': nowIstIso,
              }),
            )
            .timeout(const Duration(seconds: 10)),
        client: client,
      );
      if (startResp.statusCode != 200) {
        throw FormatException('HTTP ${startResp.statusCode}');
      }
      final started = (jsonDecode(startResp.body) as Map<String, dynamic>)['campaign']
          as Map<String, dynamic>;
      final execResp = await httpClient
          .get(
            buildEndpoint(backendUrl, '/api/v1/campaigns/$cid/executions'),
            headers: _headers(apiKey),
          )
          .timeout(const Duration(seconds: 8));
      if (execResp.statusCode == 200) {
        return jsonDecode(execResp.body) as Map<String, dynamic>;
      }
      return started;
    } finally {
      if (client == null) httpClient.close();
    }
  }

  static Future<Map<String, dynamic>> dubLine(
    String backendUrl, {
    required String blockId,
    required String text,
    String srcLang = 'en',
    required String targetLang,
    String voicePersona = 'charvi',
    double pace = 1.0,
    double pitch = 0.0,
    String apiKey = '',
    http.Client? client,
  }) async {
    final httpClient = client ?? http.Client();
    try {
      final resp = await _withKvSelfHeal(
        backendUrl,
        (url) => httpClient
            .post(
              buildEndpoint(url, '/api/v1/studio/dub-line'),
              headers: _headers(apiKey, jsonBody: true),
              body: jsonEncode(<String, dynamic>{
                'block_id': blockId,
                'text': text,
                'src_lang': srcLang,
                'target_lang': targetLang,
                'voice_persona': voicePersona,
                'pace': pace,
                'pitch': pitch,
              }),
            )
            .timeout(const Duration(seconds: 25)),
        client: client,
      );
      if (resp.statusCode != 200) {
        throw FormatException('HTTP ${resp.statusCode}');
      }
      return jsonDecode(resp.body) as Map<String, dynamic>;
    } finally {
      if (client == null) httpClient.close();
    }
  }

  static Future<http.Response> _withStreamedKvSelfHeal(
    String backendUrl,
    http.MultipartRequest Function(Uri baseUri) buildRequest, {
    required Duration timeout,
    http.Client? client,
  }) async {
    final httpClient = client ?? http.Client();
    final baseUri = S2SWebSocketClient.normalizeHttpBaseUri(backendUrl);
    if (baseUri == null) {
      if (client == null) httpClient.close();
      throw FormatException('Invalid backend URL: $backendUrl');
    }
    try {
      final first = await httpClient.send(buildRequest(baseUri)).timeout(timeout);
      final resp = await http.Response.fromStream(first).timeout(timeout);
      if (client == null &&
          (resp.statusCode == 502 || resp.statusCode == 503 || resp.statusCode == 530) &&
          AppSettingsStore.isEphemeralQuickTunnelUrl(backendUrl)) {
        final refreshed = await AppSettingsStore.refreshActiveBackendFromKv();
        final freshUri =
            refreshed != null ? S2SWebSocketClient.normalizeHttpBaseUri(refreshed) : null;
        if (freshUri != null && freshUri.toString() != baseUri.toString()) {
          final retry = await httpClient.send(buildRequest(freshUri)).timeout(timeout);
          return await http.Response.fromStream(retry).timeout(timeout);
        }
      }
      return resp;
    } catch (_) {
      if (client == null && AppSettingsStore.isEphemeralQuickTunnelUrl(backendUrl)) {
        final refreshed = await AppSettingsStore.refreshActiveBackendFromKv();
        final freshUri =
            refreshed != null ? S2SWebSocketClient.normalizeHttpBaseUri(refreshed) : null;
        if (freshUri != null && freshUri.toString() != baseUri.toString()) {
          final retry = await httpClient.send(buildRequest(freshUri)).timeout(timeout);
          return await http.Response.fromStream(retry).timeout(timeout);
        }
      }
      rethrow;
    } finally {
      if (client == null) httpClient.close();
    }
  }

  static Future<Map<String, dynamic>> fetchSmartFrameCapabilities(
    String backendUrl, {
    String apiKey = '',
    http.Client? client,
  }) async {
    final httpClient = client ?? http.Client();
    try {
      final resp = await _withKvSelfHeal(
        backendUrl,
        (url) => httpClient
            .get(buildEndpoint(url, '/api/v1/smart-frame/capabilities'), headers: _headers(apiKey))
            .timeout(const Duration(seconds: 6)),
        client: client,
      );
      if (resp.statusCode != 200) {
        throw FormatException('HTTP ${resp.statusCode}');
      }
      return jsonDecode(resp.body) as Map<String, dynamic>;
    } finally {
      if (client == null) httpClient.close();
    }
  }

  static Future<Map<String, dynamic>> analyzeSmartFrame(
    String backendUrl, {
    required Uint8List imageBytes,
    String filename = 'hud_frame.jpg',
    required String targetLang,
    String hometown = '',
    String scenario = 'auto',
    bool redactPii = false,
    bool translateEnabled = true,
    bool forceAutoCrop = true,
    bool speakCue = false,
    String apiKey = '',
    http.Client? client,
  }) async {
    final resp = await _withStreamedKvSelfHeal(
      backendUrl,
      (base) {
        final req = http.MultipartRequest(
          'POST',
          base.replace(path: '/api/v1/smart-frame/analyze-frame'),
        );
        if (apiKey.trim().isNotEmpty) {
          req.headers['X-API-Key'] = apiKey.trim();
        }
        req.fields['target_lang'] = targetLang;
        if (hometown.trim().isNotEmpty) req.fields['hometown'] = hometown.trim();
        req.fields['scenario'] = scenario;
        req.fields['redact_pii'] = redactPii ? 'true' : 'false';
        req.fields['translate_enabled'] = translateEnabled ? 'true' : 'false';
        req.fields['force_auto_crop'] = forceAutoCrop ? 'true' : 'false';
        req.fields['speak_cue'] = speakCue ? 'true' : 'false';
        req.files.add(
          http.MultipartFile.fromBytes(
            'file',
            imageBytes,
            filename: filename.trim().isEmpty ? 'hud_frame.jpg' : filename.trim(),
          ),
        );
        return req;
      },
      timeout: const Duration(seconds: 40),
      client: client,
    );
    if (resp.statusCode != 200) {
      throw FormatException('HTTP ${resp.statusCode}');
    }
    return jsonDecode(resp.body) as Map<String, dynamic>;
  }

  static Future<Map<String, dynamic>> askSmartFrameMesh(
    String backendUrl, {
    required String question,
    required String targetLang,
    String hometown = '',
    String scenario = 'industrial',
    required String sceneSummary,
    required List<String> detectedTexts,
    required List<String> objects,
    bool speakAnswer = true,
    String apiKey = '',
    http.Client? client,
  }) async {
    final httpClient = client ?? http.Client();
    try {
      final resp = await _withKvSelfHeal(
        backendUrl,
        (url) => httpClient
            .post(
              buildEndpoint(url, '/api/v1/smart-frame/agent-mesh'),
              headers: _headers(apiKey, jsonBody: true),
              body: jsonEncode(<String, dynamic>{
                'question': question,
                'target_lang': targetLang,
                if (hometown.trim().isNotEmpty) 'hometown': hometown.trim(),
                'scenario': scenario,
                'scene_summary': sceneSummary,
                'detected_texts': detectedTexts,
                'objects': objects,
                'speak_answer': speakAnswer,
              }),
            )
            .timeout(const Duration(seconds: 25)),
        client: client,
      );
      if (resp.statusCode != 200) {
        throw FormatException('HTTP ${resp.statusCode}');
      }
      return jsonDecode(resp.body) as Map<String, dynamic>;
    } finally {
      if (client == null) httpClient.close();
    }
  }

  static Future<Map<String, dynamic>> createBridgeRoom(
    String backendUrl, {
    String hostName = 'Host',
    required String hostLang,
    String hometown = '',
    String title = 'Live Bridge Room',
    String apiKey = '',
    http.Client? client,
  }) async {
    final httpClient = client ?? http.Client();
    try {
      final resp = await _withKvSelfHeal(
        backendUrl,
        (url) => httpClient
            .post(
              buildEndpoint(url, '/api/v1/rooms'),
              headers: _headers(apiKey, jsonBody: true),
              body: jsonEncode(<String, dynamic>{
                'host_name': hostName.trim().isEmpty ? 'Host' : hostName.trim(),
                'host_lang': hostLang.trim().isEmpty ? 'hi' : hostLang.trim(),
                'hometown': hometown.trim(),
                'title': title.trim().isEmpty ? 'Live Bridge Room' : title.trim(),
              }),
            )
            .timeout(const Duration(seconds: 8)),
        client: client,
      );
      if (resp.statusCode != 200) {
        throw FormatException('HTTP ${resp.statusCode}');
      }
      return jsonDecode(resp.body) as Map<String, dynamic>;
    } finally {
      if (client == null) httpClient.close();
    }
  }

  static Future<Map<String, dynamic>> getBridgeRoom(
    String backendUrl,
    String roomCode, {
    String apiKey = '',
    http.Client? client,
  }) async {
    final code = roomCode.trim().toUpperCase();
    final httpClient = client ?? http.Client();
    try {
      final resp = await _withKvSelfHeal(
        backendUrl,
        (url) => httpClient
            .get(buildEndpoint(url, '/api/v1/rooms/$code'), headers: _headers(apiKey))
            .timeout(const Duration(seconds: 6)),
        client: client,
      );
      if (resp.statusCode != 200) {
        throw FormatException('HTTP ${resp.statusCode}');
      }
      return jsonDecode(resp.body) as Map<String, dynamic>;
    } finally {
      if (client == null) httpClient.close();
    }
  }

  static Future<Map<String, dynamic>> classifyShortReply(
    String backendUrl, {
    required String text,
    String language = 'hi',
    String apiKey = '',
    http.Client? client,
  }) async {
    final httpClient = client ?? http.Client();
    try {
      final resp = await _withKvSelfHeal(
        backendUrl,
        (url) => httpClient
            .post(
              buildEndpoint(url, '/api/v1/voice/short-reply'),
              headers: _headers(apiKey, jsonBody: true),
              body: jsonEncode(<String, dynamic>{
                'text': text.trim(),
                'language': language.trim().isEmpty ? 'hi' : language.trim(),
              }),
            )
            .timeout(const Duration(seconds: 6)),
        client: client,
      );
      if (resp.statusCode != 200) {
        throw FormatException('HTTP ${resp.statusCode}');
      }
      return jsonDecode(resp.body) as Map<String, dynamic>;
    } finally {
      if (client == null) httpClient.close();
    }
  }

  static Future<Map<String, dynamic>> fetchMonitoringIssues(
    String backendUrl, {
    String apiKey = '',
    http.Client? client,
  }) async {
    final httpClient = client ?? http.Client();
    try {
      final resp = await _withKvSelfHeal(
        backendUrl,
        (url) => httpClient
            .get(buildEndpoint(url, '/api/v1/monitoring/issues'), headers: _headers(apiKey))
            .timeout(const Duration(seconds: 8)),
        client: client,
      );
      if (resp.statusCode != 200) {
        throw FormatException('HTTP ${resp.statusCode}');
      }
      return jsonDecode(resp.body) as Map<String, dynamic>;
    } finally {
      if (client == null) httpClient.close();
    }
  }

  static Future<Map<String, dynamic>> approveMonitoringFix(
    String backendUrl,
    String issueId, {
    String? customPromptPatch,
    String apiKey = '',
    http.Client? client,
  }) async {
    final encodedId = Uri.encodeComponent(issueId.trim());
    final httpClient = client ?? http.Client();
    try {
      final resp = await _withKvSelfHeal(
        backendUrl,
        (url) => httpClient
            .post(
              buildEndpoint(url, '/api/v1/monitoring/issues/$encodedId/approve-fix'),
              headers: _headers(apiKey, jsonBody: true),
              body: jsonEncode(<String, dynamic>{
                if (customPromptPatch != null && customPromptPatch.trim().isNotEmpty)
                  'custom_prompt_patch': customPromptPatch.trim(),
              }),
            )
            .timeout(const Duration(seconds: 8)),
        client: client,
      );
      if (resp.statusCode != 200) {
        throw FormatException('HTTP ${resp.statusCode}');
      }
      return jsonDecode(resp.body) as Map<String, dynamic>;
    } finally {
      if (client == null) httpClient.close();
    }
  }
}
