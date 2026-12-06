import 'dart:convert';

import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../models/s2s_models.dart';

class AppSettings {
  const AppSettings({
    this.backendWsUrl = '',
    this.apiKey = '',
    this.themeMode = ThemeMode.system,
    this.tone = SpeechTone.natural,
    this.domain = SpeechDomain.general,
    this.micInputMode = MicInputMode.tapToSpeak,
    this.offlinePrivacyOnly = false,
    this.selectedTargetQuery = 'ta',
    this.telemetryOptIn = true,
    this.showTelemetryHud = false,
    this.asrMode = AsrOutputMode.translate,
    this.voicePersona = 'charvi',
    this.pitch = 1.0,
    this.pace = 1.0,
    this.visuals3dMode = Visuals3dMode.on,
  });

  final String backendWsUrl;
  final String apiKey;
  final ThemeMode themeMode;
  final SpeechTone tone;
  final SpeechDomain domain;
  final MicInputMode micInputMode;
  final bool offlinePrivacyOnly;
  final String selectedTargetQuery;
  final bool telemetryOptIn;
  final bool showTelemetryHud;
  final AsrOutputMode asrMode;
  final String voicePersona;
  final double pitch;
  final double pace;
  final Visuals3dMode visuals3dMode;

  bool get hasConfiguredBackend => backendWsUrl.trim().isNotEmpty;

  AppSettings copyWith({
    String? backendWsUrl,
    String? apiKey,
    ThemeMode? themeMode,
    SpeechTone? tone,
    SpeechDomain? domain,
    MicInputMode? micInputMode,
    bool? offlinePrivacyOnly,
    String? selectedTargetQuery,
    bool? telemetryOptIn,
    bool? showTelemetryHud,
    AsrOutputMode? asrMode,
    String? voicePersona,
    double? pitch,
    double? pace,
    Visuals3dMode? visuals3dMode,
  }) {
    return AppSettings(
      backendWsUrl: backendWsUrl ?? this.backendWsUrl,
      apiKey: apiKey ?? this.apiKey,
      themeMode: themeMode ?? this.themeMode,
      tone: tone ?? this.tone,
      domain: domain ?? this.domain,
      micInputMode: micInputMode ?? this.micInputMode,
      offlinePrivacyOnly: offlinePrivacyOnly ?? this.offlinePrivacyOnly,
      selectedTargetQuery: selectedTargetQuery ?? this.selectedTargetQuery,
      telemetryOptIn: telemetryOptIn ?? this.telemetryOptIn,
      showTelemetryHud: showTelemetryHud ?? this.showTelemetryHud,
      asrMode: asrMode ?? this.asrMode,
      voicePersona: voicePersona ?? this.voicePersona,
      pitch: pitch ?? this.pitch,
      pace: pace ?? this.pace,
      visuals3dMode: visuals3dMode ?? this.visuals3dMode,
    );
  }
}

/// Persists runtime server URL, theme mode, conversational tone, input mode & DPDP privacy choices.
class AppSettingsStore extends ChangeNotifier {
  AppSettingsStore({
    AppSettings initialSettings = const AppSettings(),
    this.useSharedPreferences = true,
    this.autoResolveRuntimeConfig = false,
    this.runtimeConfigFetcher,
  }) : _settings = initialSettings {
    if (autoResolveRuntimeConfig) {
      activeStore = this;
    }
  }

  static AppSettingsStore? activeStore;

  static const String _keyBackendUrl = 'vaanisetu.backend_ws_url';
  static const String _keyApiKey = 'vaanisetu.api_key';
  static const String _keyThemeMode = 'vaanisetu.theme_mode';
  static const String _keyTone = 'vaanisetu.speech_tone';
  static const String _keyMicMode = 'vaanisetu.mic_mode';
  static const String _keyPrivacy = 'vaanisetu.offline_privacy';
  static const String _keyTargetQuery = 'vaanisetu.target_query';
  static const String _keyTelemetry = 'vaanisetu.telemetry_opt_in';
  static const String _keyDomain = 'vaanisetu.speech_domain';
  static const String _keyTelemetryHud = 'vaanisetu.show_telemetry_hud';
  static const String _keyBackendSource = 'vaanisetu.backend_source';
  static const String _keyAsrMode = 'vaanisetu.asr_mode';
  static const String _keyPrefsSchemaVersion = 'vaanisetu.prefs_schema_version';
  static const int _currentPrefsSchemaVersion = 2;
  static const String _keyVoicePersona = 'vaanisetu.voice_persona';
  static const String _keyPitch = 'vaanisetu.voice_pitch';
  static const String _keyPace = 'vaanisetu.voice_pace';
  static const String _keyVisuals3d = 'vaanisetu.visuals_3d';

  final bool useSharedPreferences;
  final bool autoResolveRuntimeConfig;
  final Future<String?> Function(Uri configUri)? runtimeConfigFetcher;
  AppSettings _settings;
  bool _resolvingRuntimeConfig = false;
  bool _backendManagedByRuntimeConfig = false;

  AppSettings get value => _settings;
  bool get isBackendManagedByRuntimeConfig => _backendManagedByRuntimeConfig;

  static Future<String?> refreshActiveBackendFromKv() async {
    final store = activeStore;
    if (store == null) return null;
    await store.resolveRemoteRuntimeConfig(forceRefresh: true);
    final refreshed = sanitizeBackendUrl(store.value.backendWsUrl);
    return refreshed.isNotEmpty ? refreshed : null;
  }

  static String friendlyNetworkMessage(
    Object err, {
    String fallback =
        'Live GPU server is reconnecting — tap Reconnect or continue in Interactive Preview.',
  }) {
    if (err is FormatException) {
      final msg = err.message.trim();
      if (msg.isNotEmpty &&
          !msg.contains('trycloudflare.com') &&
          !msg.contains('Failed to fetch') &&
          !msg.contains('ClientException')) {
        return msg;
      }
    }
    final raw = err.toString();
    if (raw.contains('ClientException') ||
        raw.contains('SocketException') ||
        raw.contains('TimeoutException') ||
        raw.contains('Failed to fetch') ||
        raw.contains('trycloudflare.com') ||
        raw.contains('HandshakeException') ||
        raw.contains('http://') ||
        raw.contains('https://')) {
      return fallback;
    }
    return fallback;
  }

  static bool isBlockedPrivateOrInternalHost(String host) {
    var h = host.trim().toLowerCase();
    if (h.startsWith('[') && h.endsWith(']') && h.length >= 2) {
      h = h.substring(1, h.length - 1);
    }
    if (h.isEmpty ||
        h == 'localhost' ||
        h == '0.0.0.0' ||
        h == '::1' ||
        h == '::' ||
        h.startsWith('fe80:') ||
        h.startsWith('fc') ||
        h.startsWith('fd')) {
      return true;
    }
    final parts = h.split('.');
    if (parts.length == 4) {
      final nums = parts.map(int.tryParse).toList(growable: false);
      if (nums.every((n) => n != null && n >= 0 && n <= 255)) {
        final a = nums[0]!;
        final b = nums[1]!;
        if (a == 10 || a == 127 || a == 0) return true;
        if (a == 100 && b >= 64 && b <= 127) return true; // CGNAT RFC 6598
        if (a == 169 && b == 254) return true; // Cloud metadata SSRF block
        if (a == 192 && b == 168) return true;
        if (a == 172 && b >= 16 && b <= 31) return true;
      }
    }
    return false;
  }

  static String sanitizeBackendUrl(String raw) {
    final trimmed = raw.trim();
    if (trimmed.isEmpty) return '';
    final parsed = Uri.tryParse(trimmed);
    if (parsed == null || parsed.userInfo.isNotEmpty) return '';
    final scheme = parsed.scheme.toLowerCase();
    if (scheme != 'ws' && scheme != 'wss' && scheme != 'http' && scheme != 'https') {
      return '';
    }
    final host = parsed.host.toLowerCase();
    if (host.isEmpty) return '';
    final isLocalHost = host == 'localhost' || host == '127.0.0.1';
    final runningLocal = kIsWeb &&
        (Uri.base.host.toLowerCase() == 'localhost' || Uri.base.host.toLowerCase() == '127.0.0.1');
    if (isLocalHost && runningLocal) {
      return trimmed.replaceAll(RegExp(r'/+$'), '');
    }
    if ((scheme == 'http' || scheme == 'ws') && !isLocalHost) {
      // Allow explicit HTTPS/WSS everywhere; allow cleartext only on local dev loopback.
      return '';
    }
    if (isBlockedPrivateOrInternalHost(host)) {
      return '';
    }
    return trimmed.replaceAll(RegExp(r'/+$'), '');
  }

  static String? extractQueryBackendOverride([Uri? baseUri]) {
    final uri = baseUri ?? Uri.base;
    final candidate = uri.queryParameters['backend'];
    if (candidate == null || candidate.trim().isEmpty) {
      return null;
    }
    final clean = sanitizeBackendUrl(candidate);
    return clean.isEmpty ? null : clean;
  }

  Future<void> load({Uri? overrideBaseUri}) async {
    String? storedBackend;
    String? storedApiKey;
    String? storedTheme;
    String? storedTone;
    String? storedMicMode;
    bool? storedPrivacy;
    String? storedTarget;
    bool? storedTelemetry;
    String? storedDomain;
    bool? storedHud;
    String? storedBackendSource;
    String? storedAsrMode;
    String? storedVoicePersona;
    double? storedPitch;
    double? storedPace;
    String? storedVisuals3d;
    int storedSchemaVersion = _currentPrefsSchemaVersion;

    if (useSharedPreferences) {
      try {
        final prefs = await SharedPreferences.getInstance();
        storedBackend =
            prefs.getString(_keyBackendUrl) ?? prefs.getString('bhashasetu.backend_ws_url');
        storedApiKey = prefs.getString(_keyApiKey) ?? prefs.getString('bhashasetu.api_key');
        storedTheme = prefs.getString(_keyThemeMode) ?? prefs.getString('bhashasetu.theme_mode');
        storedTone = prefs.getString(_keyTone) ?? prefs.getString('bhashasetu.speech_tone');
        storedMicMode = prefs.getString(_keyMicMode) ?? prefs.getString('bhashasetu.mic_mode');
        storedPrivacy = prefs.getBool(_keyPrivacy) ?? prefs.getBool('bhashasetu.offline_privacy');
        storedTarget = prefs.getString(_keyTargetQuery) ?? prefs.getString('bhashasetu.target_query');
        storedTelemetry =
            prefs.getBool(_keyTelemetry) ?? prefs.getBool('bhashasetu.telemetry_opt_in');
        storedDomain = prefs.getString(_keyDomain);
        storedHud = prefs.getBool(_keyTelemetryHud);
        storedBackendSource = prefs.getString(_keyBackendSource);
        storedAsrMode = prefs.getString(_keyAsrMode);
        storedSchemaVersion = prefs.getInt(_keyPrefsSchemaVersion) ?? 1;
        storedVoicePersona = prefs.getString(_keyVoicePersona);
        storedPitch = prefs.getDouble(_keyPitch);
        storedPace = prefs.getDouble(_keyPace);
        storedVisuals3d = prefs.getString(_keyVisuals3d);
        if (storedSchemaVersion < _currentPrefsSchemaVersion) {
          if (storedAsrMode == null || storedAsrMode.trim().toLowerCase() == 'transcribe') {
            storedAsrMode = AsrOutputMode.translate.apiValue;
            await prefs.setString(_keyAsrMode, storedAsrMode);
          }
          await prefs.setInt(_keyPrefsSchemaVersion, _currentPrefsSchemaVersion);
          storedSchemaVersion = _currentPrefsSchemaVersion;
        }
      } catch (_) {
        // Safe fallback in headless/sandbox environments without SharedPreferences plugin
      }
    }

    final queryOverride = extractQueryBackendOverride(overrideBaseUri);
    activeStore = this;
    if (queryOverride != null && useSharedPreferences) {
      try {
        final prefs = await SharedPreferences.getInstance();
        await prefs.setString(_keyBackendUrl, queryOverride);
        await prefs.setString(_keyBackendSource, 'manual');
      } catch (_) {
        // Ignore storage persistence errors on restricted ephemeral contexts
      }
    }
    final effectiveBackend = queryOverride ??
        sanitizeBackendUrl(storedBackend ?? '') ;
    final defaultOrSavedBackend = effectiveBackend.isNotEmpty
        ? effectiveBackend
        : sanitizeBackendUrl(kDefaultBackendWsUrl);
    _backendManagedByRuntimeConfig = queryOverride == null &&
        (storedBackendSource == 'runtime_config' ||
            isBuiltInDefaultBackendUrl(defaultOrSavedBackend) ||
            isEphemeralQuickTunnelUrl(defaultOrSavedBackend));

    _settings = AppSettings(
      backendWsUrl: defaultOrSavedBackend,
      apiKey: storedApiKey ?? '',
      themeMode: _parseThemeMode(storedTheme),
      tone: SpeechTone.fromApi(storedTone),
      domain: SpeechDomain.fromApi(storedDomain),
      micInputMode: MicInputMode.fromStorage(storedMicMode),
      offlinePrivacyOnly: storedPrivacy ?? false,
      selectedTargetQuery:
          (storedTarget != null && storedTarget.trim().isNotEmpty) ? storedTarget.trim() : 'ta',
      telemetryOptIn: storedTelemetry ?? true,
      showTelemetryHud: storedHud ?? false,
      asrMode: (storedAsrMode != null && storedAsrMode.trim().isNotEmpty)
          ? AsrOutputMode.fromApi(storedAsrMode)
          : AsrOutputMode.translate,
      voicePersona: (storedVoicePersona != null && storedVoicePersona.trim().isNotEmpty)
          ? storedVoicePersona.trim()
          : 'charvi',
      pitch: (storedPitch ?? 1.0).clamp(0.7, 1.3),
      pace: (storedPace ?? 1.0).clamp(0.7, 1.4),
      visuals3dMode: Visuals3dMode.fromApi(storedVisuals3d),
    );
    notifyListeners();
  }

  Future<void> resetBackendToDefault() => update(
        _settings.copyWith(
          backendWsUrl: kDefaultBackendWsUrl,
          apiKey: '',
          domain: SpeechDomain.general,
        ),
      );

  static bool isBuiltInDefaultBackendUrl(String raw) {
    final cleaned = sanitizeBackendUrl(raw);
    if (cleaned.isEmpty || kBuiltInProductionBackendUrl.isEmpty) return false;
    return cleaned == kBuiltInProductionBackendUrl;
  }

  static bool isEphemeralQuickTunnelUrl(String raw) {
    final cleaned = sanitizeBackendUrl(raw);
    if (cleaned.isEmpty) return false;
    final parsed = Uri.tryParse(cleaned);
    if (parsed == null) return false;
    return parsed.host.trim().toLowerCase().endsWith('.trycloudflare.com');
  }

  static List<Uri> runtimeConfigCandidates({Uri? baseUri}) {
    final candidates = <Uri>[];
    final effectiveBase = baseUri ?? (kIsWeb ? Uri.base : null);
    if (effectiveBase != null) {
      final scheme = effectiveBase.scheme.toLowerCase();
      if ((scheme == 'http' || scheme == 'https') && effectiveBase.host.isNotEmpty) {
        candidates.add(effectiveBase.resolve('/runtime-config.json'));
      }
    }
    final canonical = Uri.parse('$kCanonicalWebUrl/runtime-config.json');
    if (!candidates.any((uri) => uri.toString() == canonical.toString())) {
      candidates.add(canonical);
    }
    return candidates;
  }

  static String? parseRuntimeConfigBackendUrl(String rawBody) {
    if (rawBody.trim().isEmpty) return null;
    try {
      final decoded = jsonDecode(rawBody);
      if (decoded is! Map) return null;
      final candidate = decoded['backend_ws_url']?.toString() ?? '';
      final sanitized = sanitizeBackendUrl(candidate);
      return sanitized.isNotEmpty ? sanitized : null;
    } catch (_) {
      return null;
    }
  }

  /// Auto-discovers the active demo tunnel from Cloudflare Pages `/runtime-config.json`
  /// when running without a `?backend=` override, replacing empty or stale
  /// `*.trycloudflare.com` URLs without overriding custom permanent servers.
  Future<bool> resolveRemoteRuntimeConfig({
    Uri? overrideBaseUri,
    Future<String?> Function(Uri configUri)? fetcher,
    http.Client? client,
    bool forceRefresh = false,
  }) async {
    if (_resolvingRuntimeConfig) return false;
    final effectiveBaseUri = overrideBaseUri ?? (kIsWeb ? Uri.base : null);
    final queryOverride = extractQueryBackendOverride(effectiveBaseUri);
    if (!forceRefresh && queryOverride != null) {
      return false;
    }

    final current = sanitizeBackendUrl(_settings.backendWsUrl);
    final canOverrideCurrent = current.isEmpty ||
        _backendManagedByRuntimeConfig ||
        isBuiltInDefaultBackendUrl(current) ||
        isEphemeralQuickTunnelUrl(current);
    if (!forceRefresh && !canOverrideCurrent) {
      return false;
    }

    _resolvingRuntimeConfig = true;
    final activeFetcher = fetcher ?? runtimeConfigFetcher;
    final ownedClient = (activeFetcher == null && client == null) ? http.Client() : null;
    final httpClient = client ?? ownedClient;

    try {
      final candidates = runtimeConfigCandidates(baseUri: effectiveBaseUri);
      String? resolvedUrl;
      for (final uri in candidates) {
        String? rawBody;
        if (activeFetcher != null) {
          rawBody = await activeFetcher(uri);
        } else if (httpClient != null) {
          try {
            final fetchUri = client == null
                ? uri.replace(
                    queryParameters: <String, String>{
                      'cb': DateTime.now().millisecondsSinceEpoch.toString(),
                    },
                  )
                : uri;
            final resp = await httpClient
                .get(
                  fetchUri,
                  headers: const <String, String>{
                    'Accept': 'application/json',
                    'Cache-Control': 'no-cache',
                  },
                )
                .timeout(const Duration(seconds: 4));
            if (resp.statusCode == 200) {
              rawBody = resp.body;
            }
          } catch (_) {
            rawBody = null;
          }
        }
        if (rawBody == null) continue;
        final parsed = parseRuntimeConfigBackendUrl(rawBody);
        if (parsed != null) {
          resolvedUrl = parsed;
          break;
        }
      }

      if (resolvedUrl == null) {
        return false;
      }
      final latestCurrent = sanitizeBackendUrl(_settings.backendWsUrl);
      final canOverrideLatest = latestCurrent.isEmpty ||
          _backendManagedByRuntimeConfig ||
          isBuiltInDefaultBackendUrl(latestCurrent) ||
          isEphemeralQuickTunnelUrl(latestCurrent);
      if (!forceRefresh && !canOverrideLatest) {
        return false;
      }
      if (resolvedUrl == latestCurrent) {
        return false;
      }
      await update(
        _settings.copyWith(backendWsUrl: resolvedUrl),
        managedByRuntimeConfig: true,
      );
      return true;
    } finally {
      ownedClient?.close();
      _resolvingRuntimeConfig = false;
    }
  }

  Future<void> update(AppSettings next, {bool? managedByRuntimeConfig}) async {
    final cleanedUrl = sanitizeBackendUrl(next.backendWsUrl);
    final urlChanged = cleanedUrl != _settings.backendWsUrl;
    if (managedByRuntimeConfig != null) {
      _backendManagedByRuntimeConfig = managedByRuntimeConfig;
    } else if (urlChanged) {
      _backendManagedByRuntimeConfig = false;
    }
    _settings = next.copyWith(backendWsUrl: cleanedUrl);
    notifyListeners();

    if (!useSharedPreferences) return;
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString(_keyBackendUrl, _settings.backendWsUrl);
      await prefs.setString(
        _keyBackendSource,
        _backendManagedByRuntimeConfig ? 'runtime_config' : 'manual',
      );
      await prefs.setString(_keyApiKey, _settings.apiKey);
      await prefs.setString(_keyThemeMode, _settings.themeMode.name);
      await prefs.setString(_keyTone, _settings.tone.apiValue);
      await prefs.setString(_keyMicMode, _settings.micInputMode.storageValue);
      await prefs.setBool(_keyPrivacy, _settings.offlinePrivacyOnly);
      await prefs.setString(_keyTargetQuery, _settings.selectedTargetQuery);
      await prefs.setBool(_keyTelemetry, _settings.telemetryOptIn);
      await prefs.setString(_keyDomain, _settings.domain.apiValue);
      await prefs.setBool(_keyTelemetryHud, _settings.showTelemetryHud);
      await prefs.setString(_keyAsrMode, _settings.asrMode.apiValue);
      await prefs.setInt(_keyPrefsSchemaVersion, _currentPrefsSchemaVersion);
      await prefs.setString(_keyVoicePersona, _settings.voicePersona);
      await prefs.setDouble(_keyPitch, _settings.pitch);
      await prefs.setDouble(_keyPace, _settings.pace);
      await prefs.setString(_keyVisuals3d, _settings.visuals3dMode.apiValue);
    } catch (_) {
      // Ignore storage persistence errors on restricted ephemeral contexts
    }
  }

  /// Sync speech preferences to /api/v1/user/speech-preferences without blocking UI.
  Future<void> syncSpeechPreferencesRemote({http.Client? client}) async {
    if (!_settings.hasConfiguredBackend || _settings.offlinePrivacyOnly) return;
    final parsed = Uri.tryParse(_settings.backendWsUrl.trim());
    if (parsed == null || parsed.host.isEmpty) return;
    final scheme = parsed.scheme == 'wss' || parsed.scheme == 'https' ? 'https' : 'http';
    final uri = parsed.replace(
      scheme: scheme,
      path: '/api/v1/user/speech-preferences',
      queryParameters: null,
    );
    final owned = client == null ? http.Client() : null;
    final activeClient = client ?? owned!;
    try {
      final headers = <String, String>{
        'Content-Type': 'application/json',
        if (_settings.apiKey.trim().isNotEmpty) 'X-API-Key': _settings.apiKey.trim(),
      };
      await activeClient
          .put(
            uri,
            headers: headers,
            body: jsonEncode(<String, dynamic>{
              'default_output_lang': _settings.selectedTargetQuery,
              'asr_mode': _settings.asrMode.apiValue,
              'prefs_schema_version': _currentPrefsSchemaVersion,
              'voice_persona': _settings.voicePersona,
              'pitch': (_settings.pitch - 1.0).clamp(-0.5, 0.5),
              'pace': _settings.pace.clamp(0.75, 1.35),
              'visuals_3d_mode': _settings.visuals3dMode.apiValue,
            }),
          )
          .timeout(const Duration(seconds: 4));
    } catch (_) {
      // Best-effort remote profile persistence; local SharedPreferences stays source of truth.
    } finally {
      owned?.close();
    }
  }

  static ThemeMode _parseThemeMode(String? raw) {
    switch ((raw ?? '').trim().toLowerCase()) {
      case 'light':
        return ThemeMode.light;
      case 'dark':
        return ThemeMode.dark;
      default:
        return ThemeMode.system;
    }
  }
}
