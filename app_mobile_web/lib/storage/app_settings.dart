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

  final bool useSharedPreferences;
  AppSettings _settings;

  AppSettings get value => _settings;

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
      } catch (_) {
        // Safe fallback in headless/sandbox environments without SharedPreferences plugin
      }
    }

    final queryOverride = extractQueryBackendOverride(overrideBaseUri);
    if (queryOverride != null && useSharedPreferences) {
      try {
        final prefs = await SharedPreferences.getInstance();
        await prefs.setString(_keyBackendUrl, queryOverride);
      } catch (_) {
        // Ignore storage persistence errors on restricted ephemeral contexts
      }
    }
    final effectiveBackend = queryOverride ??
        sanitizeBackendUrl(storedBackend ?? '') ;
    final defaultOrSavedBackend = effectiveBackend.isNotEmpty
        ? effectiveBackend
        : sanitizeBackendUrl(kDefaultBackendWsUrl);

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

  Future<void> update(AppSettings next) async {
    _settings = next.copyWith(
      backendWsUrl: sanitizeBackendUrl(next.backendWsUrl),
    );
    notifyListeners();

    if (!useSharedPreferences) return;
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString(_keyBackendUrl, _settings.backendWsUrl);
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
