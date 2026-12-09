import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';

import '../audio/audio_pipeline.dart';
import '../audio/web_audio_bridge.dart';
import '../models/s2s_models.dart';
import '../models/smart_frame_models.dart';
import '../network/doc_file_bridge.dart';
import '../network/platform_studio_client.dart';
import '../storage/app_settings.dart';
import 'widgets/vaanisetu_brand_logo.dart';

/// Native 3-Pillar Smart AI Frame™ screen (`Q-Translate AI™`, `Q-Vision AI™`, `Q-AR Nexus™`).
class SmartFrameScreen extends StatefulWidget {
  const SmartFrameScreen({
    super.key,
    required this.targetMatch,
    required this.settingsStore,
    required this.onOpenHometownPicker,
    this.initialPillar = 0,
    this.httpClient,
    this.audioBridge,
    this.docFileBridge,
  });

  final HometownMatch targetMatch;
  final AppSettingsStore settingsStore;
  final VoidCallback onOpenHometownPicker;
  final int initialPillar;
  final http.Client? httpClient;
  final WebAudioBridge? audioBridge;
  final DocFileBridge? docFileBridge;

  @override
  State<SmartFrameScreen> createState() => _SmartFrameScreenState();
}

class _SmartFrameScreenState extends State<SmartFrameScreen> {
  late final WebAudioBridge _audioBridge = widget.audioBridge ?? createWebAudioBridge();
  late final ProgressiveAudioPlayer _player = ProgressiveAudioPlayer(bridge: _audioBridge);
  late final DocFileBridge _fileBridge = widget.docFileBridge ?? createDocFileBridge();
  final TextEditingController _meshInputCtrl = TextEditingController();

  late int _pillarIndex;
  int _scenarioIndex = 0;
  bool _showDevControls = false;
  bool _noiseShield = true;
  bool _redactPii = false;
  bool _visionTranslate = true;
  bool _speakMeshAnswer = true;
  bool _busyTranslate = false;
  bool _busyVision = false;
  bool _busyMesh = false;
  Timer? _visionProgressTimer;
  int _visionProgressPct = 0;
  String _visionProgressStage = '';
  Uint8List? _visionCroppedBytes;
  String _visionViewMode = 'text';
  String _visionCleanPlainText = '';
  Map<String, dynamic> _visionExtractedData = const <String, dynamic>{};
  List<String> _visionMissingFields = const <String>[];
  List<Map<String, dynamic>> _visionMissingDetails = const <Map<String, dynamic>>[];
  String? _visionContextualGrounding;

  String? _txSrcTag;
  String? _txSrcText;
  String? _txOutText;
  String? _meshAnswerBadge;
  String? _meshAnswerText;
  List<String> _liveAnchors = const <String>[];
  String _visionNotice = '';
  final List<String> _syncLogs = <String>[
    '[Speech Engine] Vaani-Pulse™ + Vaani-Voice™ HD 24 kHz ready.',
    '[Q-Vision AI] Vaani-Verify™ + Vaani-Vision™ Pro edge detector ready (0 AGPL).',
    '[Q-AR Nexus] Spatial anchor tracker initialized · 0 B persisted.',
  ];

  @override
  void initState() {
    super.initState();
    _pillarIndex = widget.initialPillar.clamp(0, 2);
    _meshInputCtrl.text = _activeScenario.quickChips.first.question;
  }

  @override
  void dispose() {
    _visionProgressTimer?.cancel();
    _meshInputCtrl.dispose();
    if (widget.audioBridge == null) {
      unawaited(_audioBridge.dispose());
    }
    super.dispose();
  }

  SmartFrameScenarioSpec get _activeScenario =>
      kSmartFrameScenarios[_scenarioIndex.clamp(0, kSmartFrameScenarios.length - 1)];

  String get _targetLang => widget.targetMatch.language.code;
  String get _langDisplay =>
      cleanLanguageDisplayName(widget.targetMatch.language.nativeName, widget.targetMatch.language.name);

  void _logSync(String tag, String msg) {
    setState(() {
      _syncLogs.insert(0, '[$tag] $msg');
      if (_syncLogs.length > 12) {
        _syncLogs.removeLast();
      }
    });
  }

  void _selectScenario(int index) {
    setState(() {
      _scenarioIndex = index.clamp(0, kSmartFrameScenarios.length - 1);
      _liveAnchors = const <String>[];
      _visionNotice = '';
      _meshAnswerBadge = null;
      _meshAnswerText = null;
      _meshInputCtrl.text = _activeScenario.quickChips.first.question;
    });
  }

  Future<void> _playVoiceText(String textToSpeak) async {
    _player.stopAndFlush();
    _player.unlock();
    final settings = widget.settingsStore.value;
    if (settings.hasConfiguredBackend && !settings.offlinePrivacyOnly) {
      try {
        final wavBytes = await PlatformStudioClient.previewTtsAudio(
          settings.backendWsUrl,
          text: textToSpeak,
          targetLang: _targetLang,
          voicePersona: settings.voicePersona,
          pace: 1.0,
          pitch: 0.0,
          apiKey: settings.apiKey,
          client: widget.httpClient,
        );
        if (wavBytes.isNotEmpty) {
          _player.enqueueWav(wavBytes);
          return;
        }
      } catch (_) {
        // Fall through cleanly to crisp chime verification cue when offline.
      }
    }
    _player.enqueuePcm16(buildWarmChimePcm16(), sampleRateHz: 24000);
    if (mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Voice cue ($_langDisplay): $textToSpeak')),
      );
    }
  }

  Future<void> _runTranslateTurn({
    required String srcText,
    required String srcLang,
    required String srcTag,
    required String previewFallback,
  }) async {
    setState(() => _busyTranslate = true);
    final settings = widget.settingsStore.value;
    var output = previewFallback;
    if (settings.hasConfiguredBackend && !settings.offlinePrivacyOnly) {
      try {
        final res = await PlatformStudioClient.translateOrTranslitText(
          settings.backendWsUrl,
          text: srcText,
          srcLang: srcLang,
          targetLang: _targetLang,
          apiKey: settings.apiKey,
          client: widget.httpClient,
        );
        final remoteOut = (res['output_text'] ?? '').toString().trim();
        if (remoteOut.isNotEmpty) output = remoteOut;
      } catch (_) {
        // Offline preview translation preserved.
      }
    }
    if (!mounted) return;
    setState(() {
      _txSrcTag = srcTag;
      _txSrcText = srcText;
      _txOutText = output;
      _busyTranslate = false;
    });
    _logSync('Q-Translate AI', 'Translated turn -> $_langDisplay');
    await _playVoiceText(output);
  }

  Future<void> _scanVisionScene({bool fromCamera = false, bool pickFile = false}) async {
    _visionProgressTimer?.cancel();
    setState(() {
      _busyVision = true;
      _visionProgressPct = 18;
      _visionProgressStage = 'Auto-Crop & DPI Enhance';
    });
    _visionProgressTimer = Timer.periodic(const Duration(milliseconds: 500), (timer) {
      if (!mounted || !_busyVision) {
        timer.cancel();
        return;
      }
      setState(() {
        _visionProgressPct = _visionProgressPct < 88 ? _visionProgressPct + 22 : 90;
        _visionProgressStage =
            _visionProgressPct >= 75 ? 'Vaani-Vision™ Pro Consensus' : 'GPU OCR & Anchors';
      });
    });
    final sc = _activeScenario;
    Uint8List imageBytes = Uint8List.fromList(utf8.encode('vaanisetu_hud_preview_${sc.id}'));
    var filename = '${sc.id}.jpg';

    if (fromCamera || pickFile) {
      try {
        final picked = await _fileBridge.pickFile(captureCamera: fromCamera);
        if (picked == null) {
          _visionProgressTimer?.cancel();
          if (mounted) setState(() => _busyVision = false);
          return;
        }
        imageBytes = picked.bytes;
        filename = picked.filename;
      } catch (err) {
        _visionProgressTimer?.cancel();
        if (mounted) {
          setState(() {
            _busyVision = false;
            _visionNotice = err.toString();
          });
        }
        return;
      }
    }

    final settings = widget.settingsStore.value;
    if (settings.hasConfiguredBackend && !settings.offlinePrivacyOnly) {
      try {
        final res = await PlatformStudioClient.analyzeSmartFrame(
          settings.backendWsUrl,
          imageBytes: imageBytes,
          filename: filename,
          targetLang: _targetLang,
          hometown: widget.targetMatch.hometown?.city ?? '',
          scenario: sc.id,
          redactPii: _redactPii,
          translateEnabled: _visionTranslate,
          forceAutoCrop: true,
          speakCue: false,
          apiKey: settings.apiKey,
          client: widget.httpClient,
        );
        _visionProgressTimer?.cancel();
        final rawAnchors = (res['ocr_anchors'] as List<dynamic>?) ?? const <dynamic>[];
        final parsed = rawAnchors
            .whereType<Map<dynamic, dynamic>>()
            .map((a) {
              if (!_visionTranslate) {
                return (a['source_text'] ?? a['translated_text'] ?? '').toString();
              }
              return (a['translated_text'] ?? a['source_text'] ?? '').toString();
            })
            .where((t) => t.isNotEmpty)
            .toList(growable: false);
        final rawCrop = (res['cropped_preview_b64'] as String?) ?? '';
        Uint8List? decodedCrop;
        if (rawCrop.trim().isNotEmpty) {
          final comma = rawCrop.indexOf(',');
          final payload =
              (rawCrop.startsWith('data:') && comma != -1) ? rawCrop.substring(comma + 1) : rawCrop;
          try {
            decodedCrop = base64Decode(payload.trim());
          } catch (_) {
            decodedCrop = null;
          }
        }
        final extData = (res['extracted_data'] as Map<String, dynamic>?) ?? const <String, dynamic>{};
        final missFields = ((res['missing_fields'] as List<dynamic>?) ?? const <dynamic>[])
            .map((e) => e.toString())
            .where((s) => s.isNotEmpty)
            .toList(growable: false);
        final missDetails = ((res['missing_details'] as List<dynamic>?) ?? const <dynamic>[])
            .whereType<Map<String, dynamic>>()
            .toList(growable: false);
        final cleanTextRaw = (res['clean_plain_text'] as String?) ??
            extData.entries.map((e) => '${e.key}: ${e.value}').join('\n');
        final cleanText = cleanTextRaw
            .replaceAll(RegExp(r'^\s*(?:#{1,6}\s*|[-*•]+\s+)', multiLine: true), '')
            .replaceAll(RegExp(r'^\s*[-*_]{3,}\s*$', multiLine: true), '')
            .replaceAll(RegExp(r'__|[*`~#]+'), '')
            .trim();
        final ctxGrounding = (res['contextual_grounding'] as String?)?.trim() ??
            (res['translated_summary'] as String?)?.trim() ??
            (res['scene_summary'] as String?)?.trim();
        if (mounted) {
          setState(() {
            _liveAnchors = parsed;
            _visionCroppedBytes = decodedCrop;
            _visionExtractedData = extData;
            _visionCleanPlainText = cleanText;
            _visionMissingFields = missFields;
            _visionMissingDetails = missDetails;
            if (ctxGrounding != null && ctxGrounding.isNotEmpty) {
              _visionContextualGrounding = ctxGrounding;
            }
            _visionProgressPct = 100;
            _visionProgressStage = 'Complete';
            _visionNotice = 'Live AI scan complete · 0 B stored on disk';
            _busyVision = false;
          });
          _logSync('Q-Vision AI', 'Vaani-Vision™ locked ${parsed.length} signage anchors');
        }
        return;
      } catch (_) {
        _visionProgressTimer?.cancel();
        // Fall through smoothly to grounded preview anchors.
      }
    }

    _visionProgressTimer?.cancel();
    if (!mounted) return;
    setState(() {
      _liveAnchors = sc.anchors
          .map((a) => _visionTranslate ? a.resolveTarget(_targetLang, _langDisplay) : a.sourceText)
          .toList(growable: false);
      _visionProgressPct = 100;
      _visionProgressStage = 'Complete';
      _visionNotice = 'Grounded preview locked ${sc.anchors.length} anchors · 0 B disk';
      _busyVision = false;
    });
    _logSync('Q-Vision AI', 'POV preview locked ${sc.shortLabel} (${sc.anchors.length} anchors)');
  }

  Future<void> _askMesh([String? overrideQuestion]) async {
    final q = (overrideQuestion ?? _meshInputCtrl.text).trim();
    if (q.isEmpty) return;
    if (overrideQuestion != null) {
      _meshInputCtrl.text = overrideQuestion;
    }
    setState(() => _busyMesh = true);
    final sc = _activeScenario;
    final settings = widget.settingsStore.value;
    if (settings.hasConfiguredBackend && !settings.offlinePrivacyOnly) {
      try {
        final res = await PlatformStudioClient.askSmartFrameMesh(
          settings.backendWsUrl,
          question: q,
          targetLang: _targetLang,
          hometown: widget.targetMatch.hometown?.city ?? '',
          scenario: sc.id,
          sceneSummary: sc.contextualInsight,
          detectedTexts: sc.anchors.map((a) => a.sourceText).toList(growable: false),
          objects: <String>[sc.detectedObjectLabel],
          speakAnswer: _speakMeshAnswer,
          apiKey: settings.apiKey,
          client: widget.httpClient,
        );
        if (mounted) {
          final ans = (res['answer'] ?? sc.contextualInsight).toString();
          setState(() {
            _meshAnswerBadge = (res['action_badge'] ?? 'GROUNDED').toString();
            _meshAnswerText = ans;
            _busyMesh = false;
          });
          _logSync('Q-AR Nexus', 'Mesh answered (${res['processing_ms'] ?? 0} ms)');
          final wavB64 = (res['audio_wav_b64'] ?? '').toString();
          if (_speakMeshAnswer && wavB64.isNotEmpty) {
            _player.stopAndFlush();
            _player.unlock();
            _player.enqueueWav(base64Decode(wavB64));
          }
        }
        return;
      } catch (_) {
        // Fall through cleanly to scenario-grounded reply.
      }
    }

    final chipMatch = sc.quickChips.where((c) => c.question.toLowerCase() == q.toLowerCase());
    final reply = chipMatch.isNotEmpty ? chipMatch.first.previewReply : sc.contextualInsight;
    if (!mounted) return;
    setState(() {
      _meshAnswerBadge = 'GROUNDED';
      _meshAnswerText = reply;
      _busyMesh = false;
    });
    _logSync('Q-AR Nexus', 'Wearable Mesh preview answered for ${sc.shortLabel}');
    if (_speakMeshAnswer) {
      await _playVoiceText(reply);
    }
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final sc = _activeScenario;
    final subtitlePair = sc.resolveSubtitlePair(_targetLang, _langDisplay);
    final seededInsight = sc.contextualInsight;
    final activeBadge = _meshAnswerBadge ?? 'GROUNDED';
    final activeAnswer = _meshAnswerText ?? seededInsight;
    final isEn = _targetLang.toLowerCase() == 'en';
    final isNarrow = MediaQuery.sizeOf(context).width < 420;
    final hometownCity = widget.targetMatch.hometown?.city ?? '';
    final locationHint = hometownCity.isNotEmpty ? '$_langDisplay · $hometownCity' : _langDisplay;

    return Scaffold(
      appBar: AppBar(
        automaticallyImplyLeading: false,
        titleSpacing: isNarrow ? 10 : 16,
        title: Row(
          children: <Widget>[
            const VaaniSetuBrandLogo.mark(size: 24, onDarkSurface: true, borderRadius: 6),
            const SizedBox(width: 8),
            Expanded(
              child: Text(
                isNarrow ? 'Smart AI Frame™' : 'Smart AI Frame™ (AR)',
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(
                  fontSize: isNarrow ? 14.5 : 16,
                  fontWeight: FontWeight.w700,
                  color: Colors.white,
                ),
              ),
            ),
          ],
        ),
        actions: <Widget>[
          TextButton.icon(
            key: const Key('smart_frame_dev_toggle'),
            style: TextButton.styleFrom(
              padding: EdgeInsets.symmetric(horizontal: isNarrow ? 6 : 10),
              minimumSize: Size.zero,
              tapTargetSize: MaterialTapTargetSize.shrinkWrap,
            ),
            onPressed: () => setState(() => _showDevControls = !_showDevControls),
            icon: Icon(
              _showDevControls ? Icons.visibility_off_outlined : Icons.tune_rounded,
              size: 16,
              color: Colors.white,
            ),
            label: Text(
              _showDevControls ? 'Hide Pro' : (isNarrow ? 'Pro' : 'Pro Telemetry'),
              style: const TextStyle(color: Colors.white, fontSize: 12),
            ),
          ),
          const SizedBox(width: 6),
        ],
      ),
      body: SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(14),
          child: Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 960),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: <Widget>[
                  // Step 1: Clean Target Language Bar (zero nested parens)
                  Card(
                    child: Padding(
                      padding: const EdgeInsets.all(14),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: <Widget>[
                          SizedBox(
                            width: double.infinity,
                            child: Wrap(
                              spacing: 8,
                              runSpacing: 6,
                              crossAxisAlignment: WrapCrossAlignment.center,
                              alignment: WrapAlignment.spaceBetween,
                              children: <Widget>[
                                Row(
                                  mainAxisSize: MainAxisSize.min,
                                  children: <Widget>[
                                    Icon(Icons.location_on_rounded, size: 18, color: scheme.secondary),
                                    const SizedBox(width: 6),
                                    Flexible(
                                      child: Text(
                                        'Step 1 · Output: $_langDisplay',
                                        style: const TextStyle(fontSize: 14, fontWeight: FontWeight.w700),
                                      ),
                                    ),
                                  ],
                                ),
                                OutlinedButton(
                                  key: const Key('sf_change_hometown_btn'),
                                  onPressed: widget.onOpenHometownPicker,
                                  child: const Text('Change City / PIN'),
                                ),
                              ],
                            ),
                          ),
                          const SizedBox(height: 4),
                          Text(
                            'Picking a hometown or PIN updates output language automatically · $locationHint.',
                            style: Theme.of(context).textTheme.bodySmall,
                          ),
                        ],
                      ),
                    ),
                  ),
                  const SizedBox(height: 12),

                  // 3 Interactive Pillar Tabs
                  Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    children: <Widget>[
                      _PillarChip(
                        key: const Key('sf_pillar_q_translate'),
                        selected: _pillarIndex == 0,
                        icon: Icons.record_voice_over_rounded,
                        label: 'Q-Translate AI™',
                        onTap: () => setState(() => _pillarIndex = 0),
                      ),
                      _PillarChip(
                        key: const Key('sf_pillar_q_vision'),
                        selected: _pillarIndex == 1,
                        icon: Icons.document_scanner_rounded,
                        label: 'Q-Vision AI™',
                        onTap: () => setState(() => _pillarIndex = 1),
                      ),
                      _PillarChip(
                        key: const Key('sf_pillar_q_ar_nexus'),
                        selected: _pillarIndex == 2,
                        icon: Icons.view_in_ar_rounded,
                        label: 'Q-AR Nexus™',
                        onTap: () => setState(() => _pillarIndex = 2),
                      ),
                    ],
                  ),
                  const SizedBox(height: 12),

                  if (_pillarIndex == 0) _buildQTranslateCard(context, scheme),
                  if (_pillarIndex == 1) _buildQVisionCard(context, scheme, sc, isEn),
                  if (_pillarIndex == 2)
                    _buildQArNexusCard(
                      context,
                      scheme,
                      sc,
                      subtitlePair,
                      activeBadge,
                      activeAnswer,
                    ),

                  if (_showDevControls) ...<Widget>[
                    const SizedBox(height: 12),
                    Card(
                      key: const Key('sf_sync_log_card'),
                      child: Padding(
                        padding: const EdgeInsets.all(14),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: <Widget>[
                            Text(
                              'AR_COG_SYNC_LOG · 0 AGPL · 0 B Disk',
                              style: TextStyle(
                                fontSize: 12,
                                fontWeight: FontWeight.w800,
                                color: scheme.primary,
                              ),
                            ),
                            const SizedBox(height: 8),
                            for (final log in _syncLogs)
                              Padding(
                                padding: const EdgeInsets.only(bottom: 4),
                                child: Text(log, style: const TextStyle(fontSize: 11.5)),
                              ),
                          ],
                        ),
                      ),
                    ),
                  ],
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  Widget _buildQTranslateCard(BuildContext context, ColorScheme scheme) {
    final isEn = _targetLang.toLowerCase() == 'en';
    final sc = _activeScenario;
    final pair = sc.resolveSubtitlePair(_targetLang, _langDisplay);
    final displaySrcTag = _txSrcTag ?? pair.sourceLabel;
    final displaySrc = _txSrcText ?? pair.sourceText;
    final displayOut = _txOutText ?? pair.translatedText;

    return Card(
      key: const Key('sf_panel_q_translate'),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: <Widget>[
            Wrap(
              spacing: 8,
              runSpacing: 6,
              crossAxisAlignment: WrapCrossAlignment.center,
              alignment: WrapAlignment.spaceBetween,
              children: <Widget>[
                const Text(
                  'Q-Translate AI™ — Live Hands-Free Speech',
                  style: TextStyle(fontSize: 16, fontWeight: FontWeight.w800),
                ),
                FilterChip(
                  label: Text('Noise Shield: ${_noiseShield ? 'ON' : 'OFF'}'),
                  selected: _noiseShield,
                  onSelected: (v) => setState(() => _noiseShield = v),
                ),
              ],
            ),
            const SizedBox(height: 8),
            FilledButton.icon(
              key: const Key('sf_qtranslate_speak_btn'),
              style: FilledButton.styleFrom(backgroundColor: scheme.secondary),
              onPressed: _busyTranslate
                  ? null
                  : () => unawaited(
                        _runTranslateTurn(
                          srcText: pair.sourceText,
                          srcLang: isEn ? 'hi' : 'en',
                          srcTag: pair.sourceLabel,
                          previewFallback: pair.translatedText,
                        ),
                      ),
              icon: const Icon(Icons.mic_rounded),
              label: Text('Start Speaking → $_langDisplay'),
            ),
            const SizedBox(height: 10),
            Wrap(
              spacing: 8,
              runSpacing: 6,
              children: kSmartFrameScenarios.take(3).map((item) {
                final sample = item.resolveSubtitlePair(_targetLang, _langDisplay);
                return ActionChip(
                  avatar: const Icon(Icons.bolt_rounded, size: 15),
                  label: Text(item.shortLabel),
                  onPressed: () => unawaited(
                    _runTranslateTurn(
                      srcText: sample.sourceText,
                      srcLang: isEn ? 'hi' : 'en',
                      srcTag: sample.sourceLabel,
                      previewFallback: sample.translatedText,
                    ),
                  ),
                );
              }).toList(growable: false),
            ),
            const SizedBox(height: 12),
            Container(
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: scheme.surfaceContainerLow,
                borderRadius: BorderRadius.circular(12),
                border: Border.all(color: scheme.outline.withValues(alpha: 0.45)),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(
                    'Step 3A · Heard · $displaySrcTag',
                    style: TextStyle(fontSize: 11, fontWeight: FontWeight.w700, color: scheme.outline),
                  ),
                  const SizedBox(height: 4),
                  Text(displaySrc, style: const TextStyle(fontSize: 13.5, fontWeight: FontWeight.w600)),
                ],
              ),
            ),
            const SizedBox(height: 10),
            Container(
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: scheme.secondary.withValues(alpha: 0.08),
                borderRadius: BorderRadius.circular(12),
                border: Border.all(color: scheme.secondary),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  SizedBox(
                    width: double.infinity,
                    child: Wrap(
                      spacing: 8,
                      runSpacing: 6,
                      crossAxisAlignment: WrapCrossAlignment.center,
                      alignment: WrapAlignment.spaceBetween,
                      children: <Widget>[
                        Text(
                          'Step 3B · Live Translated Output · $_langDisplay',
                          style: TextStyle(
                            fontSize: 11,
                            fontWeight: FontWeight.w800,
                            color: scheme.tertiary,
                          ),
                        ),
                        FilledButton.tonalIcon(
                          key: const Key('sf_qtranslate_play_voice'),
                          onPressed: () => unawaited(_playVoiceText(displayOut)),
                          icon: const Icon(Icons.volume_up_rounded, size: 16),
                          label: const Text('Play 24 kHz Voice'),
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(height: 6),
                  Text(displayOut, style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w800)),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildQVisionCard(
    BuildContext context,
    ColorScheme scheme,
    SmartFrameScenarioSpec sc,
    bool isEn,
  ) {
    final anchorList = _liveAnchors.isNotEmpty
        ? _liveAnchors
        : sc.anchors.map((a) => a.resolveTarget(_targetLang, _langDisplay)).toList(growable: false);

    return Card(
      key: const Key('sf_panel_q_vision'),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: <Widget>[
            const Text(
              'Q-Vision AI™ — Camera, Photo & Signage Scanner',
              style: TextStyle(fontSize: 16, fontWeight: FontWeight.w800),
            ),
            const SizedBox(height: 10),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: <Widget>[
                OutlinedButton.icon(
                  onPressed: _busyVision ? null : () => unawaited(_scanVisionScene(fromCamera: true)),
                  icon: const Icon(Icons.photo_camera_outlined, size: 16),
                  label: const Text('Camera'),
                ),
                OutlinedButton.icon(
                  onPressed: _busyVision ? null : () => unawaited(_scanVisionScene(pickFile: true)),
                  icon: const Icon(Icons.upload_file_outlined, size: 16),
                  label: const Text('Upload Photo'),
                ),
                FilterChip(
                  key: const Key('sf_qvision_translate_toggle'),
                  label: Text(
                    _visionTranslate
                        ? 'Translate: ON ($_langDisplay)'
                        : 'Translate: OFF (Original)',
                  ),
                  selected: _visionTranslate,
                  onSelected: (v) => setState(() => _visionTranslate = v),
                ),
                FilterChip(
                  label: const Text('Mask PII'),
                  selected: _redactPii,
                  onSelected: (v) => setState(() => _redactPii = v),
                ),
                FilledButton.icon(
                  key: const Key('sf_qvision_scan_btn'),
                  style: FilledButton.styleFrom(backgroundColor: scheme.secondary),
                  onPressed: _busyVision ? null : () => unawaited(_scanVisionScene()),
                  icon: const Icon(Icons.document_scanner_rounded, size: 16),
                  label: Text(_busyVision ? 'Scanning...' : 'Scan & Translate Scene'),
                ),
              ],
            ),
            if (_busyVision) ...<Widget>[
              const SizedBox(height: 10),
              Column(
                key: const Key('sf_qvision_progress_bar'),
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: <Widget>[
                  Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: <Widget>[
                      Text(
                        _visionProgressStage,
                        style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w700),
                      ),
                      Text(
                        '$_visionProgressPct%',
                        style: TextStyle(fontSize: 12, fontWeight: FontWeight.w800, color: scheme.secondary),
                      ),
                    ],
                  ),
                  const SizedBox(height: 4),
                  LinearProgressIndicator(value: _visionProgressPct / 100.0),
                ],
              ),
            ],
            const SizedBox(height: 10),
            _buildScenarioChipsRow(scheme),
            if (_visionCroppedBytes != null) ...<Widget>[
              const SizedBox(height: 10),
              ClipRRect(
                borderRadius: BorderRadius.circular(10),
                child: Image.memory(
                  _visionCroppedBytes!,
                  key: const Key('sf_qvision_cropped_preview'),
                  height: 130,
                  fit: BoxFit.contain,
                ),
              ),
            ],
            if (_visionCleanPlainText.isNotEmpty || _visionExtractedData.isNotEmpty) ...<Widget>[
              const SizedBox(height: 10),
              Wrap(
                spacing: 6,
                runSpacing: 6,
                children: <Widget>[
                  ChoiceChip(
                    key: const Key('sf_qvision_view_text'),
                    label: const Text('Clean Text'),
                    selected: _visionViewMode == 'text',
                    onSelected: (_) => setState(() => _visionViewMode = 'text'),
                  ),
                  ChoiceChip(
                    key: const Key('sf_qvision_view_kv'),
                    label: const Text('Key-Value'),
                    selected: _visionViewMode == 'kv',
                    onSelected: (_) => setState(() => _visionViewMode = 'kv'),
                  ),
                  ChoiceChip(
                    key: const Key('sf_qvision_view_json'),
                    label: const Text('JSON'),
                    selected: _visionViewMode == 'json',
                    onSelected: (_) => setState(() => _visionViewMode = 'json'),
                  ),
                ],
              ),
              const SizedBox(height: 8),
              Container(
                width: double.infinity,
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(
                  color: scheme.surfaceContainerLow,
                  borderRadius: BorderRadius.circular(10),
                  border: Border.all(color: scheme.outline.withValues(alpha: 0.35)),
                ),
                child: SelectableText(
                  _visionViewMode == 'json'
                      ? const JsonEncoder.withIndent('  ').convert(_visionExtractedData)
                      : (_visionViewMode == 'kv'
                          ? _visionExtractedData.entries.map((e) => '${e.key}: ${e.value}').join('\n')
                          : _visionCleanPlainText),
                  style: const TextStyle(fontSize: 12.5, height: 1.45),
                ),
              ),
            ],
            if (_visionMissingFields.isNotEmpty || _visionMissingDetails.isNotEmpty) ...<Widget>[
              const SizedBox(height: 8),
              Container(
                key: const Key('sf_qvision_missing_info'),
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(
                  color: Colors.amber.withValues(alpha: 0.12),
                  borderRadius: BorderRadius.circular(10),
                  border: Border.all(color: Colors.amber.withValues(alpha: 0.45)),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Text(
                      'Missing Information (${_visionMissingFields.length})',
                      style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w800),
                    ),
                    const SizedBox(height: 4),
                    ..._visionMissingDetails.map(
                      (d) => Text(
                        '${d['label'] ?? d['field'] ?? 'Field'}: ${d['reason'] ?? ''}',
                        style: const TextStyle(fontSize: 12),
                      ),
                    ),
                  ],
                ),
              ),
            ],
            if (_visionNotice.isNotEmpty) ...<Widget>[
              const SizedBox(height: 8),
              Text(_visionNotice, style: TextStyle(fontSize: 12, color: scheme.tertiary)),
            ],
            const SizedBox(height: 12),
            for (var i = 0; i < anchorList.length; i++)
              Container(
                margin: const EdgeInsets.only(bottom: 8),
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: scheme.surfaceContainerLow,
                  borderRadius: BorderRadius.circular(12),
                  border: Border.all(color: scheme.outline.withValues(alpha: 0.45)),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Row(
                      children: <Widget>[
                        Expanded(
                          child: Text(
                            i < sc.anchors.length
                                ? (isEn ? sc.anchors[i].indicSourceForEn : sc.anchors[i].sourceText)
                                : sc.badge,
                            style: TextStyle(fontSize: 11.5, color: scheme.outline),
                          ),
                        ),
                        TextButton.icon(
                          onPressed: () => unawaited(_playVoiceText(anchorList[i])),
                          icon: const Icon(Icons.volume_up_rounded, size: 15),
                          label: const Text('Hear Aloud'),
                        ),
                      ],
                    ),
                    Text(anchorList[i], style: const TextStyle(fontSize: 14, fontWeight: FontWeight.w800)),
                  ],
                ),
              ),
            const SizedBox(height: 4),
            Container(
              key: const Key('sf_qvision_insight_card'),
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: scheme.secondary.withValues(alpha: 0.1),
                borderRadius: BorderRadius.circular(12),
                border: Border.all(color: scheme.secondary),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Row(
                    children: <Widget>[
                      Expanded(
                        child: Text(
                          'CONTEXTUAL GROUNDING',
                          style: TextStyle(
                            fontSize: 11,
                            fontWeight: FontWeight.w800,
                            color: scheme.secondary,
                          ),
                        ),
                      ),
                      TextButton.icon(
                        onPressed: () => unawaited(
                          _playVoiceText(_visionContextualGrounding ?? sc.contextualInsight),
                        ),
                        icon: const Icon(Icons.volume_up_rounded, size: 15),
                        label: const Text('Read Insight'),
                      ),
                    ],
                  ),
                  Text(
                    _visionContextualGrounding ?? sc.contextualInsight,
                    style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w600),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildQArNexusCard(
    BuildContext context,
    ColorScheme scheme,
    SmartFrameScenarioSpec sc,
    ({String sourceLabel, String sourceText, String translatedText}) subtitlePair,
    String activeBadge,
    String activeAnswer,
  ) {
    final activeAnchors = sc.anchors;
    final isEn = _targetLang.toLowerCase() == 'en';
    return Card(
      key: const Key('sf_panel_q_ar_nexus'),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: <Widget>[
            _buildScenarioChipsRow(scheme),
            const SizedBox(height: 12),
            // Cohesive Dark Optical HUD Container
            Container(
              padding: const EdgeInsets.all(14),
              decoration: BoxDecoration(
                color: const Color(0xFF091122),
                borderRadius: BorderRadius.circular(16),
                border: Border.all(color: const Color(0xFF38BDF8).withValues(alpha: 0.45)),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: <Widget>[
                  Row(
                    children: <Widget>[
                      Expanded(
                        child: Text(
                          sc.detectedObjectLabel,
                          style: const TextStyle(
                            color: Color(0xFF67E8F9),
                            fontSize: 11,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                      Flexible(
                        child: Text(
                          sc.badge,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(
                            color: Color(0xFFFCD34D),
                            fontSize: 11,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 10),
                  for (var i = 0; i < activeAnchors.length; i++)
                    Container(
                      margin: const EdgeInsets.only(bottom: 8),
                      padding: const EdgeInsets.all(10),
                      decoration: BoxDecoration(
                        color: const Color(0xFF13203B),
                        borderRadius: BorderRadius.circular(10),
                        border: Border.all(color: const Color(0xFFF59E0B).withValues(alpha: 0.7)),
                      ),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: <Widget>[
                          Text(
                            '${activeAnchors[i].anchorId} · ${activeAnchors[i].zDepthMeters}m · ${isEn ? activeAnchors[i].indicSourceForEn : _langDisplay}',
                            style: const TextStyle(color: Color(0xFFFCD34D), fontSize: 10.5),
                          ),
                          const SizedBox(height: 2),
                          Text(
                            i < _liveAnchors.length
                                ? _liveAnchors[i]
                                : activeAnchors[i].resolveTarget(_targetLang, _langDisplay),
                            style: const TextStyle(
                              color: Colors.white,
                              fontSize: 13,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                        ],
                      ),
                    ),
                  Container(
                    padding: const EdgeInsets.all(10),
                    decoration: BoxDecoration(
                      color: const Color(0xFF020617),
                      borderRadius: BorderRadius.circular(10),
                      border: Border.all(color: Colors.white24),
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        Text(
                          'Q-TRANSLATE AI™ LIVE SUBTITLES · $_langDisplay',
                          style: const TextStyle(
                            color: Color(0xFF34D399),
                            fontSize: 10.5,
                            fontWeight: FontWeight.w800,
                          ),
                        ),
                        const SizedBox(height: 4),
                        Text(
                          '${subtitlePair.sourceLabel}: ${subtitlePair.sourceText}',
                          style: const TextStyle(color: Colors.white70, fontSize: 12),
                        ),
                        const SizedBox(height: 2),
                        Text(
                          subtitlePair.translatedText,
                          style: const TextStyle(
                            color: Colors.white,
                            fontSize: 13.5,
                            fontWeight: FontWeight.w800,
                          ),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
            const SizedBox(height: 14),

            // Wearable AI Assistant with scenario-dynamic chips + GROUNDED answer
            Wrap(
              spacing: 8,
              runSpacing: 6,
              crossAxisAlignment: WrapCrossAlignment.center,
              alignment: WrapAlignment.spaceBetween,
              children: <Widget>[
                Row(
                  mainAxisSize: MainAxisSize.min,
                  children: <Widget>[
                    Icon(Icons.smart_toy_outlined, size: 18, color: scheme.secondary),
                    const SizedBox(width: 6),
                    const Text(
                      'Wearable AI Assistant',
                      style: TextStyle(fontSize: 14.5, fontWeight: FontWeight.w800),
                    ),
                  ],
                ),
                FilterChip(
                  label: Text('24 kHz: ${_speakMeshAnswer ? 'ON' : 'OFF'}'),
                  selected: _speakMeshAnswer,
                  onSelected: (v) => setState(() => _speakMeshAnswer = v),
                ),
              ],
            ),
            const SizedBox(height: 8),
            TextField(
              controller: _meshInputCtrl,
              decoration: const InputDecoration(
                border: OutlineInputBorder(),
                isDense: true,
                hintText: 'Ask hands-free about what is in view...',
              ),
              onSubmitted: (_) => unawaited(_askMesh()),
            ),
            const SizedBox(height: 8),
            Wrap(
              key: const Key('sf_quick_chips'),
              spacing: 6,
              runSpacing: 6,
              children: sc.quickChips.map((chip) {
                return ActionChip(
                  label: Text(chip.label, style: const TextStyle(fontSize: 12)),
                  onPressed: () => unawaited(_askMesh(chip.question)),
                );
              }).toList(growable: false),
            ),
            const SizedBox(height: 8),
            FilledButton.icon(
              key: const Key('sf_mesh_ask_btn'),
              style: FilledButton.styleFrom(backgroundColor: scheme.secondary),
              onPressed: _busyMesh ? null : () => unawaited(_askMesh()),
              icon: const Icon(Icons.send_rounded, size: 16),
              label: Text(_busyMesh ? 'Thinking...' : 'Ask AI'),
            ),
            const SizedBox(height: 10),
            Container(
              key: const Key('sf_mesh_answer_card'),
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: scheme.surfaceContainerLow,
                borderRadius: BorderRadius.circular(12),
                border: Border.all(color: scheme.outline.withValues(alpha: 0.45)),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Wrap(
                    spacing: 8,
                    runSpacing: 4,
                    crossAxisAlignment: WrapCrossAlignment.center,
                    alignment: WrapAlignment.spaceBetween,
                    children: <Widget>[
                      Text(
                        '$activeBadge · 0 B DISK',
                        style: TextStyle(
                          fontSize: 11,
                          fontWeight: FontWeight.w800,
                          color: scheme.tertiary,
                        ),
                      ),
                      TextButton.icon(
                        onPressed: () => unawaited(_playVoiceText(activeAnswer)),
                        icon: const Icon(Icons.volume_up_rounded, size: 15),
                        label: const Text('Replay Voice'),
                      ),
                    ],
                  ),
                  const SizedBox(height: 4),
                  Text(activeAnswer, style: const TextStyle(fontSize: 13.5, fontWeight: FontWeight.w600)),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildScenarioChipsRow(ColorScheme scheme) {
    return Wrap(
      spacing: 6,
      runSpacing: 6,
      children: List<Widget>.generate(kSmartFrameScenarios.length, (i) {
        final item = kSmartFrameScenarios[i];
        return ChoiceChip(
          key: Key('sf_scenario_${item.id}'),
          label: Text(item.shortLabel, style: const TextStyle(fontSize: 12)),
          selected: _scenarioIndex == i,
          selectedColor: scheme.secondary.withValues(alpha: 0.2),
          onSelected: (_) => _selectScenario(i),
        );
      }),
    );
  }
}

class _PillarChip extends StatelessWidget {
  const _PillarChip({
    super.key,
    required this.selected,
    required this.icon,
    required this.label,
    required this.onTap,
  });

  final bool selected;
  final IconData icon;
  final String label;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return ChoiceChip(
      avatar: Icon(icon, size: 16, color: selected ? scheme.secondary : scheme.onSurface),
      label: Text(label, style: const TextStyle(fontWeight: FontWeight.w700)),
      selected: selected,
      selectedColor: scheme.secondary.withValues(alpha: 0.16),
      onSelected: (_) => onTap(),
    );
  }
}
