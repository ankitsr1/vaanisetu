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
  }) : _settings = initialSettings;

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

  final bool useSharedPreferences;
  final bool autoResolveRuntimeConfig;
  final Future<String?> Function(Uri configUri)? runtimeConfigFetcher;
  AppSettings _settings;
  bool _resolvingRuntimeConfig = false;
  bool _backendManagedByRuntimeConfig = false;

  AppSettings get value => _settings;
  bool get isBackendManagedByRuntimeConfig => _backendManagedByRuntimeConfig;

  static String sanitizeBackendUrl(String raw) {
    final trimmed = raw.trim();
    if (trimmed.isEmpty) return '';
    final parsed = Uri.tryParse(trimmed);
    if (parsed == null) return '';
    final scheme = parsed.scheme.toLowerCase();
    if (scheme != 'ws' && scheme != 'wss' && scheme != 'http' && scheme != 'https') {
      return '';
    }
    if (parsed.host.isEmpty) return '';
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
      } catch (_) {
        // Safe fallback in headless/sandbox environments without SharedPreferences plugin
      }
    }

    final queryOverride = extractQueryBackendOverride(overrideBaseUri);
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
            final resp = await httpClient
                .get(uri, headers: const <String, String>{'Accept': 'application/json'})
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
    } catch (_) {
      // Ignore storage persistence errors on restricted ephemeral contexts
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
