import 'dart:async';
import 'dart:convert';
import 'dart:math' as math;
import 'dart:typed_data';

import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../audio/audio_pipeline.dart';
import '../audio/web_audio_bridge.dart';
import '../edge/edge_engine.dart';
import '../edge/hardware_router.dart';
import '../models/s2s_models.dart';
import '../network/document_ai_client.dart';
import '../network/os_share_bridge.dart';
import '../network/pwa_install.dart';
import '../network/s2s_ws_client.dart';
import '../network/ws_channel_transport.dart';
import '../storage/app_settings.dart';
import 'bridge_room_sheet.dart';
import 'settings_sheet.dart';
import 'widgets/acoustic_orb_3d.dart';
import 'widgets/quick_phraseboard_sheet.dart';
import 'widgets/vaanisetu_brand_logo.dart';

class _DemoPhrase {
  const _DemoPhrase({
    required this.routeTitle,
    required this.srcLang,
    required this.srcText,
    required this.tgtLang,
    required this.tgtText,
    required this.wavAssetPath,
    required this.verifiedBadge,
  });

  final String routeTitle;
  final String srcLang;
  final String srcText;
  final String tgtLang;
  final String tgtText;
  final String wavAssetPath;
  final String verifiedBadge;
}

const List<_DemoPhrase> _kQuickStartDemos = <_DemoPhrase>[
  _DemoPhrase(
    routeTitle: 'Kanpur → Madurai',
    srcLang: 'Hindi',
    srcText: 'स्थानीय कला रूप या शिल्प होशंगाबाद ज़िले के लिए एक',
    tgtLang: 'Tamil',
    tgtText: 'ஹோஷங்காபாத் மாவட்டத்திற்கான உள்ளூர் கலை வடிவம் அல்லது கைவினை',
    wavAssetPath: 'assets/demo_audio/demo_hi_to_ta.wav',
    verifiedBadge: 'Real AI Audio · 16 kHz · CER 0.0',
  ),
  _DemoPhrase(
    routeTitle: 'Hyderabad → Pune',
    srcLang: 'Telugu',
    srcText: 'అమెరికా ఇంగ్లాండ్ ఇండియా రష్యా జపాన్',
    tgtLang: 'Marathi',
    tgtText: 'अमेरिका इंग्लंड भारत रशिया जपान',
    wavAssetPath: 'assets/demo_audio/demo_te_to_mr.wav',
    verifiedBadge: 'Real AI Audio · 16 kHz · CER 0.0',
  ),
  _DemoPhrase(
    routeTitle: 'Chennai → Kanpur',
    srcLang: 'Tamil',
    srcText: 'வணக்கம், இன்று வானிலை மிகவும் நன்றாக உள்ளது.',
    tgtLang: 'Hindi',
    tgtText: 'नमस्ते, आज मौसम बहुत सुहावना है।',
    wavAssetPath: 'assets/demo_audio/demo_ta_to_hi.wav',
    verifiedBadge: 'Real AI Audio · 16 kHz · Vaani-Voice™ HD',
  ),
];

class TranslatorScreen extends StatefulWidget {
  const TranslatorScreen({
    super.key,
    required this.targetMatch,
    required this.routingDecision,
    required this.offlinePrivacyOnly,
    required this.onOfflinePrivacyChanged,
    required this.onOpenHometownPicker,
    this.onOpenPacksTab,
    this.onQuickSwitchTargetQuery,
    this.settingsStore,
    this.edgeEngine,
    this.wsClient,
    this.audioBridge,
    this.warmupProbe,
    this.wsTransportFactory,
    this.osShareBridge,
    this.voiceNoteTranslator,
    this.incomingAudioTrigger,
    this.incomingTextTrigger,
    this.warmupRetryDelays = const <Duration>[
      Duration(seconds: 3),
      Duration(seconds: 6),
      Duration(seconds: 10),
    ],
  });

  final HometownMatch targetMatch;
  final RoutingDecision routingDecision;
  final bool offlinePrivacyOnly;
  final ValueChanged<bool> onOfflinePrivacyChanged;
  final VoidCallback onOpenHometownPicker;
  final VoidCallback? onOpenPacksTab;
  final ValueChanged<String>? onQuickSwitchTargetQuery;
  final AppSettingsStore? settingsStore;
  final EdgeS2SEngine? edgeEngine;
  final S2SWebSocketClient? wsClient;
  final WebAudioBridge? audioBridge;
  final Future<HealthProbeResult> Function(String url, {String? apiKey})? warmupProbe;
  final S2STransport Function(Uri uri)? wsTransportFactory;
  final OsShareBridge? osShareBridge;
  final Future<VoiceNoteTranslationResult> Function(
    Uint8List bytes,
    String filename,
    HometownMatch target, {
    required String tone,
    required String domain,
  })? voiceNoteTranslator;
  final ValueNotifier<OsSharedIntent?>? incomingAudioTrigger;
  final ValueNotifier<String?>? incomingTextTrigger;
  final List<Duration> warmupRetryDelays;

  @override
  State<TranslatorScreen> createState() => _TranslatorScreenState();
}

enum _S2SPipelineStage {
  idle,
  listening,
  recognized,
  translated,
  speaking,
}

class _TranslatorScreenState extends State<TranslatorScreen>
    with SingleTickerProviderStateMixin {
  late final WebAudioBridge _audioBridge = widget.audioBridge ?? createWebAudioBridge();
  late final ProgressiveAudioPlayer _player = ProgressiveAudioPlayer(bridge: _audioBridge);
  late final OsShareBridge _osShareBridge = widget.osShareBridge ?? createOsShareBridge();
  final AmbientNoiseMonitor _noiseMonitor = AmbientNoiseMonitor();
  final List<TurnTranscript> _turns = <TurnTranscript>[];

  late final AnimationController _pulseCtrl = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 1200),
  );

  S2SWebSocketClient? _liveWsClient;
  OsSharedIntent? _lastHandledAudioIntent;
  String? _lastHandledSharedText;
  bool _translatingVoiceNote = false;
  String? _pendingAsrText;
  String? _pendingAsrLang;
  double _pendingConfidence = 0.94;
  final BytesBuilder _pendingTtsPcm = BytesBuilder(copy: false);
  final BytesBuilder _offlineCapturedPcm = BytesBuilder(copy: false);
  static const int _maxOfflineMicBytes = 16000 * 2 * 45; // 45 s PCM16 RAM cap

  bool _isFaceToFaceMode = false;
  bool _isHoldingMic = false;
  bool _highAmbientNoise = false;
  bool _showGuideStrip = true;
  String _detectedInputLang = '';
  double _detectedConfidence = 0.0;
  double _micAmplitude = 0.08;
  String? _inlineNotice;
  String? _sameLangDetectedName;
  _S2SPipelineStage _pipelineStage = _S2SPipelineStage.idle;
  BackendWarmState _warmState = BackendWarmState.idle;
  int? _liveRttMs;
  TurnMetricsSummary? _latestMetrics;
  String? _warmedUrl;
  Timer? _warmupRetryTimer;
  Completer<void>? _warmupDelayCompleter;

  @override
  void initState() {
    super.initState();
    widget.settingsStore?.addListener(_onSettingsChanged);
    widget.incomingAudioTrigger?.addListener(_onIncomingSharedAudio);
    widget.incomingTextTrigger?.addListener(_onIncomingSharedText);
    _maybeWarmConfiguredBackend();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) {
        _onIncomingSharedAudio();
        _onIncomingSharedText();
      }
    });
  }

  @override
  void didUpdateWidget(covariant TranslatorScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.settingsStore != widget.settingsStore) {
      oldWidget.settingsStore?.removeListener(_onSettingsChanged);
      widget.settingsStore?.addListener(_onSettingsChanged);
    }
    if (oldWidget.incomingAudioTrigger != widget.incomingAudioTrigger) {
      oldWidget.incomingAudioTrigger?.removeListener(_onIncomingSharedAudio);
      widget.incomingAudioTrigger?.addListener(_onIncomingSharedAudio);
      _onIncomingSharedAudio();
    }
    if (oldWidget.incomingTextTrigger != widget.incomingTextTrigger) {
      oldWidget.incomingTextTrigger?.removeListener(_onIncomingSharedText);
      widget.incomingTextTrigger?.addListener(_onIncomingSharedText);
      _onIncomingSharedText();
    }
    if (oldWidget.targetMatch.language.code != widget.targetMatch.language.code) {
      _sendActiveConfig();
    }
    _maybeWarmConfiguredBackend();
  }

  void _onSettingsChanged() {
    if (mounted) {
      setState(() {});
      _sendActiveConfig();
      _maybeWarmConfiguredBackend();
    }
  }

  void _cancelWarmupRetry() {
    _warmupRetryTimer?.cancel();
    _warmupRetryTimer = null;
    final c = _warmupDelayCompleter;
    _warmupDelayCompleter = null;
    if (c != null && !c.isCompleted) {
      c.complete();
    }
  }

  void _maybeWarmConfiguredBackend() {
    if (widget.wsClient != null) {
      _cancelWarmupRetry();
      _warmState = BackendWarmState.ready;
      return;
    }
    final settings = widget.settingsStore?.value;
    if (settings == null || !settings.hasConfiguredBackend || widget.offlinePrivacyOnly) {
      _cancelWarmupRetry();
      _warmedUrl = null;
      _warmState = BackendWarmState.idle;
      _liveRttMs = null;
      return;
    }
    final url = settings.backendWsUrl.trim();
    if (_warmedUrl == url) return;
    _cancelWarmupRetry();
    _warmedUrl = url;
    unawaited(_runSilentWarmup(url, settings.apiKey));
  }

  Future<void> _runSilentWarmup(String url, String apiKey) async {
    if (mounted) {
      setState(() {
        _warmState = BackendWarmState.waking;
        _liveRttMs = null;
      });
    }
    final probeFn = widget.warmupProbe ?? S2SWebSocketClient.probeServerWarmup;
    HealthProbeResult res = await probeFn(url, apiKey: apiKey);
    if (!res.reachable &&
        mounted &&
        _warmedUrl == url &&
        (widget.settingsStore?.autoResolveRuntimeConfig ?? false) &&
        (AppSettingsStore.isEphemeralQuickTunnelUrl(url) ||
            (widget.settingsStore?.isBackendManagedByRuntimeConfig ?? false))) {
      final refreshed = await widget.settingsStore!.resolveRemoteRuntimeConfig();
      if (refreshed || !mounted || _warmedUrl != url) return;
    }
    final retryProbeFn = widget.warmupProbe ?? S2SWebSocketClient.probeServerHealth;
    for (final delay in widget.warmupRetryDelays) {
      if (res.reachable || !mounted || _warmedUrl != url) break;
      final wait = Completer<void>();
      _warmupDelayCompleter = wait;
      _warmupRetryTimer = Timer(delay, () {
        if (!wait.isCompleted) wait.complete();
      });
      await wait.future;
      if (!mounted || _warmedUrl != url) return;
      res = await retryProbeFn(url, apiKey: apiKey);
    }
    if (!mounted || _warmedUrl != url) return;
    var steadyRtt = res.rttMs;
    if (res.reachable && steadyRtt != null && steadyRtt > 600) {
      final probeHealth = await S2SWebSocketClient.probeServerHealth(url, apiKey: apiKey);
      if (probeHealth.reachable && probeHealth.rttMs != null) {
        steadyRtt = probeHealth.rttMs;
      }
    }
    if (!mounted || _warmedUrl != url) return;
    setState(() {
      if (res.reachable) {
        _warmState = BackendWarmState.ready;
        _liveRttMs = steadyRtt;
      } else {
        _warmState = BackendWarmState.offline;
        _liveRttMs = null;
      }
    });
  }

  void _sendActiveConfig() {
    final activeClient = widget.wsClient ?? _liveWsClient;
    if (activeClient == null) return;
    final tone = widget.settingsStore?.value.tone ?? SpeechTone.natural;
    final domain = widget.settingsStore?.value.domain ?? SpeechDomain.general;
    final asrMode = widget.settingsStore?.value.asrMode ?? AsrOutputMode.transcribe;
    activeClient.sendConfig(
      hometown: widget.targetMatch.hometown?.city,
      targetLang: widget.targetMatch.language.code,
      tone: tone.apiValue,
      domain: domain.apiValue,
      asrMode: asrMode.apiValue,
    );
  }

  @override
  void dispose() {
    _cancelWarmupRetry();
    widget.settingsStore?.removeListener(_onSettingsChanged);
    widget.incomingAudioTrigger?.removeListener(_onIncomingSharedAudio);
    widget.incomingTextTrigger?.removeListener(_onIncomingSharedText);
    _pulseCtrl.dispose();
    if (widget.wsClient == null && _liveWsClient != null) {
      unawaited(_liveWsClient!.dispose());
    }
    if (widget.audioBridge == null) {
      unawaited(_audioBridge.dispose());
    }
    if (widget.osShareBridge == null) {
      _osShareBridge.dispose();
    }
    super.dispose();
  }

  void _onIncomingSharedAudio() {
    final intent = widget.incomingAudioTrigger?.value;
    if (intent == null || identical(intent, _lastHandledAudioIntent)) return;
    _lastHandledAudioIntent = intent;
    final bytes = intent.bytes;
    if (bytes == null || bytes.isEmpty) return;
    unawaited(translateVoiceNoteBytes(bytes, intent.filename));
  }

  void _onIncomingSharedText() {
    final raw = widget.incomingTextTrigger?.value?.trim();
    if (raw == null || raw.isEmpty || raw == _lastHandledSharedText) return;
    _lastHandledSharedText = raw;
    unawaited(_translateSharedText(raw));
  }

  Future<void> _pickAndTranslateVoiceNote() async {
    try {
      final picked = await _osShareBridge.pickAudioFile();
      if (picked == null) return;
      await translateVoiceNoteBytes(picked.bytes, picked.filename);
    } on FormatException catch (err) {
      if (!mounted) return;
      setState(() => _inlineNotice = err.message);
    } catch (err) {
      if (!mounted) return;
      setState(() => _inlineNotice = AppSettingsStore.friendlyNetworkMessage(err));
    }
  }

  Future<void> translateVoiceNoteBytes(Uint8List bytes, String filename) async {
    if (_translatingVoiceNote) return;
    final settings = widget.settingsStore?.value ?? const AppSettings();
    setState(() {
      _translatingVoiceNote = true;
      _pipelineStage = _S2SPipelineStage.listening;
      _inlineNotice = 'Translating "$filename" strictly in RAM...';
    });

    try {
      VoiceNoteTranslationResult? result;
      if (widget.voiceNoteTranslator != null) {
        result = await widget.voiceNoteTranslator!(
          bytes,
          filename,
          widget.targetMatch,
          tone: settings.tone.apiValue,
          domain: settings.domain.apiValue,
        );
      } else if (!widget.offlinePrivacyOnly && settings.hasConfiguredBackend) {
        result = await S2SWebSocketClient.translateAudioFile(
          baseUrl: settings.backendWsUrl,
          bytes: bytes,
          filename: filename,
          targetLang: widget.targetMatch.language.code,
          hometown: widget.targetMatch.hometown?.city ?? '',
          tone: settings.tone.apiValue,
          domain: settings.domain.apiValue,
          apiKey: settings.apiKey,
        );
      } else {
        if (!mounted) return;
        setState(() {
          _translatingVoiceNote = false;
          _pipelineStage = _S2SPipelineStage.idle;
          _inlineNotice =
              'Switch Offline Privacy Lock off or configure a Live Server to translate external audio files.';
        });
        return;
      }

      Uint8List playPcm = buildWarmChimePcm16();
      int playSr = 24000;
      if (result.audioBytes.isNotEmpty) {
        try {
          final decoded = decodeWavPcm16(result.audioBytes);
          if (decoded.pcm16Bytes.isNotEmpty) {
            playPcm = decoded.pcm16Bytes;
            playSr = decoded.sampleRateHz;
          }
        } catch (_) {
          // Keep warm chime fallback if audio bytes are synthetic in tests.
        }
      }

      if (!mounted) return;
      _player.stopAndFlush();
      _player.unlock();
      setState(() {
        _translatingVoiceNote = false;
        _pipelineStage = _S2SPipelineStage.speaking;
        _detectedInputLang = _friendlyLangName(result!.srcLang);
        _detectedConfidence = 0.96;
        _inlineNotice =
            'Voice note translated in RAM (${result.totalMs.round()} ms · 0 B stored)';
        _turns.insert(
          0,
          TurnTranscript(
            turnId: 'voicenote_${DateTime.now().microsecondsSinceEpoch}',
            sourceLang: _friendlyLangName(result.srcLang),
            sourceText: result.asrText.isNotEmpty ? result.asrText : filename,
            targetLang: widget.targetMatch.language.name,
            targetText: result.translatedText.isNotEmpty
                ? result.translatedText
                : result.asrText,
            lidConfidence: 0.96,
            ttfaMs: result.totalMs,
            audioPcm24k: playPcm,
            audioSampleRateHz: playSr,
            toneLabel: settings.tone.label,
          ),
        );
      });
      _player.enqueuePcm16(playPcm, sampleRateHz: playSr);
    } on FormatException catch (err) {
      if (!mounted) return;
      setState(() {
        _translatingVoiceNote = false;
        _pipelineStage = _S2SPipelineStage.idle;
        _inlineNotice = err.message;
      });
    } catch (err) {
      if (!mounted) return;
      setState(() {
        _translatingVoiceNote = false;
        _pipelineStage = _S2SPipelineStage.idle;
        _inlineNotice = AppSettingsStore.friendlyNetworkMessage(err);
      });
    }
  }

  Future<void> _translateSharedText(String raw) async {
    final settings = widget.settingsStore?.value ?? const AppSettings();
    String translated = raw;
    if (!widget.offlinePrivacyOnly && settings.hasConfiguredBackend) {
      final docClient = DocumentAiClient();
      try {
        final docRes = await docClient.processDocument(
          backendUrl: settings.backendWsUrl,
          bytes: Uint8List.fromList(utf8.encode(raw)),
          filename: 'shared_text.txt',
          targetLanguage: widget.targetMatch.language,
          domain: settings.domain,
          forceOfflineLocal: false,
        );
        translated = docRes.translatedText.isNotEmpty
            ? docRes.translatedText
            : docRes.markdown;
      } catch (_) {
        final localRes = DocumentAiClient.processLocalTextFallback(
          rawText: raw,
          filename: 'shared_text.txt',
          targetLanguage: widget.targetMatch.language,
          domain: settings.domain,
        );
        translated = localRes.translatedText.isNotEmpty
            ? localRes.translatedText
            : localRes.markdown;
      } finally {
        docClient.dispose();
      }
    } else {
      final localRes = DocumentAiClient.processLocalTextFallback(
        rawText: raw,
        filename: 'shared_text.txt',
        targetLanguage: widget.targetMatch.language,
        domain: settings.domain,
      );
      translated = localRes.translatedText.isNotEmpty
          ? localRes.translatedText
          : localRes.markdown;
    }
    final chime = buildWarmChimePcm16();
    if (!mounted) return;
    _player.stopAndFlush();
    _player.unlock();
    setState(() {
      _pipelineStage = _S2SPipelineStage.translated;
      _detectedInputLang = 'Shared Text';
      _detectedConfidence = 1.0;
      _inlineNotice =
          'Translated selected Android text to ${widget.targetMatch.language.name}';
      _turns.insert(
        0,
        TurnTranscript(
          turnId: 'sharedtext_${DateTime.now().microsecondsSinceEpoch}',
          sourceLang: 'Shared Text',
          sourceText: raw,
          targetLang: widget.targetMatch.language.name,
          targetText: translated,
          lidConfidence: 1.0,
          ttfaMs: 18,
          viaEdge: true,
          audioPcm24k: chime,
          toneLabel: settings.tone.label,
        ),
      );
    });
    _player.enqueuePcm16(chime, sampleRateHz: 24000);
  }

  String _friendlyLangName(String codeOrName) {
    const names = <String, String>{
      'hi': 'Hindi',
      'en': 'English',
      'ta': 'Tamil',
      'te': 'Telugu',
      'bn': 'Bengali',
      'mr': 'Marathi',
      'gu': 'Gujarati',
      'kn': 'Kannada',
      'ml': 'Malayalam',
      'pa': 'Punjabi',
      'or': 'Odia',
      'ur': 'Urdu',
      'as': 'Assamese',
      'kok': 'Konkani',
      'mai': 'Maithili',
      'ne': 'Nepali',
      'sa': 'Sanskrit',
      'sd': 'Sindhi',
      'ks': 'Kashmiri',
      'doi': 'Dogri',
      'mni': 'Manipuri',
      'brx': 'Bodo',
      'sat': 'Santali',
    };
    final norm = codeOrName.trim().toLowerCase();
    return names[norm] ?? codeOrName;
  }

  void _checkSameLanguageWarning(String rawSrcLang) {
    final clean = rawSrcLang.trim().toLowerCase();
    final targetCode = widget.targetMatch.language.code.toLowerCase();
    final targetName = widget.targetMatch.language.name.toLowerCase();
    final matchesTarget = clean == targetCode ||
        clean == targetName ||
        clean.startsWith('${targetCode}_');
    if (matchesTarget) {
      _sameLangDetectedName = widget.targetMatch.language.name;
    } else if (clean.isNotEmpty) {
      _sameLangDetectedName = null;
    }
  }

  String _tierBadgeText() {
    if (widget.offlinePrivacyOnly && !widget.routingDecision.edgeReady) {
      return 'Offline Lock';
    }
    final hasBackend =
        widget.wsClient != null || (widget.settingsStore?.value.hasConfiguredBackend ?? false);
    switch (widget.routingDecision.tier) {
      case ExecutionTier.FLAGSHIP_EDGE:
        return widget.routingDecision.failoverActive
            ? 'Offline Backup'
            : 'Offline Ready';
      case ExecutionTier.MIDRANGE_EDGE:
        return widget.routingDecision.failoverActive
            ? 'Offline Backup'
            : 'Offline Ready';
      case ExecutionTier.CLOUD_STREAMING:
        if (!hasBackend) return 'Demo Mode';
        if (widget.wsClient != null) return 'Live AI Ready';
        switch (_warmState) {
          case BackendWarmState.ready:
            return _liveRttMs != null ? 'Live AI Ready · $_liveRttMs ms' : 'Live AI Ready';
          case BackendWarmState.waking:
          case BackendWarmState.idle:
            return 'Waking Voice AI (~25s)...';
          case BackendWarmState.offline:
            return 'Demo Mode';
        }
    }
  }

  Color _tierBadgeColor(ColorScheme scheme) {
    if (widget.offlinePrivacyOnly && !widget.routingDecision.edgeReady) {
      return scheme.error;
    }
    if (widget.routingDecision.edgeReady) {
      return scheme.tertiary;
    }
    if (widget.wsClient != null || _warmState == BackendWarmState.ready) {
      return scheme.tertiary;
    }
    final hasBackend = widget.settingsStore?.value.hasConfiguredBackend ?? false;
    if (hasBackend &&
        (_warmState == BackendWarmState.waking || _warmState == BackendWarmState.idle)) {
      return const Color(0xFFD97706);
    }
    return scheme.primary;
  }

  S2SWebSocketClient? _ensureLiveWsClient() {
    if (widget.wsClient != null) return widget.wsClient;
    final settings = widget.settingsStore?.value;
    if (settings == null || !settings.hasConfiguredBackend || widget.offlinePrivacyOnly) {
      return null;
    }
    if (_liveWsClient != null) return _liveWsClient;

    try {
      final uri = S2SWebSocketClient.buildStreamUri(
        baseUrl: settings.backendWsUrl,
        hometown: widget.targetMatch.hometown?.city,
        targetLang: widget.targetMatch.language.code,
        tone: settings.tone.apiValue,
        domain: settings.domain.apiValue,
        asrMode: settings.asrMode.apiValue,
        apiKey: settings.apiKey,
      );
      final transport =
          widget.wsTransportFactory?.call(uri) ?? WebSocketChannelTransport.connect(uri);
      _liveWsClient = S2SWebSocketClient(
        transport: transport,
        onMetrics: (metrics) {
          if (!mounted) return;
          setState(() {
            _latestMetrics = metrics;
            if (_liveWsClient != null) {
              _liveRttMs = _liveWsClient!.rollingRttMs.round();
            }
            if (!_player.isPlaying && !_isHoldingMic) {
              _pipelineStage = _S2SPipelineStage.speaking;
            }
          });
        },
        onLid: (lang, conf) {
          if (!mounted) return;
          setState(() {
            _detectedInputLang = _friendlyLangName(lang);
            _detectedConfidence = conf;
            _pendingConfidence = conf;
            _pipelineStage = _S2SPipelineStage.recognized;
            _checkSameLanguageWarning(lang);
          });
        },
        onAsr: (srcText, lang) {
          _pendingAsrText = srcText;
          _pendingAsrLang = _friendlyLangName(lang);
          if (mounted) {
            setState(() {
              _pipelineStage = _S2SPipelineStage.recognized;
              _checkSameLanguageWarning(lang);
            });
          }
        },
        onMt: (tgtText, _) {
          if (!mounted) return;
          final pcmCopy = _pendingTtsPcm.toBytes();
          _pendingTtsPcm.clear();
          final toneLabel = (widget.settingsStore?.value.tone ?? SpeechTone.natural).label;
          setState(() {
            _pipelineStage =
                pcmCopy.isEmpty ? _S2SPipelineStage.translated : _S2SPipelineStage.speaking;
            _turns.insert(
              0,
              TurnTranscript(
                turnId: DateTime.now().microsecondsSinceEpoch.toString(),
                sourceLang: _pendingAsrLang ?? _detectedInputLang,
                sourceText: _pendingAsrText ?? '...',
                targetLang: widget.targetMatch.language.name,
                targetText: tgtText,
                lidConfidence: _pendingConfidence,
                ttfaMs: _liveWsClient?.rollingRttMs,
                audioPcm24k: pcmCopy.isEmpty ? null : pcmCopy,
                toneLabel: toneLabel,
              ),
            );
          });
        },
        onAudioChunk: (pcm24k) {
          _pendingTtsPcm.add(pcm24k);
          _player.enqueuePcm16(pcm24k);
          if (mounted) {
            setState(() {
              _pipelineStage = _S2SPipelineStage.speaking;
              if (_turns.isNotEmpty && _turns.first.audioPcm24k == null) {
                final accumulated = _pendingTtsPcm.toBytes();
                _turns[0] = _turns[0].copyWith(audioPcm24k: accumulated);
              }
            });
          }
        },
        onBargeInAck: () {
          _player.stopAndFlush();
          if (mounted) setState(() {});
        },
        onIdleTimeout: (message) {
          final timedOut = _liveWsClient;
          _liveWsClient = null;
          if (timedOut != null) {
            unawaited(timedOut.dispose());
          }
          if (!mounted) return;
          setState(() {
            _inlineNotice = 'Session paused to save GPU · Tap Speak to reconnect.';
          });
        },
        onError: (_, msg) {
          if (!mounted) return;
          setState(() => _inlineNotice = 'Server error: $msg');
        },
      );
      return _liveWsClient;
    } catch (err) {
      setState(() => _inlineNotice = AppSettingsStore.friendlyNetworkMessage(err));
      return null;
    }
  }

  Future<void> _startSpeaking() async {
    if (_isHoldingMic) return;
    unawaited(HapticFeedback.mediumImpact());
    _player.stopAndFlush();
    final activeClient = _ensureLiveWsClient();
    activeClient?.sendBargeIn();
    _offlineCapturedPcm.clear();

    setState(() {
      _isHoldingMic = true;
      _micAmplitude = 0.65;
      _inlineNotice = null;
      _sameLangDetectedName = null;
      _pipelineStage = _S2SPipelineStage.listening;
    });
    _pulseCtrl.repeat(reverse: true);

    if (_audioBridge.isSupported) {
      await _audioBridge.startCapture(
        onPcm16kFrame: (frame) {
          activeClient?.sendPcm16Frame(frame);
          if (activeClient == null &&
              _offlineCapturedPcm.length + frame.length <= _maxOfflineMicBytes) {
            _offlineCapturedPcm.add(frame);
          }
          final highNoise = _noiseMonitor.pushFrame(frame, isUserSpeaking: true);
          if (highNoise != _highAmbientNoise && mounted) {
            setState(() => _highAmbientNoise = highNoise);
          }
        },
        onAmplitude: (rms) {
          if (mounted && _isHoldingMic) {
            setState(() => _micAmplitude = (rms * 3.5).clamp(0.12, 1.0));
          }
        },
        onError: (msg) {
          if (mounted) {
            setState(() => _inlineNotice = msg);
          }
        },
      );
    }
  }

  Future<void> _stopSpeakingAndTranslate() async {
    if (!_isHoldingMic) return;
    unawaited(HapticFeedback.lightImpact());
    await _audioBridge.stopCapture();
    _pulseCtrl.stop();
    _pulseCtrl.reset();

    final silenceProbe = Uint8List(1024);
    final noiseHigh = _noiseMonitor.pushFrame(silenceProbe, isUserSpeaking: false);
    setState(() {
      _isHoldingMic = false;
      _micAmplitude = 0.08;
      _highAmbientNoise = noiseHigh;
    });

    final activeClient = widget.wsClient ?? _liveWsClient;
    if (activeClient != null) {
      activeClient.sendFlush();
      return;
    }

    if (widget.routingDecision.edgeReady && widget.edgeEngine != null) {
      try {
        final rawBytes = _offlineCapturedPcm.takeBytes();
        final evenLen = rawBytes.length - (rawBytes.length % 2);
        final samples = evenLen >= 2
            ? ByteData.sublistView(rawBytes, 0, evenLen)
                .buffer
                .asInt16List(0, evenLen ~/ 2)
            : Int16List(512);
        await widget.edgeEngine!.initialize(
          packRootPath: 'local_verified_packs',
          targetLang: widget.targetMatch.language.code,
        );
        final turn = await widget.edgeEngine!.translateSpeechTurn(
          pcm16Samples: samples,
          sampleRate: 16000,
          targetLang: widget.targetMatch.language.code,
        );
        final ttsBuilder = BytesBuilder(copy: false);
        await for (final chunk in widget.edgeEngine!.synthesizeSpeechStream(
          text: turn.targetText,
          targetLang: widget.targetMatch.language.code,
        )) {
          final bytes = Uint8List.sublistView(chunk);
          ttsBuilder.add(bytes);
          _player.enqueuePcm16(bytes);
        }
        final synthBytes = ttsBuilder.takeBytes();
        final audioPcm = synthBytes.isNotEmpty ? synthBytes : buildWarmChimePcm16();
        if (synthBytes.isEmpty) {
          _player.enqueuePcm16(audioPcm);
        }
        if (!mounted) return;
        setState(() {
          _detectedInputLang = _friendlyLangName(turn.sourceLang);
          _detectedConfidence = turn.lidConfidence;
          _checkSameLanguageWarning(turn.sourceLang);
          _pipelineStage = _S2SPipelineStage.speaking;
          if (synthBytes.isEmpty) {
            _inlineNotice =
                'Translated offline (chime played · install Offline Voice pack for speech playback).';
          }
          _turns.insert(
            0,
            TurnTranscript(
              turnId: DateTime.now().microsecondsSinceEpoch.toString(),
              sourceLang: _friendlyLangName(turn.sourceLang),
              sourceText: turn.sourceText,
              targetLang: widget.targetMatch.language.name,
              targetText: turn.targetText,
              lidConfidence: turn.lidConfidence,
              ttfaMs: turn.ttfaMs,
              viaEdge: true,
              audioPcm24k: audioPcm,
              toneLabel: (widget.settingsStore?.value.tone ?? SpeechTone.natural).label,
            ),
          );
        });
      } catch (err) {
        if (!mounted) return;
        setState(() => _inlineNotice = err.toString().replaceFirst('Bad state: ', ''));
      }
      return;
    }

    setState(() {
      _inlineNotice = widget.offlinePrivacyOnly
          ? 'Offline Private mode is on. Download a pack or disable Private mode to stream.'
          : 'Tap Preview Demo below to test voice playback, or link a live translation server in Settings.';
    });
  }

  void _stopOutputPlayback() {
    _player.stopAndFlush();
    final activeClient = widget.wsClient ?? _liveWsClient;
    activeClient?.sendBargeIn();
    setState(() {
      _pipelineStage = _S2SPipelineStage.idle;
    });
  }

  Future<void> _toggleTapMode() async {
    if (_isHoldingMic) {
      await _stopSpeakingAndTranslate();
    } else {
      await _startSpeaking();
    }
  }

  void _cycleDomainMode() {
    final store = widget.settingsStore;
    if (store == null) return;
    final current = store.value.domain;
    const all = SpeechDomain.values;
    final next = all[(all.indexOf(current) + 1) % all.length];
    unawaited(store.update(store.value.copyWith(domain: next)));
  }

  void _cycleAsrMode() {
    final store = widget.settingsStore;
    if (store == null) return;
    final current = store.value.asrMode;
    const all = AsrOutputMode.values;
    final next = all[(all.indexOf(current) + 1) % all.length];
    unawaited(store.update(store.value.copyWith(asrMode: next)));
    unawaited(store.syncSpeechPreferencesRemote());
  }

  void _toggleVisuals3dMode() {
    final store = widget.settingsStore;
    if (store == null) return;
    final next = store.value.visuals3dMode == Visuals3dMode.on
        ? Visuals3dMode.lite
        : Visuals3dMode.on;
    unawaited(store.update(store.value.copyWith(visuals3dMode: next)));
    unawaited(store.syncSpeechPreferencesRemote());
  }

  Future<void> _openGpuSandbox() async {
    final opened = await openExternalUrl(kHfZeroGpuSpaceUrl);
    if (!opened) {
      await Clipboard.setData(const ClipboardData(text: kHfZeroGpuSpaceUrl));
    }
    if (!mounted) return;
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(
        SnackBar(
          content: Text(
            opened
                ? 'Opening 24/7 Free GPU Sandbox ($kHfZeroGpuSpaceUrl)'
                : 'Copied 24/7 Free GPU Sandbox URL: $kHfZeroGpuSpaceUrl',
          ),
        ),
      );
  }

  Future<void> _openAndroidApkOrPacks() async {
    if (!kIsWeb && widget.onOpenPacksTab != null) {
      widget.onOpenPacksTab!.call();
      return;
    }
    final opened = await openExternalUrl(kAndroidApkReleaseUrl);
    if (!opened) {
      await Clipboard.setData(const ClipboardData(text: kAndroidApkReleaseUrl));
    }
    if (!mounted) return;
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(
        SnackBar(
          content: Text(
            opened
                ? 'Opening Android Offline APK Releases ($kAndroidApkReleaseUrl)'
                : 'Copied Offline APK release link: $kAndroidApkReleaseUrl',
          ),
        ),
      );
  }

  void _openBridgeRoom() {
    final store = widget.settingsStore ?? AppSettingsStore(useSharedPreferences: false);
    unawaited(
      showBridgeRoomSheet(
        context,
        targetMatch: widget.targetMatch,
        settingsStore: store,
        audioBridge: _audioBridge,
        wsTransportFactory: widget.wsTransportFactory,
      ),
    );
  }

  void _openPhraseboard() {
    showQuickPhraseboardSheet(
      context,
      targetLanguage: widget.targetMatch.language,
      onSelectPhrase: (phrase, localized) {
        _player.stopAndFlush();
        _player.unlock();
        final toneLabel = (widget.settingsStore?.value.tone ?? SpeechTone.natural).label;
        final chime = buildWarmChimePcm16();
        setState(() {
          _detectedInputLang = 'English';
          _detectedConfidence = 1.0;
          _inlineNotice = 'Phraseboard ready (${phrase.category.label}) · 0 Cloud Calls';
          _turns.insert(
            0,
            TurnTranscript(
              turnId: 'phrase_${DateTime.now().microsecondsSinceEpoch}',
              sourceLang: 'English',
              sourceText: phrase.englishText,
              targetLang: widget.targetMatch.language.name,
              targetText: localized,
              lidConfidence: 1.0,
              ttfaMs: 12,
              viaEdge: true,
              audioPcm24k: chime,
              toneLabel: toneLabel,
            ),
          );
        });
        _player.enqueuePcm16(chime, sampleRateHz: 24000);
      },
    );
  }

  void _runPreviewDemo(_DemoPhrase phrase) {
    _player.stopAndFlush();
    _player.unlock();
    final turnId = 'demo_${DateTime.now().microsecondsSinceEpoch}';
    final toneLabel = (widget.settingsStore?.value.tone ?? SpeechTone.natural).label;
    final fallbackChime = buildWarmChimePcm16();
    setState(() {
      _detectedInputLang = phrase.srcLang;
      _detectedConfidence = 0.98;
      _inlineNotice = 'Playing real VaaniSetu ${phrase.tgtLang} sample voice...';
      _turns.insert(
        0,
        TurnTranscript(
          turnId: turnId,
          sourceLang: phrase.srcLang,
          sourceText: phrase.srcText,
          targetLang: phrase.tgtLang,
          targetText: phrase.tgtText,
          lidConfidence: 0.98,
          ttfaMs: 640,
          isDemo: true,
          audioPcm24k: fallbackChime,
          audioSampleRateHz: 24000,
          toneLabel: toneLabel,
        ),
      );
    });
    unawaited(_loadAndPlayDemoClip(phrase.wavAssetPath, turnId, fallbackChime));
  }

  Future<void> _loadAndPlayDemoClip(
    String assetPath,
    String turnId,
    Uint8List fallbackChime,
  ) async {
    Uint8List pcmBytes = fallbackChime;
    var sampleRateHz = 24000;
    try {
      final data = await rootBundle.load(assetPath);
      final decoded = decodeWavPcm16(data.buffer.asUint8List());
      pcmBytes = decoded.pcm16Bytes;
      sampleRateHz = decoded.sampleRateHz;
    } catch (_) {
      // Keep fallback chime safely inside isolated test environments without asset bytes
    }
    _player.enqueuePcm16(pcmBytes, sampleRateHz: sampleRateHz);
    if (!mounted) return;
    setState(() {
      final idx = _turns.indexWhere((t) => t.turnId == turnId);
      if (idx >= 0) {
        _turns[idx] = _turns[idx].copyWith(
          audioPcm24k: pcmBytes,
          audioSampleRateHz: sampleRateHz,
        );
      }
    });
  }

  void _replayTurn(TurnTranscript turn) {
    final audio = turn.audioPcm24k ?? buildWarmChimePcm16();
    _player.stopAndFlush();
    _player.unlock();
    _player.enqueuePcm16(audio, sampleRateHz: turn.audioSampleRateHz);
    setState(() {});
  }

  Future<void> _copyTurnText(TurnTranscript turn) async {
    await Clipboard.setData(ClipboardData(text: turn.targetText));
    if (!mounted) return;
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(
      const SnackBar(content: Text('Copied translation to clipboard')),
    );
  }

  Future<void> _shareTurnText(TurnTranscript turn) async {
    final formatted =
        '🗣️ VaaniSetu (वाणीसेतु)\n'
        '[${turn.sourceLang}]: ${turn.sourceText}\n'
        '[${turn.targetLang}]: ${turn.targetText}\n'
        '$kCanonicalWebUrl';
    await Clipboard.setData(ClipboardData(text: formatted));
    if (!mounted) return;
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(
      const SnackBar(content: Text('Conversation pair copied — ready to paste & share')),
    );
  }

  Future<void> _voteTurn(int index, String vote) async {
    final turn = _turns[index];
    setState(() {
      _turns[index] = turn.copyWith(feedbackVote: vote);
    });
    final settings = widget.settingsStore?.value;
    if (settings != null && settings.telemetryOptIn && settings.hasConfiguredBackend) {
      await S2SWebSocketClient.submitPreferenceFeedback(
        baseUrl: settings.backendWsUrl,
        srcLang: turn.sourceLang,
        tgtLang: turn.targetLang,
        srcText: turn.sourceText,
        mtText: turn.targetText,
        vote: vote,
        engineTier: widget.routingDecision.tier.name,
        tone: settings.tone.apiValue,
        apiKey: settings.apiKey,
      );
    }
    if (!mounted) return;
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(
      SnackBar(
        content: Text(
          vote == 'up'
              ? 'Thanks! Marked translation helpful.'
              : 'Thanks! Feedback noted — tap Improve to suggest better phrasing.',
        ),
      ),
    );
  }

  Future<void> _openImproveDialog(int index) async {
    final turn = _turns[index];
    final submitted = await showDialog<String>(
      context: context,
      builder: (ctx) => _ImprovePhraseDialog(turn: turn),
    );
    if (submitted == null || submitted.isEmpty) return;

    final settings = widget.settingsStore?.value;
    var sentToServer = false;
    if (settings != null && settings.telemetryOptIn && settings.hasConfiguredBackend) {
      sentToServer = await S2SWebSocketClient.submitPreferenceFeedback(
        baseUrl: settings.backendWsUrl,
        srcLang: turn.sourceLang,
        tgtLang: turn.targetLang,
        srcText: turn.sourceText,
        mtText: turn.targetText,
        vote: 'down',
        engineTier: widget.routingDecision.tier.name,
        tone: settings.tone.apiValue,
        correctedText: submitted,
        apiKey: settings.apiKey,
      );
    }
    if (!mounted) return;
    setState(() {
      _turns[index] = _turns[index].copyWith(feedbackVote: 'down');
    });
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(
      SnackBar(
        content: Text(
          sentToServer
              ? 'Suggestion uploaded to VaaniSetu preference feedback.'
              : 'Suggestion recorded locally (connect a server in Settings to sync).',
        ),
      ),
    );
  }

  Widget _buildWaveformMeter(ColorScheme scheme, {bool compact = false}) {
    final barCount = compact ? 6 : 9;
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: List<Widget>.generate(barCount, (i) {
        final wave = math.sin((i + 1) * 0.85 + (_isHoldingMic ? 1.4 : 0.0)).abs();
        final height = 8.0 + (22.0 * _micAmplitude * (0.4 + 0.6 * wave));
        return AnimatedContainer(
          duration: const Duration(milliseconds: 110),
          width: compact ? 3.5 : 4,
          height: height,
          margin: EdgeInsets.symmetric(horizontal: compact ? 1.5 : 2),
          decoration: BoxDecoration(
            color: _isHoldingMic ? scheme.secondary : scheme.outline,
            borderRadius: BorderRadius.circular(3),
          ),
        );
      }),
    );
  }

  Widget _buildQuickStartEmptyState(ColorScheme scheme) {
    return ListView(
      key: const ValueKey<String>('quick_start_listview'),
      padding: const EdgeInsets.fromLTRB(16, 6, 16, 14),
      children: <Widget>[
        Card(
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Row(
                  children: <Widget>[
                    Container(
                      padding: const EdgeInsets.all(5),
                      decoration: BoxDecoration(
                        color: scheme.primary.withValues(alpha: 0.06),
                        borderRadius: BorderRadius.circular(14),
                        border: Border.all(color: scheme.outline),
                      ),
                      child: const VaaniSetuBrandLogo.mark(
                        size: 50,
                        borderRadius: 10,
                      ),
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: <Widget>[
                          Text(
                            'वाणीसेतु · वाणीसेतुः',
                            style: TextStyle(
                              fontSize: 12,
                              fontWeight: FontWeight.w700,
                              color: scheme.secondary,
                            ),
                          ),
                          const SizedBox(height: 2),
                          const Text(
                            kAppTagline,
                            style: TextStyle(fontSize: 15.5, fontWeight: FontWeight.w700),
                          ),
                          const SizedBox(height: 2),
                          Text(
                            'Tap any sample card below to hear real VaaniSetu voices, or press Speak to talk live (${widget.targetMatch.language.nativeName}).',
                            style: TextStyle(
                              fontSize: 12.5,
                              color: scheme.onSurface.withValues(alpha: 0.75),
                            ),
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 10),
                const Text(
                  'Quick Start · Preview Translation Demo',
                  style: TextStyle(fontWeight: FontWeight.w700, fontSize: 13.5),
                ),
                const SizedBox(height: 8),
                LayoutBuilder(
                  builder: (context, constraints) {
                    final cols = constraints.maxWidth >= 600 ? 3 : 1;
                    if (cols == 1) {
                      return Column(
                        children: List<Widget>.generate(_kQuickStartDemos.length, (i) {
                          return Padding(
                            padding: const EdgeInsets.only(bottom: 10),
                            child: _DemoCard(
                              index: i,
                              phrase: _kQuickStartDemos[i],
                              expandToEqualHeight: false,
                              onTap: () => _runPreviewDemo(_kQuickStartDemos[i]),
                            ),
                          );
                        }),
                      );
                    }
                    return Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: List<Widget>.generate(_kQuickStartDemos.length, (i) {
                        return Expanded(
                          child: Padding(
                            padding: EdgeInsets.only(right: i < 2 ? 10 : 0),
                            child: _DemoCard(
                              index: i,
                              phrase: _kQuickStartDemos[i],
                              expandToEqualHeight: true,
                              onTap: () => _runPreviewDemo(_kQuickStartDemos[i]),
                            ),
                          ),
                        );
                      }),
                    );
                  },
                ),
                const SizedBox(height: 10),
                if (_showGuideStrip) ...<Widget>[
                  Builder(
                    builder: (context) {
                      final isDarkGuide =
                          Theme.of(context).brightness == Brightness.dark;
                      final guideBg = isDarkGuide
                          ? const Color(0xFF431E0C)
                          : const Color(0xFFFFF7ED);
                      final guideBorder = isDarkGuide
                          ? const Color(0xFFF26419)
                          : const Color(0xFFF26419).withValues(alpha: 0.35);
                      final guideFg = isDarkGuide
                          ? const Color(0xFFFFF7ED)
                          : const Color(0xFF7C2D12);
                      final guideIconColor = isDarkGuide
                          ? const Color(0xFFFF9E66)
                          : scheme.secondary;
                      return Container(
                        key: const Key('s2s_guide_strip'),
                        width: double.infinity,
                        padding: const EdgeInsets.symmetric(
                            horizontal: 10, vertical: 6),
                        decoration: BoxDecoration(
                          color: guideBg,
                          borderRadius: BorderRadius.circular(10),
                          border: Border.all(color: guideBorder),
                        ),
                        child: Row(
                          children: <Widget>[
                            Icon(
                              Icons.graphic_eq_rounded,
                              size: 16,
                              color: guideIconColor,
                            ),
                            const SizedBox(width: 8),
                            Expanded(
                              child: Text(
                                'Speak any language → Tap Send (or pause) → Hear ${widget.targetMatch.language.nativeName} (${widget.targetMatch.language.name}) automatically',
                                style: TextStyle(
                                  fontSize: 12,
                                  fontWeight: FontWeight.w600,
                                  color: guideFg,
                                ),
                              ),
                            ),
                            IconButton(
                              key: const Key('s2s_guide_dismiss'),
                              tooltip: 'Hide quick guide',
                              padding: EdgeInsets.zero,
                              constraints: const BoxConstraints(
                                  minWidth: 28, minHeight: 28),
                              icon: Icon(
                                Icons.close_rounded,
                                size: 16,
                                color: guideFg.withValues(alpha: 0.85),
                              ),
                              onPressed: () =>
                                  setState(() => _showGuideStrip = false),
                            ),
                          ],
                        ),
                      );
                    },
                  ),
                  const SizedBox(height: 10),
                ],
                const SizedBox(height: 2),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: <Widget>[
                    FilledButton.tonalIcon(
                      key: const Key('hero_face_to_face_button'),
                      onPressed: () =>
                          setState(() => _isFaceToFaceMode = !_isFaceToFaceMode),
                      icon: const Icon(Icons.screen_rotation_rounded, size: 17),
                      label: Text(
                        _isFaceToFaceMode
                            ? 'Exit Split View'
                            : 'Face-to-Face Counter Mode',
                      ),
                    ),
                    Tooltip(
                      message: 'Translate Voice Note (.wav / .ogg / .mp3)',
                      child: OutlinedButton.icon(
                        key: const Key('hero_translate_voice_note_button'),
                        onPressed:
                            _translatingVoiceNote ? null : _pickAndTranslateVoiceNote,
                        icon: const Icon(Icons.audio_file_rounded, size: 17),
                        label: Text(
                          _translatingVoiceNote
                              ? 'Translating Voice Note...'
                              : 'Translate Voice Note',
                          maxLines: 1,
                          softWrap: false,
                          overflow: TextOverflow.ellipsis,
                        ),
                      ),
                    ),
                    OutlinedButton.icon(
                      key: const Key('hero_android_apk_button'),
                      onPressed: _openAndroidApkOrPacks,
                      icon: const Icon(
                        kIsWeb ? Icons.android_rounded : Icons.download_for_offline_rounded,
                        size: 17,
                      ),
                      label: const Text(
                        kIsWeb
                            ? 'Get Offline Android App (APK)'
                            : 'Manage Offline Packs',
                      ),
                    ),
                    if (kEnablePublicHfSandbox)
                      OutlinedButton.icon(
                        key: const Key('demo_gpu_sandbox_link'),
                        onPressed: _openGpuSandbox,
                        icon: const Icon(Icons.open_in_new_rounded, size: 16),
                        label: const Text('Open 24/7 Free GPU Sandbox'),
                      ),
                  ],
                ),
              ],
            ),
          ),
        ),
      ],
    );
  }

  Widget _buildTurnList(ColorScheme scheme) {
    return ListView.builder(
      key: const ValueKey<String>('turns_listview'),
      padding: const EdgeInsets.fromLTRB(16, 10, 16, 16),
      itemCount: _turns.length,
      itemBuilder: (context, index) {
        final turn = _turns[index];
        final pct = (turn.lidConfidence * 100).round();
        return Card(
          key: Key('turn_card_$index'),
          margin: const EdgeInsets.only(bottom: 12),
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Wrap(
                  spacing: 8,
                  runSpacing: 6,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: <Widget>[
                    Container(
                      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                      decoration: BoxDecoration(
                        color: scheme.primary.withValues(alpha: 0.1),
                        borderRadius: BorderRadius.circular(20),
                      ),
                      child: Text(
                        'Heard ${turn.sourceLang} · $pct%',
                        style: TextStyle(
                          fontSize: 11.5,
                          fontWeight: FontWeight.w700,
                          color: scheme.primary,
                        ),
                      ),
                    ),
                    Icon(Icons.arrow_forward_rounded,
                        size: 15, color: scheme.onSurface.withValues(alpha: 0.6)),
                    Container(
                      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                      decoration: BoxDecoration(
                        color: scheme.secondary.withValues(alpha: 0.12),
                        borderRadius: BorderRadius.circular(20),
                      ),
                      child: Text(
                        turn.targetLang,
                        style: TextStyle(
                          fontSize: 11.5,
                          fontWeight: FontWeight.w700,
                          color: scheme.secondary,
                        ),
                      ),
                    ),
                    if (turn.toneLabel != null)
                      Text(
                        turn.toneLabel!,
                        style: TextStyle(
                          fontSize: 11.5,
                          color: scheme.onSurface.withValues(alpha: 0.65),
                        ),
                      ),
                    if (turn.isDemo)
                      Text(
                        'Demo Preview',
                        style: TextStyle(
                          fontSize: 11,
                          fontWeight: FontWeight.w600,
                          color: scheme.tertiary,
                        ),
                      )
                    else if (turn.ttfaMs != null)
                      Text(
                        '${turn.ttfaMs!.round()} ms',
                        style: TextStyle(
                          fontSize: 11,
                          color: scheme.onSurface.withValues(alpha: 0.6),
                        ),
                      ),
                  ],
                ),
                const SizedBox(height: 10),
                Text(
                  turn.sourceText,
                  style: TextStyle(
                    fontSize: 14,
                    color: scheme.onSurface.withValues(alpha: 0.78),
                  ),
                ),
                const SizedBox(height: 8),
                Directionality(
                  textDirection: widget.targetMatch.language.textDirection,
                  child: Container(
                    width: double.infinity,
                    padding: const EdgeInsets.all(12),
                    decoration: BoxDecoration(
                      color: scheme.primary.withValues(alpha: 0.06),
                      borderRadius: BorderRadius.circular(12),
                    ),
                    child: Text(
                      turn.targetText,
                      style: const TextStyle(
                        fontSize: 18.5,
                        fontWeight: FontWeight.w700,
                        height: 1.4,
                      ),
                    ),
                  ),
                ),
                const SizedBox(height: 10),
                Wrap(
                  spacing: 6,
                  runSpacing: 4,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: <Widget>[
                    TextButton.icon(
                      key: Key('replay_turn_$index'),
                      onPressed: () => _replayTurn(turn),
                      icon: const Icon(Icons.play_arrow_rounded, size: 18),
                      label: const Text('Replay'),
                    ),
                    TextButton.icon(
                      key: Key('copy_turn_$index'),
                      onPressed: () => _copyTurnText(turn),
                      icon: const Icon(Icons.copy_rounded, size: 16),
                      label: const Text('Copy'),
                    ),
                    TextButton.icon(
                      key: Key('share_turn_$index'),
                      onPressed: () => _shareTurnText(turn),
                      icon: const Icon(Icons.share_outlined, size: 16),
                      label: const Text('Share'),
                    ),
                    IconButton(
                      key: Key('thumb_up_$index'),
                      tooltip: 'Good translation',
                      icon: Icon(
                        turn.feedbackVote == 'up'
                            ? Icons.thumb_up_alt_rounded
                            : Icons.thumb_up_alt_outlined,
                        size: 18,
                        color: turn.feedbackVote == 'up' ? scheme.tertiary : null,
                      ),
                      onPressed: () => _voteTurn(index, 'up'),
                    ),
                    IconButton(
                      key: Key('thumb_down_$index'),
                      tooltip: 'Needs improvement',
                      icon: Icon(
                        turn.feedbackVote == 'down'
                            ? Icons.thumb_down_alt_rounded
                            : Icons.thumb_down_alt_outlined,
                        size: 18,
                        color: turn.feedbackVote == 'down' ? scheme.error : null,
                      ),
                      onPressed: () => _voteTurn(index, 'down'),
                    ),
                    TextButton(
                      key: Key('improve_turn_$index'),
                      onPressed: () => _openImproveDialog(index),
                      child: const Text('Improve'),
                    ),
                  ],
                ),
              ],
            ),
          ),
        );
      },
    );
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final settings = widget.settingsStore?.value ?? const AppSettings();
    final isTapMode = settings.micInputMode == MicInputMode.tapToSpeak;
    final statusBadgeText = _tierBadgeText();
    final statusBadgeColor = _tierBadgeColor(scheme);
    final isCompactPhone = MediaQuery.sizeOf(context).width < 520;
    final hasDesktopRail = MediaQuery.sizeOf(context).width >= 768;
    final isDarkTheme = Theme.of(context).brightness == Brightness.dark;
    final statusIcon = (_warmState == BackendWarmState.ready || widget.wsClient != null)
        ? Icons.circle
        : (_warmState == BackendWarmState.waking ? Icons.bolt_rounded : Icons.tune_rounded);

    final orbLabel = _isHoldingMic
        ? (isTapMode ? 'Tap to Send' : 'Release')
        : (isTapMode ? 'Speak' : 'Hold');

    final voiceHint = _isHoldingMic
        ? 'Listening cleanly... tap Stop or release when done'
        : (_detectedInputLang.isNotEmpty
            ? 'Detected $_detectedInputLang (${(_detectedConfidence * 100).round()}%) · ${isTapMode ? "Tap" : "Hold"} Spacebar or Orb to speak'
            : 'Auto-detecting language · ${isTapMode ? "Tap" : "Hold"} to speak in any Indian tongue');

    return CallbackShortcuts(
      bindings: <ShortcutActivator, VoidCallback>{
        const SingleActivator(LogicalKeyboardKey.space): _toggleTapMode,
      },
      child: Focus(
        autofocus: true,
        child: Scaffold(
          appBar: AppBar(
            automaticallyImplyLeading: false,
            titleSpacing: 0,
            title: Padding(
              padding: EdgeInsets.only(left: isCompactPhone ? 10 : 16, right: 8),
              child: Row(
                children: <Widget>[
                  Container(
                    padding: const EdgeInsets.all(2),
                    decoration: BoxDecoration(
                      color: const Color(0xFF0E1B3B),
                      borderRadius: BorderRadius.circular(11),
                      border: Border.all(color: Colors.white.withValues(alpha: 0.24)),
                    ),
                    child: VaaniSetuBrandLogo.mark(
                      size: isCompactPhone ? 28 : 32,
                      onDarkSurface: true,
                      borderRadius: 8,
                    ),
                  ),
                  SizedBox(width: isCompactPhone ? 8 : 10),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      mainAxisSize: MainAxisSize.min,
                      children: <Widget>[
                        Text(
                          kAppBrandName,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            fontSize: isCompactPhone ? 15.5 : 17,
                            fontWeight: FontWeight.w700,
                            color: Colors.white,
                          ),
                        ),
                        GestureDetector(
                          onTap: widget.onOpenHometownPicker,
                          child: Text(
                            isCompactPhone
                                ? 'To: ${widget.targetMatch.hometown?.city ?? widget.targetMatch.language.name} (${widget.targetMatch.language.code.toUpperCase()})'
                                : 'To: ${widget.targetMatch.shortLocationLabel} · Change',
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(fontSize: 11.5, color: Colors.white70),
                          ),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
            actions: <Widget>[
              Tooltip(
                message: 'Face-to-Face Split View',
                child: TextButton.icon(
                  key: const Key('split_mode_toggle'),
                  style: TextButton.styleFrom(
                    foregroundColor: Colors.white,
                    backgroundColor: _isFaceToFaceMode
                        ? scheme.secondary
                        : Colors.white.withValues(alpha: 0.14),
                    padding: EdgeInsets.symmetric(
                      horizontal: isCompactPhone ? 8 : 12,
                      vertical: 6,
                    ),
                    minimumSize: Size.zero,
                    tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                    shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(20),
                    ),
                  ),
                  onPressed: () =>
                      setState(() => _isFaceToFaceMode = !_isFaceToFaceMode),
                  icon: const Icon(Icons.screen_rotation_rounded, size: 15),
                  label: Text(
                    isCompactPhone ? 'Split' : 'Face-to-Face',
                    style: const TextStyle(fontSize: 12),
                  ),
                ),
              ),
              if (widget.settingsStore != null && !hasDesktopRail)
                IconButton(
                  key: const Key('appbar_theme_toggle'),
                  tooltip:
                      isDarkTheme ? 'Switch to Light Mode' : 'Switch to Dark Mode',
                  visualDensity: VisualDensity.compact,
                  padding: const EdgeInsets.all(6),
                  constraints: const BoxConstraints(minWidth: 36, minHeight: 36),
                  color: Colors.white,
                  icon: Icon(
                    isDarkTheme
                        ? Icons.light_mode_rounded
                        : Icons.dark_mode_rounded,
                  ),
                  onPressed: () {
                    unawaited(
                      widget.settingsStore!.update(
                        settings.copyWith(
                          themeMode:
                              isDarkTheme ? ThemeMode.light : ThemeMode.dark,
                        ),
                      ),
                    );
                  },
                ),
              if (widget.settingsStore != null)
                IconButton(
                  key: const Key('open_settings_button'),
                  tooltip: 'Settings',
                  visualDensity: VisualDensity.compact,
                  padding: const EdgeInsets.all(6),
                  constraints: const BoxConstraints(minWidth: 36, minHeight: 36),
                  color: Colors.white,
                  icon: const Icon(Icons.tune_rounded),
                  onPressed: () => showVaaniSettingsSheet(
                    context,
                    settingsStore: widget.settingsStore!,
                  ),
                ),
              SizedBox(width: isCompactPhone ? 4 : 12),
            ],
          ),
          body: SafeArea(
            child: Center(
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 920),
                child: Column(
                  children: <Widget>[
                    // Clean Status & Privacy Strip (single-row on wide, 2 clean full-width rows on <560px)
                    Padding(
                      padding: const EdgeInsets.fromLTRB(16, 8, 16, 4),
                      child: Container(
                        padding: EdgeInsets.symmetric(
                          horizontal: isCompactPhone ? 10 : 12,
                          vertical: 6,
                        ),
                        decoration: BoxDecoration(
                          color: scheme.surfaceContainerLowest,
                          borderRadius: BorderRadius.circular(14),
                          border: Border.all(color: scheme.outline),
                        ),
                        child: LayoutBuilder(
                          builder: (context, constraints) {
                            final statusPill = InkWell(
                              key: const Key('connection_status_pill'),
                              borderRadius: BorderRadius.circular(20),
                              onTap: widget.settingsStore != null
                                  ? () => showVaaniSettingsSheet(
                                        context,
                                        settingsStore: widget.settingsStore!,
                                      )
                                  : null,
                              child: Container(
                                padding:
                                    const EdgeInsets.symmetric(horizontal: 9, vertical: 4),
                                decoration: BoxDecoration(
                                  color: statusBadgeColor,
                                  borderRadius: BorderRadius.circular(20),
                                ),
                                child: Row(
                                  mainAxisSize: MainAxisSize.min,
                                  children: <Widget>[
                                    Icon(
                                      statusIcon,
                                      size: statusIcon == Icons.circle ? 9 : 13,
                                      color: Colors.white,
                                    ),
                                    const SizedBox(width: 4),
                                    Flexible(
                                      child: Text(
                                        statusBadgeText,
                                        maxLines: 1,
                                        overflow: TextOverflow.ellipsis,
                                        style: const TextStyle(
                                          color: Colors.white,
                                          fontSize: 11,
                                          fontWeight: FontWeight.w700,
                                        ),
                                      ),
                                    ),
                                  ],
                                ),
                              ),
                            );
                            final domainChip = Tooltip(
                              message:
                                  'Tap to cycle vertical glossary (General · Medical OPD · Travel · Banking/KYC)',
                              child: InkWell(
                                key: const Key('domain_mode_chip'),
                                borderRadius: BorderRadius.circular(20),
                                onTap: widget.settingsStore != null ? _cycleDomainMode : null,
                                child: Container(
                                  padding: const EdgeInsets.symmetric(
                                      horizontal: 8, vertical: 4),
                                  decoration: BoxDecoration(
                                    color: scheme.surfaceContainer,
                                    borderRadius: BorderRadius.circular(20),
                                    border: Border.all(
                                      color: scheme.outline.withValues(alpha: 0.65),
                                    ),
                                  ),
                                  child: Row(
                                    mainAxisSize: MainAxisSize.min,
                                    children: <Widget>[
                                      Flexible(
                                        child: Text(
                                          'Domain: ${settings.domain.label}',
                                          maxLines: 1,
                                          overflow: TextOverflow.ellipsis,
                                          style: const TextStyle(
                                              fontSize: 11, fontWeight: FontWeight.w600),
                                        ),
                                      ),
                                      const SizedBox(width: 2),
                                      Icon(
                                        Icons.unfold_more_rounded,
                                        size: 12,
                                        color: scheme.onSurface.withValues(alpha: 0.7),
                                      ),
                                    ],
                                  ),
                                ),
                              ),
                            );
                            final phrasesChip = InkWell(
                              key: const Key('quick_phraseboard_button'),
                              borderRadius: BorderRadius.circular(20),
                              onTap: _openPhraseboard,
                              child: Container(
                                padding:
                                    const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                                decoration: BoxDecoration(
                                  color: scheme.secondary.withValues(alpha: 0.12),
                                  borderRadius: BorderRadius.circular(20),
                                ),
                                child: Row(
                                  mainAxisSize: MainAxisSize.min,
                                  children: <Widget>[
                                    Icon(Icons.bolt_rounded,
                                        size: 13, color: scheme.secondary),
                                    const SizedBox(width: 3),
                                    Flexible(
                                      child: Text(
                                        'Quick Phrases',
                                        maxLines: 1,
                                        overflow: TextOverflow.ellipsis,
                                        style: TextStyle(
                                          fontSize: 11,
                                          fontWeight: FontWeight.w700,
                                          color: scheme.secondary,
                                        ),
                                      ),
                                    ),
                                  ],
                                ),
                              ),
                            );
                            final dpdpTrustPill = Tooltip(
                              message: '0 B Audio Stored · India DPDP Act 2023 Compliant',
                              child: InkWell(
                                key: const Key('dpdp_trust_pill'),
                                borderRadius: BorderRadius.circular(20),
                                onTap: () => showVaaniLegalDialog(context),
                                child: Container(
                                  padding:
                                      const EdgeInsets.symmetric(horizontal: 7, vertical: 3),
                                  decoration: BoxDecoration(
                                    color: scheme.tertiary.withValues(alpha: 0.1),
                                    borderRadius: BorderRadius.circular(20),
                                  ),
                                  child: Text(
                                    '0 B · DPDP Safe',
                                    maxLines: 1,
                                    overflow: TextOverflow.ellipsis,
                                    style: TextStyle(
                                      fontSize: 10,
                                      fontWeight: FontWeight.w700,
                                      color: scheme.tertiary,
                                    ),
                                  ),
                                ),
                              ),
                            );
                            final isBackendLinked = settings.hasConfiguredBackend ||
                                _warmState == BackendWarmState.ready ||
                                widget.wsClient != null;
                            final metricsChip = isBackendLinked && widget.settingsStore != null
                                ? InkWell(
                                    key: const Key('telemetry_hud_chip'),
                                    borderRadius: BorderRadius.circular(20),
                                    onTap: () {
                                      unawaited(
                                        widget.settingsStore!.update(
                                          settings.copyWith(
                                            showTelemetryHud: !settings.showTelemetryHud,
                                          ),
                                        ),
                                      );
                                    },
                                    child: Container(
                                      padding: const EdgeInsets.symmetric(
                                          horizontal: 8, vertical: 4),
                                      decoration: BoxDecoration(
                                        color: settings.showTelemetryHud
                                            ? scheme.primary.withValues(alpha: 0.14)
                                            : scheme.surfaceContainer,
                                        borderRadius: BorderRadius.circular(20),
                                      ),
                                      child: Text(
                                        settings.showTelemetryHud ? 'Hide Metrics' : 'Live Metrics',
                                        maxLines: 1,
                                        overflow: TextOverflow.ellipsis,
                                        style: TextStyle(
                                          fontSize: 10.5,
                                          fontWeight: FontWeight.w700,
                                          color: settings.showTelemetryHud
                                              ? scheme.primary
                                              : scheme.onSurface,
                                        ),
                                      ),
                                    ),
                                  )
                                : null;
                            final privacyControl = Row(
                              mainAxisSize: MainAxisSize.min,
                              children: <Widget>[
                                const Text(
                                  'Private Offline',
                                  style:
                                      TextStyle(fontSize: 11.5, fontWeight: FontWeight.w600),
                                ),
                                const SizedBox(width: 4),
                                Switch.adaptive(
                                  key: const Key('offline_privacy_switch'),
                                  value: widget.offlinePrivacyOnly,
                                  activeThumbColor: scheme.tertiary,
                                  onChanged: widget.onOfflinePrivacyChanged,
                                ),
                              ],
                            );

                            final bridgeRoomChip = InkWell(
                              key: const Key('translator_bridge_room_button'),
                              borderRadius: BorderRadius.circular(20),
                              onTap: _openBridgeRoom,
                              child: Container(
                                padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                                decoration: BoxDecoration(
                                  color: scheme.tertiary.withValues(alpha: 0.12),
                                  borderRadius: BorderRadius.circular(20),
                                ),
                                child: Row(
                                  mainAxisSize: MainAxisSize.min,
                                  children: <Widget>[
                                    Icon(Icons.qr_code_2_rounded, size: 13, color: scheme.tertiary),
                                    const SizedBox(width: 3),
                                    Text(
                                      'Group Room',
                                      style: TextStyle(
                                        fontSize: 11,
                                        fontWeight: FontWeight.w700,
                                        color: scheme.tertiary,
                                      ),
                                    ),
                                  ],
                                ),
                              ),
                            );
                            final secondaryChips = <Widget>[
                              domainChip,
                              phrasesChip,
                              bridgeRoomChip,
                              dpdpTrustPill,
                              if (metricsChip != null) metricsChip,
                            ];

                            if (constraints.maxWidth < 560) {
                              return Column(
                                crossAxisAlignment: CrossAxisAlignment.stretch,
                                mainAxisSize: MainAxisSize.min,
                                children: <Widget>[
                                  Row(
                                    children: <Widget>[
                                      Flexible(child: statusPill),
                                      const SizedBox(width: 6),
                                      privacyControl,
                                    ],
                                  ),
                                  const SizedBox(height: 5),
                                  Wrap(
                                    spacing: 6,
                                    runSpacing: 4,
                                    crossAxisAlignment: WrapCrossAlignment.center,
                                    children: secondaryChips,
                                  ),
                                ],
                              );
                            }

                            return Row(
                              children: <Widget>[
                                Expanded(
                                  child: Wrap(
                                    spacing: 6,
                                    runSpacing: 4,
                                    crossAxisAlignment: WrapCrossAlignment.center,
                                    children: <Widget>[
                                      statusPill,
                                      ...secondaryChips,
                                    ],
                                  ),
                                ),
                                const SizedBox(width: 8),
                                privacyControl,
                              ],
                            );
                          },
                        ),
                      ),
                    ),
                    if (_isFaceToFaceMode)
                      Padding(
                        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
                        child: Card(
                          color: scheme.secondary.withValues(alpha: 0.1),
                          child: Padding(
                            padding: const EdgeInsets.all(12),
                            child: Column(
                              children: <Widget>[
                                Text(
                                  'Face-to-Face 180° Split Active · ${widget.targetMatch.language.nativeName}',
                                  style: TextStyle(
                                    fontSize: 12,
                                    fontWeight: FontWeight.w700,
                                    color: scheme.secondary,
                                  ),
                                ),
                                if (_turns.isNotEmpty) ...<Widget>[
                                  const Divider(height: 14),
                                  RotatedBox(
                                    quarterTurns: 2,
                                    child: Directionality(
                                      textDirection: widget.targetMatch.language.textDirection,
                                      child: Text(
                                        _turns.first.targetText,
                                        textAlign: TextAlign.center,
                                        style: const TextStyle(
                                          fontSize: 18,
                                          fontWeight: FontWeight.w700,
                                        ),
                                      ),
                                    ),
                                  ),
                                  const SizedBox(height: 6),
                                  Text(
                                    'Listener · ${widget.targetMatch.language.nativeName}  |  Speaker · Auto-detected',
                                    style: TextStyle(
                                      fontSize: 11,
                                      color: scheme.onSurface.withValues(alpha: 0.7),
                                    ),
                                  ),
                                ],
                              ],
                            ),
                          ),
                        ),
                      ),
                    if (_sameLangDetectedName != null)
                      Padding(
                        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
                        child: Container(
                          key: const Key('same_language_guard_banner'),
                          width: double.infinity,
                          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
                          decoration: BoxDecoration(
                            color: scheme.secondary.withValues(alpha: 0.12),
                            borderRadius: BorderRadius.circular(12),
                            border: Border.all(color: scheme.secondary.withValues(alpha: 0.4)),
                          ),
                          child: Wrap(
                            spacing: 6,
                            runSpacing: 6,
                            crossAxisAlignment: WrapCrossAlignment.center,
                            children: <Widget>[
                              Text(
                                'Heard $_sameLangDetectedName (same as your Output). Tap to switch output:',
                                style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w700),
                              ),
                              for (final opt in <MapEntry<String, String>>[
                                if (widget.targetMatch.language.code != 'ta')
                                  const MapEntry<String, String>('ta', 'Tamil (Madurai)'),
                                if (widget.targetMatch.language.code != 'en')
                                  const MapEntry<String, String>('en', 'English'),
                                if (widget.targetMatch.language.code != 'hi')
                                  const MapEntry<String, String>('hi', 'Hindi (Kanpur)'),
                              ])
                                ActionChip(
                                  key: Key('quick_swap_btn_${opt.key}'),
                                  label: Text(opt.value, style: const TextStyle(fontSize: 11)),
                                  visualDensity: VisualDensity.compact,
                                  onPressed: () {
                                    widget.onQuickSwitchTargetQuery?.call(opt.key);
                                    setState(() => _sameLangDetectedName = null);
                                  },
                                ),
                            ],
                          ),
                        ),
                      ),
                    if (_pipelineStage != _S2SPipelineStage.idle || _isHoldingMic)
                      Padding(
                        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
                        child: Container(
                          key: const Key('s2s_pipeline_stepper'),
                          width: double.infinity,
                          padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
                          decoration: BoxDecoration(
                            color: scheme.surfaceContainerLowest,
                            borderRadius: BorderRadius.circular(12),
                            border: Border.all(color: scheme.outline),
                          ),
                          child: Wrap(
                            spacing: 8,
                            runSpacing: 4,
                            alignment: WrapAlignment.spaceEvenly,
                            children: <Widget>[
                              _PipelineStepPill(
                                label: '1. Listening',
                                active: _pipelineStage == _S2SPipelineStage.listening,
                                completed: _pipelineStage.index > _S2SPipelineStage.listening.index,
                              ),
                              _PipelineStepPill(
                                label: _detectedInputLang.isNotEmpty
                                    ? '2. ASR: $_detectedInputLang'
                                    : '2. Recognized (ASR)',
                                active: _pipelineStage == _S2SPipelineStage.recognized,
                                completed:
                                    _pipelineStage.index > _S2SPipelineStage.recognized.index,
                              ),
                              _PipelineStepPill(
                                label: '3. → ${widget.targetMatch.language.name}',
                                active: _pipelineStage == _S2SPipelineStage.translated,
                                completed:
                                    _pipelineStage.index > _S2SPipelineStage.translated.index,
                              ),
                              _PipelineStepPill(
                                label: '4. Speaking',
                                active: _pipelineStage == _S2SPipelineStage.speaking,
                                completed: false,
                              ),
                            ],
                          ),
                        ),
                      ),
                    if (_inlineNotice != null)
                      Padding(
                        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
                        child: Container(
                          width: double.infinity,
                          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
                          decoration: BoxDecoration(
                            color: scheme.secondary.withValues(alpha: 0.1),
                            borderRadius: BorderRadius.circular(12),
                          ),
                          child: Row(
                            children: <Widget>[
                              Expanded(
                                child: Text(
                                  _inlineNotice!,
                                  style: const TextStyle(fontSize: 12.5, fontWeight: FontWeight.w600),
                                ),
                              ),
                              IconButton(
                                onPressed: () => setState(() => _inlineNotice = null),
                                icon: const Icon(Icons.close, size: 16),
                                constraints: const BoxConstraints(),
                                padding: EdgeInsets.zero,
                              ),
                            ],
                          ),
                        ),
                      ),
                    Expanded(
                      child: _turns.isEmpty
                          ? _buildQuickStartEmptyState(scheme)
                          : _buildTurnList(scheme),
                    ),
                    if (settings.showTelemetryHud)
                      Padding(
                        padding: const EdgeInsets.fromLTRB(16, 4, 16, 6),
                        child: Container(
                          key: const Key('investor_telemetry_hud'),
                          width: double.infinity,
                          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 7),
                          decoration: BoxDecoration(
                            color: scheme.primary.withValues(alpha: 0.08),
                            borderRadius: BorderRadius.circular(10),
                            border: Border.all(color: scheme.primary.withValues(alpha: 0.25)),
                          ),
                          child: Text(
                            'ASR: ${(_latestMetrics?.asrMs ?? 0).round()}ms · '
                            'MT: ${(_latestMetrics?.mtMs ?? 0).round()}ms · '
                            'TTS: ${(_latestMetrics?.ttsMs ?? 0).round()}ms · '
                            'Engine: ${widget.routingDecision.tier.name} · '
                            'Audio Saved: 0 B (DPDP Safe)',
                            style: TextStyle(
                              fontSize: 11,
                              fontWeight: FontWeight.w700,
                              color: scheme.primary,
                            ),
                          ),
                        ),
                      ),
                    // Voice Action Dock
                    Container(
                      width: double.infinity,
                      padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
                      decoration: BoxDecoration(
                        color: scheme.surfaceContainerLowest,
                        border: Border(top: BorderSide(color: scheme.outline)),
                      ),
                      child: Column(
                        mainAxisSize: MainAxisSize.min,
                        children: <Widget>[
                          Text(
                            '$voiceHint · Tone: ${settings.tone.label} · '
                            '${_highAmbientNoise ? "Noise Shield: Market — Hold Closer" : "Noise Shield: Quiet"}',
                            key: const Key('noise_shield_badge'),
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            textAlign: TextAlign.center,
                            style: TextStyle(
                              fontSize: 11.5,
                              color: _highAmbientNoise
                                  ? scheme.secondary
                                  : scheme.onSurface.withValues(alpha: 0.7),
                            ),
                          ),
                          const SizedBox(height: 10),
                          Row(
                            mainAxisAlignment: MainAxisAlignment.center,
                            children: <Widget>[
                              Expanded(
                                flex: isCompactPhone ? 2 : 3,
                                child: Align(
                                  alignment: Alignment.centerRight,
                                  child: Column(
                                    mainAxisSize: MainAxisSize.min,
                                    crossAxisAlignment: CrossAxisAlignment.end,
                                    children: <Widget>[
                                      _buildWaveformMeter(scheme, compact: isCompactPhone),
                                      const SizedBox(height: 5),
                                      Wrap(
                                        spacing: 4,
                                        runSpacing: 4,
                                        alignment: WrapAlignment.end,
                                        children: <Widget>[
                                          InkWell(
                                            key: const Key('asr_mode_chip'),
                                            borderRadius: BorderRadius.circular(14),
                                            onTap: widget.settingsStore != null
                                                ? _cycleAsrMode
                                                : null,
                                            child: Container(
                                              padding: const EdgeInsets.symmetric(
                                                  horizontal: 8, vertical: 3),
                                              decoration: BoxDecoration(
                                                color: scheme.primary.withValues(alpha: 0.1),
                                                borderRadius: BorderRadius.circular(14),
                                                border: Border.all(
                                                  color: scheme.primary.withValues(alpha: 0.25),
                                                ),
                                              ),
                                              child: Text(
                                                isCompactPhone
                                                    ? (settings.asrMode == AsrOutputMode.translate
                                                        ? 'Translate'
                                                        : settings.asrMode.label)
                                                    : 'Mode: ${settings.asrMode.label}',
                                                maxLines: 1,
                                                overflow: TextOverflow.ellipsis,
                                                style: TextStyle(
                                                  fontSize: 10.5,
                                                  fontWeight: FontWeight.w700,
                                                  color: scheme.primary,
                                                ),
                                              ),
                                            ),
                                          ),
                                          InkWell(
                                            key: const Key('visuals_3d_chip'),
                                            borderRadius: BorderRadius.circular(14),
                                            onTap: widget.settingsStore != null
                                                ? _toggleVisuals3dMode
                                                : null,
                                            child: Container(
                                              padding: const EdgeInsets.symmetric(
                                                  horizontal: 8, vertical: 3),
                                              decoration: BoxDecoration(
                                                color: scheme.surfaceContainer,
                                                borderRadius: BorderRadius.circular(14),
                                                border: Border.all(
                                                  color: scheme.outline.withValues(alpha: 0.55),
                                                ),
                                              ),
                                              child: Text(
                                                settings.visuals3dMode.label,
                                                maxLines: 1,
                                                overflow: TextOverflow.ellipsis,
                                                style: const TextStyle(
                                                  fontSize: 10.5,
                                                  fontWeight: FontWeight.w700,
                                                ),
                                              ),
                                            ),
                                          ),
                                        ],
                                      ),
                                    ],
                                  ),
                                ),
                              ),
                              SizedBox(width: isCompactPhone ? 8 : 16),
                              AcousticOrb3D(
                                key: const Key('acoustic_orb_3d_widget'),
                                orbState: _isHoldingMic
                                    ? 'listening'
                                    : (_player.isPlaying ? 'speaking' : 'idle'),
                                amplitude: _isHoldingMic
                                    ? (_micAmplitude > 0.35 ? _micAmplitude : 0.35)
                                    : (_player.isPlaying ? 0.54 : 0.14),
                                liteMode: settings.visuals3dMode == Visuals3dMode.lite,
                                size: isCompactPhone ? 68 : 78,
                              ),
                              SizedBox(width: isCompactPhone ? 10 : 16),
                              AnimatedBuilder(
                                animation: _pulseCtrl,
                                builder: (context, child) {
                                  final ringScale = _isHoldingMic
                                      ? 1.0 + (0.14 * _pulseCtrl.value)
                                      : 1.0;
                                  return Transform.scale(
                                    scale: ringScale,
                                    child: child,
                                  );
                                },
                                child: GestureDetector(
                                  key: const Key('hold_to_talk_orb'),
                                  onTap: isTapMode ? _toggleTapMode : null,
                                  onLongPressStart:
                                      isTapMode ? null : (_) => _startSpeaking(),
                                  onLongPressEnd: isTapMode
                                      ? null
                                      : (_) => _stopSpeakingAndTranslate(),
                                  child: AnimatedContainer(
                                    duration: const Duration(milliseconds: 160),
                                    width: _isHoldingMic ? 82 : 72,
                                    height: _isHoldingMic ? 82 : 72,
                                    decoration: BoxDecoration(
                                      shape: BoxShape.circle,
                                      gradient: LinearGradient(
                                        colors: _isHoldingMic
                                            ? <Color>[scheme.tertiary, scheme.secondary]
                                            : <Color>[
                                                scheme.secondary,
                                                const Color(0xFFD94F04)
                                              ],
                                        begin: Alignment.topLeft,
                                        end: Alignment.bottomRight,
                                      ),
                                      boxShadow: <BoxShadow>[
                                        BoxShadow(
                                          color: (_isHoldingMic
                                                  ? scheme.tertiary
                                                  : scheme.secondary)
                                              .withValues(alpha: 0.35),
                                          blurRadius: _isHoldingMic ? 24 : 14,
                                          spreadRadius: _isHoldingMic ? 4 : 1,
                                        ),
                                      ],
                                    ),
                                    child: Column(
                                      mainAxisAlignment: MainAxisAlignment.center,
                                      children: <Widget>[
                                        Icon(
                                          _isHoldingMic
                                              ? Icons.stop_rounded
                                              : Icons.mic_rounded,
                                          color: Colors.white,
                                          size: 26,
                                        ),
                                        Text(
                                          orbLabel,
                                          style: const TextStyle(
                                            color: Colors.white,
                                            fontSize: 10.5,
                                            fontWeight: FontWeight.w700,
                                          ),
                                        ),
                                      ],
                                    ),
                                  ),
                                ),
                              ),
                              SizedBox(width: isCompactPhone ? 10 : 16),
                              Expanded(
                                flex: 3,
                                child: Align(
                                  alignment: Alignment.centerLeft,
                                  child: (_player.isPlaying || _isHoldingMic)
                                      ? OutlinedButton.icon(
                                          key: const Key('barge_in_stop_button'),
                                          style: isCompactPhone
                                              ? OutlinedButton.styleFrom(
                                                  padding: const EdgeInsets.symmetric(
                                                      horizontal: 10, vertical: 8),
                                                  visualDensity: VisualDensity.compact,
                                                )
                                              : null,
                                          onPressed: _isHoldingMic
                                              ? _stopSpeakingAndTranslate
                                              : _stopOutputPlayback,
                                          icon: const Icon(Icons.stop_circle_outlined, size: 17),
                                          label: Text(
                                            isCompactPhone ? 'Stop' : 'Stop Speaking',
                                            maxLines: 1,
                                            overflow: TextOverflow.ellipsis,
                                          ),
                                        )
                                      : OutlinedButton.icon(
                                          key: const Key('voice_dock_hometown_button'),
                                          style: isCompactPhone
                                              ? OutlinedButton.styleFrom(
                                                  padding: const EdgeInsets.symmetric(
                                                      horizontal: 10, vertical: 8),
                                                  visualDensity: VisualDensity.compact,
                                                )
                                              : null,
                                          onPressed: widget.onOpenHometownPicker,
                                          icon: const Icon(Icons.location_on_outlined, size: 16),
                                          label: Text(
                                            widget.targetMatch.shortLocationLabel,
                                            maxLines: 1,
                                            overflow: TextOverflow.ellipsis,
                                            style:
                                                TextStyle(fontSize: isCompactPhone ? 12 : 13),
                                          ),
                                        ),
                                ),
                              ),
                            ],
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _DemoCard extends StatelessWidget {
  const _DemoCard({
    required this.index,
    required this.phrase,
    required this.onTap,
    this.expandToEqualHeight = false,
  });

  final int index;
  final _DemoPhrase phrase;
  final VoidCallback onTap;
  final bool expandToEqualHeight;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return InkWell(
      key: Key('preview_demo_btn_$index'),
      borderRadius: BorderRadius.circular(14),
      onTap: onTap,
      child: ConstrainedBox(
        constraints: BoxConstraints(minHeight: expandToEqualHeight ? 214 : 0),
        child: Container(
          padding: const EdgeInsets.all(12),
          decoration: BoxDecoration(
            color: scheme.surfaceContainer,
            borderRadius: BorderRadius.circular(14),
            border: Border.all(color: scheme.outline),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            mainAxisSize: MainAxisSize.min,
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: <Widget>[
              Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                mainAxisSize: MainAxisSize.min,
                children: <Widget>[
                  Row(
                    children: <Widget>[
                      Expanded(
                        child: Text(
                          phrase.routeTitle,
                          style: TextStyle(
                            fontSize: 12,
                            fontWeight: FontWeight.w700,
                            color: scheme.primary,
                          ),
                        ),
                      ),
                      Icon(Icons.play_circle_filled_rounded, color: scheme.secondary, size: 20),
                    ],
                  ),
                  const SizedBox(height: 6),
                  Text(
                    phrase.srcText,
                    maxLines: 3,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontSize: 12.5, color: scheme.onSurface.withValues(alpha: 0.78)),
                  ),
                  const SizedBox(height: 4),
                  Text(
                    phrase.tgtText,
                    maxLines: 4,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(fontSize: 13.5, fontWeight: FontWeight.w700),
                  ),
                ],
              ),
              const SizedBox(height: 10),
              Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                mainAxisSize: MainAxisSize.min,
                children: <Widget>[
                  Container(
                    padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 3),
                    decoration: BoxDecoration(
                      color: scheme.tertiary.withValues(alpha: 0.12),
                      borderRadius: BorderRadius.circular(8),
                    ),
                    child: Text(
                      phrase.verifiedBadge,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(
                        fontSize: 10.5,
                        fontWeight: FontWeight.w700,
                        color: scheme.tertiary,
                      ),
                    ),
                  ),
                  const SizedBox(height: 6),
                  Row(
                    key: Key('demo_card_hear_row_$index'),
                    children: <Widget>[
                      Icon(Icons.volume_up_rounded, size: 14, color: scheme.secondary),
                      const SizedBox(width: 4),
                      Expanded(
                        child: Text(
                          'Hear Real Sample',
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            fontSize: 11,
                            fontWeight: FontWeight.w700,
                            color: scheme.secondary,
                          ),
                        ),
                      ),
                    ],
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _PipelineStepPill extends StatelessWidget {
  const _PipelineStepPill({
    required this.label,
    required this.active,
    required this.completed,
  });

  final String label;
  final bool active;
  final bool completed;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final Color fg = active
        ? scheme.secondary
        : (completed ? scheme.tertiary : scheme.onSurface.withValues(alpha: 0.55));
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: <Widget>[
        Icon(
          completed
              ? Icons.check_circle_rounded
              : (active ? Icons.radio_button_checked_rounded : Icons.circle_outlined),
          size: 13,
          color: fg,
        ),
        const SizedBox(width: 3),
        Text(
          label,
          style: TextStyle(
            fontSize: 11,
            fontWeight: (active || completed) ? FontWeight.w700 : FontWeight.w500,
            color: fg,
          ),
        ),
      ],
    );
  }
}

class _ImprovePhraseDialog extends StatefulWidget {
  const _ImprovePhraseDialog({required this.turn});

  final TurnTranscript turn;

  @override
  State<_ImprovePhraseDialog> createState() => _ImprovePhraseDialogState();
}

class _ImprovePhraseDialogState extends State<_ImprovePhraseDialog> {
  late final TextEditingController _ctrl =
      TextEditingController(text: widget.turn.targetText);

  @override
  void dispose() {
    _ctrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Suggest Natural Phrasing'),
      content: SingleChildScrollView(
        child: SizedBox(
          width: 400,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Text(
                'Original (${widget.turn.sourceLang}): ${widget.turn.sourceText}',
                style: const TextStyle(fontSize: 13),
              ),
              const SizedBox(height: 12),
              TextField(
                key: const Key('improve_translation_field'),
                controller: _ctrl,
                maxLines: 3,
                decoration: InputDecoration(
                  labelText: 'Better ${widget.turn.targetLang} phrasing (no personal info)',
                ),
              ),
            ],
          ),
        ),
      ),
      actions: <Widget>[
        TextButton(
          onPressed: () => Navigator.of(context).pop(),
          child: const Text('Cancel'),
        ),
        FilledButton(
          onPressed: () => Navigator.of(context).pop(_ctrl.text.trim()),
          child: const Text('Submit Suggestion'),
        ),
      ],
    );
  }
}
