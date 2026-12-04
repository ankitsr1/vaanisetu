import 'dart:async';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../audio/web_audio_bridge.dart';
import '../models/s2s_models.dart';
import '../network/platform_studio_client.dart';
import '../storage/app_settings.dart';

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
  final TextEditingController _ttsTextCtrl = TextEditingController(
    text: 'नमस्ते, VaaniSetu अपनी खुद की स्पीच और डॉक्यूमेंट AI तकनीक पर चलता है।',
  );
  final TextEditingController _translateCtrl = TextEditingController(
    text: 'Your UPI mandate and OPD token are confirmed for tomorrow.',
  );

  String _selectedMode = 'translate';
  String _translatedOut = '';
  double _pace = 1.0;
  bool _busy = false;
  String? _statusMsg;
  Map<String, dynamic>? _registrySnap;

  @override
  void initState() {
    super.initState();
    _tabCtrl = TabController(length: 3, vsync: this);
    _audioBridge = widget.audioBridge ?? createWebAudioBridge();
    _pace = widget.settingsStore.value.pace;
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
  }

  Future<void> _previewVoice() async {
    final text = _ttsTextCtrl.text.trim();
    if (text.isEmpty) return;
    if (!_settings.hasConfiguredBackend) {
      setState(() => _statusMsg = 'Connect live backend in Settings for neural 24 kHz TTS preview.');
      return;
    }
    _audioBridge.unlockPlayback();
    setState(() {
      _busy = true;
      _statusMsg = null;
    });
    try {
      final wavBytes = await PlatformStudioClient.previewTtsAudio(
        _settings.backendWsUrl,
        text: text,
        targetLang: widget.targetMatch.language.code,
        voicePersona: _settings.voicePersona,
        pace: _pace,
        apiKey: _settings.apiKey,
      );
      // Strip 44-byte WAV header before feeding raw PCM16 to WebAudioBridge
      final pcmBytes = wavBytes.length > 44
          ? Uint8List.sublistView(wavBytes, 44)
          : wavBytes;
      await _audioBridge.playPcm16(pcmBytes, sampleRateHz: 24000);
      if (mounted) {
        setState(
          () => _statusMsg =
              'Played ${pcmBytes.length ~/ 1024} KB 24 kHz audio using persona ${_settings.voicePersona}.',
        );
      }
    } catch (e) {
      if (mounted) setState(() => _statusMsg = 'Preview error: $e');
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
      if (mounted) setState(() => _statusMsg = 'Translate error: $e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final models = (_registrySnap?['models'] as List<dynamic>?) ?? const <dynamic>[];

    return Scaffold(
      appBar: AppBar(
        automaticallyImplyLeading: false,
        title: const Text('Content Studio & Own-Model Playground'),
        bottom: TabBar(
          controller: _tabCtrl,
          labelColor: Colors.white,
          unselectedLabelColor: Colors.white70,
          indicatorColor: scheme.secondary,
          tabs: const <Widget>[
            Tab(text: 'Voices & TTS'),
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
                  onPressed: () => setState(() => _statusMsg = null),
                  child: const Text('Dismiss'),
                ),
              ],
            ),
          Expanded(
            child: TabBarView(
              controller: _tabCtrl,
              children: <Widget>[
                // Tab 1: Voice Persona Library & Synthesis Preview
                ListView(
                  key: const Key('studio_voices_tab'),
                  padding: const EdgeInsets.all(16),
                  children: <Widget>[
                    const Text(
                      'Select Neural Voice Persona & Preview Speed',
                      style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700),
                    ),
                    const SizedBox(height: 10),
                    Wrap(
                      spacing: 8,
                      runSpacing: 8,
                      children: _kPersonas.map((p) {
                        final id = p['id'].toString();
                        final selected = _settings.voicePersona == id;
                        return ChoiceChip(
                          key: Key('studio_persona_$id'),
                          label: Text('${p['name']} · ${p['style']}'),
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
                    Row(
                      children: <Widget>[
                        Text('Pace: ${_pace.toStringAsFixed(2)}x'),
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
                    TextField(
                      controller: _ttsTextCtrl,
                      maxLines: 3,
                      decoration: InputDecoration(
                        labelText: 'Text to Speak in ${widget.targetMatch.language.name}',
                        border: const OutlineInputBorder(),
                      ),
                    ),
                    const SizedBox(height: 10),
                    FilledButton.icon(
                      key: const Key('studio_tts_preview_button'),
                      onPressed: _busy ? null : _previewVoice,
                      icon: const Icon(Icons.volume_up_rounded),
                      label: const Text('Synthesize 24 kHz Own-Model Preview'),
                    ),
                  ],
                ),

                // Tab 2: Text Translate / Translit / CodeMix
                ListView(
                  key: const Key('studio_translate_tab'),
                  padding: const EdgeInsets.all(16),
                  children: <Widget>[
                    SegmentedButton<String>(
                      segments: const <ButtonSegment<String>>[
                        ButtonSegment<String>(value: 'translate', label: Text('Translate')),
                        ButtonSegment<String>(value: 'translit', label: Text('Transliterate')),
                        ButtonSegment<String>(value: 'codemix', label: Text('CodeMix')),
                      ],
                      selected: <String>{_selectedMode},
                      onSelectionChanged: (sel) => setState(() => _selectedMode = sel.first),
                    ),
                    const SizedBox(height: 12),
                    TextField(
                      controller: _translateCtrl,
                      maxLines: 3,
                      decoration: const InputDecoration(
                        labelText: 'Source Text',
                        border: OutlineInputBorder(),
                      ),
                    ),
                    const SizedBox(height: 10),
                    FilledButton.icon(
                      key: const Key('studio_run_translate_button'),
                      onPressed: _busy ? null : _runTranslate,
                      icon: const Icon(Icons.translate_rounded),
                      label: Text('Run to ${widget.targetMatch.language.nativeName}'),
                    ),
                    if (_translatedOut.isNotEmpty) ...<Widget>[
                      const SizedBox(height: 12),
                      Card(
                        child: Padding(
                          padding: const EdgeInsets.all(14),
                          child: SelectableText(
                            _translatedOut,
                            style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w600),
                          ),
                        ),
                      ),
                    ],
                  ],
                ),

                // Tab 3: Own-Model Playground & Registry
                ListView(
                  key: const Key('studio_playground_tab'),
                  padding: const EdgeInsets.all(16),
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
                                  'third_party_ai_proxies: ${_registrySnap!['third_party_ai_proxies']}',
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
                    const SizedBox(height: 8),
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
              ],
            ),
          ),
        ],
      ),
    );
  }
}
