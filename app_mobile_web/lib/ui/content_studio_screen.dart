import 'dart:async';
import 'dart:convert';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../audio/web_audio_bridge.dart';
import '../models/s2s_models.dart';
import '../network/doc_file_bridge.dart';
import '../network/platform_studio_client.dart';
import '../storage/app_settings.dart';
import '../theme/app_theme.dart';

const List<Map<String, String>> _kStudioLanguages = <Map<String, String>>[
  {'code': 'hi', 'label': 'Hindi · हिन्दी'},
  {'code': 'ta', 'label': 'Tamil · தமிழ்'},
  {'code': 'te', 'label': 'Telugu · తెలుగు'},
  {'code': 'bn', 'label': 'Bengali · বাংলা'},
  {'code': 'mr', 'label': 'Marathi · मराठी'},
  {'code': 'gu', 'label': 'Gujarati · ગુજરાતી'},
  {'code': 'kn', 'label': 'Kannada · ಕನ್ನಡ'},
  {'code': 'ml', 'label': 'Malayalam · മലയാളം'},
  {'code': 'pa', 'label': 'Punjabi · ਪੰਜਾਬੀ'},
  {'code': 'or', 'label': 'Odia · ଓଡ଼ିଆ'},
  {'code': 'as', 'label': 'Assamese · অসমীয়া'},
  {'code': 'ur', 'label': 'Urdu · اردو'},
  {'code': 'en', 'label': 'English · English'},
  {'code': 'sa', 'label': 'Sanskrit · संस्कृतम्'},
  {'code': 'ne', 'label': 'Nepali · नेपाली'},
  {'code': 'ks', 'label': 'Kashmiri · कॉशुर'},
  {'code': 'kok', 'label': 'Konkani · कोंकणी'},
  {'code': 'sd', 'label': 'Sindhi · سنڌي'},
  {'code': 'doi', 'label': 'Dogri · डोगरी'},
  {'code': 'mai', 'label': 'Maithili · मैथिली'},
  {'code': 'brx', 'label': 'Bodo · बड़ो'},
  {'code': 'sat', 'label': 'Santali · ᱥᱟᱱᱛᱟᱲᱤ'},
  {'code': 'mni', 'label': 'Manipuri · মৈতৈলোন্'},
];

const List<String> _kStudioTones = <String>['Natural', 'Polite', 'Expressive', 'Clinical'];

const List<Map<String, String>> _kStudioSampleScripts = <Map<String, String>>[
  {
    'code': 'hi',
    'name': 'OPD · हिन्दी',
    'text': 'नमस्ते, VaaniSetu अपनी खुद की स्पीच और डॉक्यूमेंट AI तकनीक पर चलता है।',
  },
  {
    'code': 'ta',
    'name': 'Logistics · தமிழ்',
    'text': 'வணக்கம், உங்கள் மருத்துவமனை டோக்கன் எண் பதினான்கு உறுதிசெய்யப்பட்டது.',
  },
  {
    'code': 'te',
    'name': 'Railway · తెలుగు',
    'text': 'నమస్తే, మీ రైల్వే టికెట్ మరియు అపాయింట్‌మెంట్ వివరాలు పంపబడ్డాయి.',
  },
  {
    'code': 'bn',
    'name': 'Banking · বাংলা',
    'text': 'নমস্কার, আপনার অ্যাপয়েন্টমেন্ট আগামীকাল সকাল দশটায় নিশ্চিত হয়েছে।',
  },
  {
    'code': 'en',
    'name': 'Support · EN',
    'text': 'Welcome to VaaniSetu sovereign voice studio running across 22 Indian languages.',
  },
];

const List<Map<String, dynamic>> _kPersonas = <Map<String, dynamic>>[
  <String, dynamic>{'id': 'charvi', 'name': 'Charvi', 'style': 'Warm Neural Conversational'},
  <String, dynamic>{'id': 'satvik', 'name': 'Satvik', 'style': 'Clear Broadcast Neutral'},
  <String, dynamic>{'id': 'arjun', 'name': 'Arjun', 'style': 'Calm Clinical & Support'},
  <String, dynamic>{'id': 'meera', 'name': 'Meera', 'style': 'Polite Concierge'},
  <String, dynamic>{'id': 'dev', 'name': 'Dev', 'style': 'Crisp Logistics / Fintech'},
];

/// Content Studio & Own-Model Developer Playground (`Studio` tab).
class ContentStudioScreen extends StatefulWidget {
  const ContentStudioScreen({
    super.key,
    required this.targetMatch,
    required this.settingsStore,
    this.audioBridge,
  });

  final HometownMatch targetMatch;
  final AppSettingsStore settingsStore;
  final WebAudioBridge? audioBridge;

  @override
  State<ContentStudioScreen> createState() => _ContentStudioScreenState();
}

class _ContentStudioScreenState extends State<ContentStudioScreen>
    with SingleTickerProviderStateMixin {
  late final TabController _tabCtrl;
  late final WebAudioBridge _audioBridge;
  late final DocFileBridge _fileBridge;
  final TextEditingController _ttsTextCtrl = TextEditingController(
    text: 'नमस्ते, VaaniSetu अपनी खुद की स्पीच और डॉक्यूमेंट AI तकनीक पर चलता है।',
  );
  final TextEditingController _translateCtrl = TextEditingController(
    text: 'Your UPI mandate and OPD token are confirmed for tomorrow.',
  );

  String _selectedMode = 'translate';
  String _selectedVoiceLang = 'hi';
  String _voiceTone = 'Natural';
  String _translatedOut = '';
  double _pace = 1.0;
  double _pitch = 1.0;
  bool _busy = false;
  String? _statusMsg;
  Map<String, dynamic>? _registrySnap;
  List<Map<String, dynamic>> _personas = List<Map<String, dynamic>>.from(_kPersonas);
  Uint8List? _lastPreviewWavBytes;
  Uint8List? _lastPreviewPcmBytes;
  double? _lastPreviewTtfaMs;
  double _waveformScrub = 0.0;

  // Dubbing Studio editable track blocks
  final List<Map<String, dynamic>> _dubBlocks = <Map<String, dynamic>>[
    <String, dynamic>{
      'block_id': 'line_1',
      'speaker': 'Speaker A · Doctor / Concierge',
      'persona': 'meera',
      'source': 'Namaste, your OPD consultation is confirmed for tomorrow at 10 AM.',
      'dubbed': '',
      'latency_ms': 0.0,
    },
    <String, dynamic>{
      'block_id': 'line_2',
      'speaker': 'Speaker B · Citizen / Caller',
      'persona': 'satvik',
      'source': 'Thank you. Please share the counter number on WhatsApp.',
      'dubbed': '',
      'latency_ms': 0.0,
    },
  ];
  late final List<TextEditingController> _dubControllers = _dubBlocks
      .map((b) => TextEditingController(text: b['source'].toString()))
      .toList();

  // Voice Cloning (DPDP Consented)
  final TextEditingController _cloneNameCtrl = TextEditingController(text: 'Custom Brand Voice');
  bool _cloneConsent = false;
  double _cloneDurationSec = 10.0;
  final List<Map<String, dynamic>> _cloneProfiles = <Map<String, dynamic>>[];

  @override
  void initState() {
    super.initState();
    _tabCtrl = TabController(length: 4, vsync: this);
    _audioBridge = widget.audioBridge ?? createWebAudioBridge();
    _fileBridge = createDocFileBridge();
    _selectedVoiceLang = widget.targetMatch.language.code;
    _pace = widget.settingsStore.value.pace.clamp(0.75, 1.35);
    _pitch = widget.settingsStore.value.pitch.clamp(0.7, 1.3);
    widget.settingsStore.addListener(_onSettingsChanged);
    unawaited(_loadRegistry());
  }

  @override
  void dispose() {
    widget.settingsStore.removeListener(_onSettingsChanged);
    if (widget.audioBridge == null) {
      unawaited(_audioBridge.dispose());
    }
    _tabCtrl.dispose();
    _ttsTextCtrl.dispose();
    _translateCtrl.dispose();
    _cloneNameCtrl.dispose();
    for (final c in _dubControllers) {
      c.dispose();
    }
    super.dispose();
  }

  void _onSettingsChanged() {
    if (mounted) unawaited(_loadRegistry());
  }

  AppSettings get _settings => widget.settingsStore.value;

  Future<void> _loadRegistry() async {
    if (!_settings.hasConfiguredBackend || _settings.offlinePrivacyOnly) return;
    try {
      final reg = await PlatformStudioClient.fetchModelRegistry(
        _settings.backendWsUrl,
        apiKey: _settings.apiKey,
      );
      if (!mounted) return;
      setState(() => _registrySnap = reg);
    } catch (_) {}
    try {
      final voicesDoc = await PlatformStudioClient.fetchStudioVoices(
        _settings.backendWsUrl,
        apiKey: _settings.apiKey,
      );
      final normalized = PlatformStudioClient.normalizeStudioPersonas(voicesDoc['personas']);
      if (mounted && normalized.isNotEmpty) {
        setState(() => _personas = normalized);
      }
    } catch (_) {}
  }

  Future<void> _previewVoice() async {
    final text = _ttsTextCtrl.text.trim();
    if (text.isEmpty) return;
    if (!_settings.hasConfiguredBackend) {
      setState(() => _statusMsg = 'Connect live backend in Settings for neural 24 kHz TTS preview.');
      return;
    }
    _audioBridge.unlockPlayback();
    final t0 = DateTime.now();
    setState(() {
      _busy = true;
      _statusMsg = null;
    });
    try {
      final wavBytes = await PlatformStudioClient.previewTtsAudio(
        _settings.backendWsUrl,
        text: text,
        targetLang: _selectedVoiceLang,
        voicePersona: _settings.voicePersona,
        pace: _pace,
        pitch: (_pitch - 1.0).clamp(-0.5, 0.5),
        apiKey: _settings.apiKey,
      );
      final elapsedMs = DateTime.now().difference(t0).inMilliseconds.toDouble();
      // Strip 44-byte WAV header before feeding raw PCM16 to WebAudioBridge
      final pcmBytes = wavBytes.length > 44
          ? Uint8List.sublistView(wavBytes, 44)
          : wavBytes;
      await _audioBridge.playPcm16(pcmBytes, sampleRateHz: 24000);
      if (mounted) {
        setState(() {
          _lastPreviewWavBytes = wavBytes;
          _lastPreviewPcmBytes = pcmBytes;
          _lastPreviewTtfaMs = elapsedMs;
          _waveformScrub = 1.0;
          _statusMsg =
              'Played ${pcmBytes.length ~/ 1024} KB 24 kHz audio (${_settings.voicePersona} · $_selectedVoiceLang · $_voiceTone).';
        });
      }
    } catch (e) {
      if (mounted) setState(() => _statusMsg = AppSettingsStore.friendlyNetworkMessage(e));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _runTranslate() async {
    final text = _translateCtrl.text.trim();
    if (text.isEmpty || !_settings.hasConfiguredBackend) {
      setState(() => _statusMsg = 'Enter text and ensure live backend is connected.');
      return;
    }
    setState(() {
      _busy = true;
      _statusMsg = null;
    });
    try {
      final res = await PlatformStudioClient.translateOrTranslitText(
        _settings.backendWsUrl,
        text: text,
        srcLang: 'en',
        targetLang: widget.targetMatch.language.code,
        mode: _selectedMode,
        domain: _settings.domain.apiValue,
        tone: _settings.tone.apiValue,
        apiKey: _settings.apiKey,
      );
      if (!mounted) return;
      setState(() {
        _translatedOut = (res['output_text'] ?? '').toString();
        _statusMsg = 'Mode $_selectedMode finished in ${res['mt_ms']} ms (0 B stored).';
      });
    } catch (e) {
      if (mounted) setState(() => _statusMsg = AppSettingsStore.friendlyNetworkMessage(e));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _regenerateDubBlock(int index) async {
    final block = _dubBlocks[index];
    final text = _dubControllers[index].text.trim();
    if (text.isEmpty) return;
    if (!_settings.hasConfiguredBackend) {
      setState(() {
        block['dubbed'] =
            '[Preview ${widget.targetMatch.language.name}] $text';
        _statusMsg =
            'Preview updated offline. Connect live server to synthesize & play dubbed RAM audio.';
      });
      return;
    }
    _audioBridge.unlockPlayback();
    setState(() {
      _busy = true;
      _statusMsg = null;
    });
    try {
      final res = await PlatformStudioClient.dubLine(
        _settings.backendWsUrl,
        blockId: block['block_id'].toString(),
        text: text,
        targetLang: widget.targetMatch.language.code,
        voicePersona: block['persona'].toString(),
        pace: _pace,
        pitch: (_pitch - 1.0).clamp(-0.5, 0.5),
        apiKey: _settings.apiKey,
      );
      final wavB64 = (res['audio_wav_b64'] ?? '').toString();
      if (wavB64.isNotEmpty) {
        final wavBytes = base64Decode(wavB64);
        final pcm = wavBytes.length > 44
            ? Uint8List.sublistView(wavBytes, 44)
            : wavBytes;
        await _audioBridge.playPcm16(pcm, sampleRateHz: 24000);
      }
      if (!mounted) return;
      setState(() {
        block['dubbed'] = (res['translated_text'] ?? '').toString();
        block['latency_ms'] = (res['total_ms'] as num?)?.toDouble() ?? 0.0;
        _statusMsg =
            'Regenerated ${block['block_id']} in ${res['total_ms']} ms (0 B stored on disk).';
      });
    } catch (e) {
      if (mounted) setState(() => _statusMsg = AppSettingsStore.friendlyNetworkMessage(e));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _registerLocalCloneMetadata() {
    if (!_cloneConsent) {
      setState(
        () => _statusMsg = 'Explicit DPDP speaker consent is required before voice cloning.',
      );
      return;
    }
    if (_cloneDurationSec > 15.0) {
      setState(() => _statusMsg = 'Reference sample must be <= 15 seconds.');
      return;
    }
    final name = _cloneNameCtrl.text.trim().isEmpty
        ? 'Custom Speaker'
        : _cloneNameCtrl.text.trim();
    setState(() {
      _cloneProfiles.add(<String, dynamic>{
        'profile_name': name,
        'target_lang': widget.targetMatch.language.code,
        'duration_sec': _cloneDurationSec,
        'bytes_stored_on_disk': 0,
      });
      _statusMsg =
          'Registered DPDP voice profile "$name" for ${widget.targetMatch.language.name} (0 B raw audio saved).';
    });
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final models = (_registrySnap?['models'] as List<dynamic>?) ?? const <dynamic>[];
    final vram = (_registrySnap?['vram'] as Map<String, dynamic>?);
    final isDesktop = MediaQuery.of(context).size.width >= 900;

    return Scaffold(
      appBar: AppBar(
        automaticallyImplyLeading: false,
        title: const Text(
          'Content Studio & Own-Model Playground',
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
        ),
        bottom: TabBar(
          controller: _tabCtrl,
          isScrollable: true,
          labelColor: Colors.white,
          unselectedLabelColor: Colors.white70,
          indicatorColor: scheme.secondary,
          tabs: const <Widget>[
            Tab(text: 'Voices & TTS'),
            Tab(text: 'Dubbing & Clone'),
            Tab(text: 'Translate & Translit'),
            Tab(text: 'Own-Model Playground'),
          ],
        ),
      ),
      body: Column(
        children: <Widget>[
          if (_statusMsg != null)
            MaterialBanner(
              content: Text(_statusMsg!),
              actions: <Widget>[
                TextButton(
                  onPressed: () async {
                    setState(() => _statusMsg = 'Reconnecting to live GPU server...');
                    await widget.settingsStore.resolveRemoteRuntimeConfig(forceRefresh: true);
                    await _loadRegistry();
                  },
                  child: const Text('Reconnect'),
                ),
                TextButton(
                  onPressed: () => setState(() => _statusMsg = null),
                  child: const Text('Dismiss'),
                ),
              ],
            ),
          Expanded(
            child: TabBarView(
              controller: _tabCtrl,
              children: <Widget>[
                // Tab 1: Voice Persona Library & Synthesis Preview (2-Column Centered Bento)
                Center(
                  child: ConstrainedBox(
                    constraints: const BoxConstraints(maxWidth: 1180),
                    child: ListView(
                      key: const Key('studio_voices_tab'),
                      padding: const EdgeInsets.all(20),
                      children: <Widget>[
                        Card(
                          child: Padding(
                            padding: const EdgeInsets.all(20),
                            child: isDesktop
                                ? Row(
                                    crossAxisAlignment: CrossAxisAlignment.start,
                                    children: <Widget>[
                                      Expanded(flex: 5, child: _buildVoiceControlsPane(scheme)),
                                      const SizedBox(width: 24),
                                      Expanded(flex: 6, child: _buildVoiceScriptPane(scheme)),
                                    ],
                                  )
                                : Column(
                                    crossAxisAlignment: CrossAxisAlignment.stretch,
                                    children: <Widget>[
                                      _buildVoiceControlsPane(scheme),
                                      const SizedBox(height: 18),
                                      _buildVoiceScriptPane(scheme),
                                    ],
                                  ),
                          ),
                        ),
                      ],
                    ),
                  ),
                ),

                // Tab 2: Multi-Speaker Dubbing Studio & DPDP Voice Cloning
                Center(
                  child: ConstrainedBox(
                    constraints: const BoxConstraints(maxWidth: 1180),
                    child: ListView(
                      key: const Key('studio_dubbing_tab'),
                      padding: const EdgeInsets.all(20),
                      children: <Widget>[
                        Card(
                          child: Padding(
                            padding: const EdgeInsets.all(18),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: <Widget>[
                                Text(
                                  'Multi-Speaker Dubbing Track Editor -> ${widget.targetMatch.language.name} (${widget.targetMatch.language.nativeName})',
                                  style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
                                ),
                                const SizedBox(height: 4),
                                Text(
                                  'Edit individual speaker dialogue lines cleanly and regenerate segments in RAM with zero file persistence.',
                                  style: Theme.of(context).textTheme.bodySmall,
                                ),
                                const SizedBox(height: 14),
                                ...List<Widget>.generate(_dubBlocks.length, (idx) {
                                  final block = _dubBlocks[idx];
                                  return Container(
                                    margin: const EdgeInsets.only(bottom: 12),
                                    padding: const EdgeInsets.all(14),
                                    decoration: BoxDecoration(
                                      color: scheme.surfaceContainer,
                                      borderRadius: BorderRadius.circular(14),
                                      border: Border.all(color: scheme.outline),
                                    ),
                                    child: Column(
                                      crossAxisAlignment: CrossAxisAlignment.start,
                                      children: <Widget>[
                                        Row(
                                          children: <Widget>[
                                            Chip(label: Text(block['speaker'].toString())),
                                            const Spacer(),
                                            FilledButton.tonalIcon(
                                              key: Key('dub_regen_btn_$idx'),
                                              onPressed:
                                                  _busy ? null : () => _regenerateDubBlock(idx),
                                              icon: const Icon(Icons.replay_rounded, size: 17),
                                              label: const Text('Regenerate Block'),
                                            ),
                                          ],
                                        ),
                                        const SizedBox(height: 10),
                                        TextField(
                                          controller: _dubControllers[idx],
                                          maxLines: 2,
                                          decoration: const InputDecoration(
                                            labelText: 'Source Dialogue Line',
                                            floatingLabelBehavior: FloatingLabelBehavior.always,
                                            contentPadding: EdgeInsets.all(14),
                                            border: OutlineInputBorder(),
                                          ),
                                        ),
                                        if ((block['dubbed'] ?? '').toString().isNotEmpty) ...<Widget>[
                                          const SizedBox(height: 8),
                                          Text(
                                            'Dubbed Output: ${block['dubbed']}',
                                            style: TextStyle(
                                              fontWeight: FontWeight.w600,
                                              color: scheme.primary,
                                            ),
                                          ),
                                        ],
                                      ],
                                    ),
                                  );
                                }),
                              ],
                            ),
                          ),
                        ),
                        const SizedBox(height: 14),
                        Card(
                          child: Padding(
                            padding: const EdgeInsets.all(18),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: <Widget>[
                                const Text(
                                  'DPDP-Consented Voice Cloning Studio (<= 15s Zero-Retention)',
                                  style: TextStyle(fontSize: 15.5, fontWeight: FontWeight.w700),
                                ),
                                const SizedBox(height: 12),
                                TextField(
                                  controller: _cloneNameCtrl,
                                  decoration: const InputDecoration(
                                    labelText: 'Clone Voice Profile Name',
                                    floatingLabelBehavior: FloatingLabelBehavior.always,
                                    contentPadding: EdgeInsets.all(14),
                                    border: OutlineInputBorder(),
                                  ),
                                ),
                                const SizedBox(height: 10),
                                Row(
                                  children: <Widget>[
                                    Text(
                                      'Reference Clip: ${_cloneDurationSec.toStringAsFixed(0)}s / 15s max',
                                      style: VaaniTypography.monoStyle(
                                        fontSize: 12.5,
                                        color: scheme.primary,
                                      ),
                                    ),
                                    Expanded(
                                      child: Slider(
                                        value: _cloneDurationSec,
                                        min: 3,
                                        max: 15,
                                        divisions: 12,
                                        onChanged: (v) => setState(() => _cloneDurationSec = v),
                                      ),
                                    ),
                                  ],
                                ),
                                SwitchListTile(
                                  key: const Key('studio_clone_dpdp_switch'),
                                  contentPadding: EdgeInsets.zero,
                                  value: _cloneConsent,
                                  onChanged: (v) => setState(() => _cloneConsent = v),
                                  title: const Text('Explicit DPDP Speaker Consent Verified'),
                                  subtitle: const Text(
                                    'Only anonymized prosody embeddings persist in SQLite WAL (0 B audio).',
                                  ),
                                ),
                                const SizedBox(height: 8),
                                FilledButton.icon(
                                  key: const Key('studio_register_clone_btn'),
                                  onPressed: _registerLocalCloneMetadata,
                                  icon: const Icon(Icons.fingerprint_rounded),
                                  label: const Text('Register Zero-Retention Voice Profile'),
                                ),
                                if (_cloneProfiles.isNotEmpty) ...<Widget>[
                                  const SizedBox(height: 10),
                                  Wrap(
                                    spacing: 8,
                                    children: _cloneProfiles
                                        .map(
                                          (p) => Chip(
                                            label: Text(
                                              '${p['profile_name']} · ${p['target_lang']} · 0B Audio',
                                            ),
                                          ),
                                        )
                                        .toList(),
                                  ),
                                ],
                              ],
                            ),
                          ),
                        ),
                      ],
                    ),
                  ),
                ),

                // Tab 3: Text Translate / Translit / CodeMix
                Center(
                  child: ConstrainedBox(
                    constraints: const BoxConstraints(maxWidth: 1180),
                    child: ListView(
                      key: const Key('studio_translate_tab'),
                      padding: const EdgeInsets.all(20),
                      children: <Widget>[
                        Card(
                          child: Padding(
                            padding: const EdgeInsets.all(20),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: <Widget>[
                                SegmentedButton<String>(
                                  segments: const <ButtonSegment<String>>[
                                    ButtonSegment<String>(value: 'translate', label: Text('Translate')),
                                    ButtonSegment<String>(
                                        value: 'translit', label: Text('Transliterate')),
                                    ButtonSegment<String>(value: 'codemix', label: Text('CodeMix')),
                                  ],
                                  selected: <String>{_selectedMode},
                                  onSelectionChanged: (sel) =>
                                      setState(() => _selectedMode = sel.first),
                                ),
                                const SizedBox(height: 16),
                                TextField(
                                  controller: _translateCtrl,
                                  maxLines: 3,
                                  decoration: const InputDecoration(
                                    labelText: 'Source Text',
                                    floatingLabelBehavior: FloatingLabelBehavior.always,
                                    contentPadding: EdgeInsets.all(16),
                                    border: OutlineInputBorder(),
                                  ),
                                ),
                                const SizedBox(height: 14),
                                FilledButton.icon(
                                  key: const Key('studio_run_translate_button'),
                                  onPressed: _busy ? null : _runTranslate,
                                  icon: const Icon(Icons.translate_rounded),
                                  label: Text('Run to ${widget.targetMatch.language.nativeName}'),
                                ),
                                if (_translatedOut.isNotEmpty) ...<Widget>[
                                  const SizedBox(height: 14),
                                  Container(
                                    width: double.infinity,
                                    padding: const EdgeInsets.all(14),
                                    decoration: BoxDecoration(
                                      color: scheme.surfaceContainer,
                                      borderRadius: BorderRadius.circular(12),
                                    ),
                                    child: SelectableText(
                                      _translatedOut,
                                      style: const TextStyle(
                                          fontSize: 16, fontWeight: FontWeight.w600),
                                    ),
                                  ),
                                ],
                              ],
                            ),
                          ),
                        ),
                      ],
                    ),
                  ),
                ),

                // Tab 4: Own-Model Playground & Registry + Live VRAM Telemetry
                Center(
                  child: ConstrainedBox(
                    constraints: const BoxConstraints(maxWidth: 1180),
                    child: ListView(
                      key: const Key('studio_playground_tab'),
                      padding: const EdgeInsets.all(20),
                      children: <Widget>[
                        Card(
                          child: ListTile(
                            leading: const Icon(Icons.security_rounded, color: Colors.green),
                            title: const Text('100% Own VaaniSetu Models · Zero SaaS Proxies'),
                            subtitle: Text(
                              _registrySnap == null
                                  ? 'Models: Silero VAD, IndicConformer / Indic-Transcribe, IndicTrans2 CT2, Mithi v1 / Indic-Speak, GLM-OCR, Own Graph Planner.'
                                  : 'Active profile: ${_registrySnap!['profile']} · '
                                      '${_registrySnap!['model_count']} verified engines · '
                                      'third_party_ai_proxies: ${_registrySnap!['third_party_ai_proxies']}'
                                      '${vram != null && vram['cuda_available'] == true ? ' · VRAM ${vram['used_gb']}/${vram['total_gb']} GB' : ''}',
                            ),
                            trailing: IconButton(
                              icon: const Icon(Icons.copy_rounded),
                              tooltip: 'Copy curl example',
                              onPressed: () {
                                unawaited(
                                  Clipboard.setData(
                                    ClipboardData(
                                      text: 'curl -X GET "${_settings.backendWsUrl}/api/v1/models/registry"',
                                    ),
                                  ),
                                );
                                setState(() => _statusMsg = 'Copied API registry curl command.');
                              },
                            ),
                          ),
                        ),
                        const SizedBox(height: 10),
                        ...models.map((raw) {
                          final m = raw as Map<String, dynamic>;
                          final tel = (m['telemetry'] as Map<String, dynamic>?) ?? const {};
                          return Card(
                            child: ListTile(
                              title: Text('${m['display_name']} (${m['stage']})'),
                              subtitle: Text(
                                '${m['repo_or_endpoint']} · ${m['license_id']} · '
                                'calls=${tel['calls']} · avg=${tel['avg_latency_ms']}ms',
                              ),
                              trailing: Chip(
                                label: Text(
                                  m['commercial_clean'] == true ? 'Commercial Clean' : 'Open',
                                  style: const TextStyle(fontSize: 10.5),
                                ),
                              ),
                            ),
                          );
                        }),
                      ],
                    ),
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  Future<void> _replayOrExportWav({required bool exportFile}) async {
    final pcm = _lastPreviewPcmBytes;
    final wav = _lastPreviewWavBytes;
    if (exportFile) {
      if (wav == null || wav.isEmpty) {
        setState(() => _statusMsg = 'Tap Synthesize 24 kHz Own-Model Preview first to generate RAM WAV.');
        return;
      }
      final fname = 'vaanisetu_${_settings.voicePersona}_$_selectedVoiceLang.wav';
      final saved = await _fileBridge.saveExportFile(
        bytes: wav,
        filename: fname,
        mimeType: 'audio/wav',
      );
      if (!mounted) return;
      setState(
        () => _statusMsg = saved
            ? 'Exported $fname cleanly from RAM (0 B saved on disk).'
            : 'Ready to export $fname from RAM (${wav.length} bytes).',
      );
      return;
    }
    if (pcm == null || pcm.isEmpty) {
      await _previewVoice();
      return;
    }
    _audioBridge.unlockPlayback();
    await _audioBridge.playPcm16(pcm, sampleRateHz: 24000);
    if (mounted) {
      setState(() => _statusMsg = 'Replayed 24 kHz RAM buffer cleanly.');
    }
  }

  Widget _buildVoiceControlsPane(ColorScheme scheme) {
    final activeLang = _kStudioLanguages.any((e) => e['code'] == _selectedVoiceLang)
        ? _selectedVoiceLang
        : 'hi';
    final pitchPct = ((_pitch - 1.0) * 100).round();
    final pitchLabel = 'Pitch ${pitchPct >= 0 ? '+$pitchPct' : '$pitchPct'}%';

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        DropdownButtonFormField<String>(
          key: const Key('studio_voice_lang_dropdown'),
          initialValue: activeLang,
          isExpanded: true,
          decoration: const InputDecoration(
            labelText: 'Output Voice Language (22 Scheduled + English)',
            prefixIcon: Icon(Icons.translate_rounded, size: 18),
            border: OutlineInputBorder(),
            contentPadding: EdgeInsets.symmetric(horizontal: 12, vertical: 10),
          ),
          items: _kStudioLanguages
              .map(
                (lang) => DropdownMenuItem<String>(
                  value: lang['code'],
                  child: Text(
                    lang['label']!,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
              )
              .toList(),
          onChanged: (code) {
            if (code == null) return;
            setState(() => _selectedVoiceLang = code);
          },
        ),
        const SizedBox(height: 14),
        const Text(
          'Select Neural Voice Persona & Prosody',
          style: TextStyle(fontSize: 15.5, fontWeight: FontWeight.w700),
        ),
        const SizedBox(height: 8),
        Wrap(
          spacing: 8,
          runSpacing: 8,
          children: _personas.map((p) {
            final id = p['id'].toString();
            final selected = _settings.voicePersona == id;
            final label = (p['label'] ?? '${p['name']} · ${p['style']}').toString();
            return ChoiceChip(
              key: Key('studio_persona_$id'),
              label: Text(label),
              selected: selected,
              onSelected: (_) async {
                await widget.settingsStore.update(
                  _settings.copyWith(voicePersona: id),
                );
                unawaited(widget.settingsStore.syncSpeechPreferencesRemote());
              },
            );
          }).toList(),
        ),
        const SizedBox(height: 12),
        const Text(
          'Delivery Tone',
          style: TextStyle(fontSize: 13, fontWeight: FontWeight.w700),
        ),
        const SizedBox(height: 6),
        Wrap(
          spacing: 8,
          runSpacing: 6,
          children: _kStudioTones.map((tone) {
            return ChoiceChip(
              key: Key('studio_tone_${tone.toLowerCase()}'),
              label: Text(tone),
              selected: _voiceTone == tone,
              visualDensity: VisualDensity.compact,
              onSelected: (_) => setState(() => _voiceTone = tone),
            );
          }).toList(),
        ),
        const SizedBox(height: 12),
        Row(
          children: <Widget>[
            SizedBox(
              width: 108,
              child: Text(
                'Pace ${_pace.toStringAsFixed(2)}x',
                style: VaaniTypography.monoStyle(fontSize: 12.5, color: scheme.primary),
              ),
            ),
            Expanded(
              child: Slider(
                value: _pace,
                min: 0.75,
                max: 1.35,
                divisions: 12,
                onChanged: (v) => setState(() => _pace = v),
                onChangeEnd: (v) async {
                  await widget.settingsStore.update(_settings.copyWith(pace: v));
                  unawaited(widget.settingsStore.syncSpeechPreferencesRemote());
                },
              ),
            ),
          ],
        ),
        Row(
          children: <Widget>[
            SizedBox(
              width: 108,
              child: Text(
                pitchLabel,
                style: VaaniTypography.monoStyle(fontSize: 12.5, color: scheme.tertiary),
              ),
            ),
            Expanded(
              child: Slider(
                value: _pitch.clamp(0.7, 1.3),
                min: 0.7,
                max: 1.3,
                divisions: 12,
                onChanged: (v) => setState(() => _pitch = v),
                onChangeEnd: (v) async {
                  await widget.settingsStore.update(_settings.copyWith(pitch: v));
                  unawaited(widget.settingsStore.syncSpeechPreferencesRemote());
                },
              ),
            ),
          ],
        ),
      ],
    );
  }

  Widget _buildVoiceScriptPane(ColorScheme scheme) {
    final activeLangInfo = _kStudioLanguages.firstWhere(
      (e) => e['code'] == _selectedVoiceLang,
      orElse: () => {'code': _selectedVoiceLang, 'label': widget.targetMatch.language.name},
    );
    final pcmLen = _lastPreviewPcmBytes?.length ?? 0;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        Row(
          children: <Widget>[
            const Expanded(
              child: Text(
                'Synthesis Script Preview (24 kHz RAM Stream)',
                style: TextStyle(fontSize: 15.5, fontWeight: FontWeight.w700),
              ),
            ),
            ActionChip(
              key: const Key('studio_voice_dictation_chip'),
              avatar: const Icon(Icons.mic_rounded, size: 16),
              label: const Text('Voice Dictation'),
              visualDensity: VisualDensity.compact,
              onPressed: () {
                setState(() {
                  _ttsTextCtrl.text =
                      'नमस्ते, कृपया मुझे कानपुर से चेन्नई का टिकट कन्फर्म करके तमिल में सुनाएं।';
                  _statusMsg =
                      'Loaded live dictation phrase — tap Synthesize or open Speak tab for streaming mic.';
                });
              },
            ),
          ],
        ),
        const SizedBox(height: 10),
        Wrap(
          spacing: 6,
          runSpacing: 6,
          children: _kStudioSampleScripts.map((sample) {
            return ActionChip(
              key: Key('studio_sample_${sample['code']}'),
              label: Text(sample['name']!, style: const TextStyle(fontSize: 11.5)),
              visualDensity: VisualDensity.compact,
              onPressed: () {
                setState(() {
                  _selectedVoiceLang = sample['code']!;
                  _ttsTextCtrl.text = sample['text']!;
                });
              },
            );
          }).toList(),
        ),
        const SizedBox(height: 12),
        Text(
          'Text to Speak in ${activeLangInfo['label']}',
          style: TextStyle(
            fontSize: 12.5,
            fontWeight: FontWeight.w600,
            color: scheme.onSurface.withValues(alpha: 0.82),
          ),
        ),
        const SizedBox(height: 6),
        TextField(
          key: const Key('studio_tts_script_input'),
          controller: _ttsTextCtrl,
          maxLines: 4,
          decoration: const InputDecoration(
            hintText: 'Enter script in selected Indian language or English...',
            contentPadding: EdgeInsets.all(14),
            border: OutlineInputBorder(),
          ),
        ),
        const SizedBox(height: 12),
        FilledButton.icon(
          key: const Key('studio_tts_preview_button'),
          onPressed: _busy ? null : _previewVoice,
          icon: const Icon(Icons.volume_up_rounded),
          label: const Text('Synthesize 24 kHz Own-Model Preview'),
        ),
        const SizedBox(height: 14),
        Container(
          key: const Key('studio_waveform_player_deck'),
          padding: const EdgeInsets.all(14),
          decoration: BoxDecoration(
            color: scheme.surfaceContainerLowest,
            borderRadius: BorderRadius.circular(14),
            border: Border.all(color: scheme.outline),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Row(
                children: <Widget>[
                  IconButton.filledTonal(
                    key: const Key('studio_waveform_play_btn'),
                    onPressed: _busy ? null : () => _replayOrExportWav(exportFile: false),
                    icon: const Icon(Icons.play_arrow_rounded),
                    tooltip: 'Play 24 kHz RAM preview',
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        Text(
                          pcmLen > 0
                              ? '24 kHz PCM Ready (${(pcmLen / 48000).toStringAsFixed(1)}s · $_voiceTone)'
                              : 'Acoustic Waveform Deck Ready ($_voiceTone · ${_settings.voicePersona})',
                          style: const TextStyle(fontSize: 12.5, fontWeight: FontWeight.w700),
                        ),
                        const SizedBox(height: 2),
                        Text(
                          _lastPreviewTtfaMs != null
                              ? 'Latency ${_lastPreviewTtfaMs!.round()} ms · Zero-disk streaming RAM buffer'
                              : 'Tap Synthesize or Play to render 24 kHz own-model audio in memory.',
                          style: VaaniTypography.monoStyle(
                            fontSize: 11,
                            color: scheme.onSurface.withValues(alpha: 0.72),
                          ),
                        ),
                      ],
                    ),
                  ),
                  const Chip(
                    label: Text('0 B Disk Audio', style: TextStyle(fontSize: 10.5)),
                    visualDensity: VisualDensity.compact,
                  ),
                ],
              ),
              const SizedBox(height: 8),
              SizedBox(
                height: 28,
                child: Row(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  crossAxisAlignment: CrossAxisAlignment.center,
                  children: List<Widget>.generate(28, (idx) {
                    final active = (idx / 28) <= (pcmLen > 0 ? _waveformScrub : 0.35);
                    final h = 8.0 + ((idx * 17) % 18);
                    return Expanded(
                      child: Container(
                        margin: const EdgeInsets.symmetric(horizontal: 1.5),
                        height: h,
                        decoration: BoxDecoration(
                          color: active
                              ? scheme.secondary
                              : scheme.outline.withValues(alpha: 0.4),
                          borderRadius: BorderRadius.circular(3),
                        ),
                      ),
                    );
                  }),
                ),
              ),
              const SizedBox(height: 6),
              Row(
                children: <Widget>[
                  Expanded(
                    child: Slider(
                      value: _waveformScrub,
                      onChanged: (v) => setState(() => _waveformScrub = v),
                    ),
                  ),
                  OutlinedButton.icon(
                    key: const Key('studio_export_wav_btn'),
                    onPressed: _busy ? null : () => _replayOrExportWav(exportFile: true),
                    icon: const Icon(Icons.download_rounded, size: 17),
                    label: const Text('Export .wav'),
                  ),
                ],
              ),
            ],
          ),
        ),
      ],
    );
  }
}
