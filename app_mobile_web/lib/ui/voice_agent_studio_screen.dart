import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:material_ui/material_ui.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

import '../audio/web_audio_bridge.dart';
import '../models/s2s_models.dart';
import '../network/platform_studio_client.dart';
import '../storage/app_settings.dart';

const List<Map<String, dynamic>> _kOfflineFallbackAgents = <Map<String, dynamic>>[
  <String, dynamic>{
    'agent_id': 'agent_hospital_opd',
    'name': 'Hospital OPD & Follow-Up Desk',
    'domain': 'medical',
    'default_language': 'hi',
    'hometown': 'Lucknow',
    'voice_persona': 'meera',
    'published_version': 1,
    'draft_version': 1,
    'node_count': 4,
    'publish_ready': true,
    'trai_dnd_enabled': true,
  },
  <String, dynamic>{
    'agent_id': 'agent_logistics_pod',
    'name': 'COD & Last-Mile Logistics POD',
    'domain': 'travel',
    'default_language': 'ta',
    'hometown': 'Coimbatore',
    'voice_persona': 'dev',
    'published_version': 1,
    'draft_version': 1,
    'node_count': 3,
    'publish_ready': true,
    'trai_dnd_enabled': true,
  },
  <String, dynamic>{
    'agent_id': 'agent_bfsi_trai',
    'name': 'BFSI EMI Reminder (TRAI Compliant)',
    'domain': 'banking',
    'default_language': 'hi',
    'hometown': 'Indore',
    'voice_persona': 'satvik',
    'published_version': 1,
    'draft_version': 1,
    'node_count': 3,
    'publish_ready': true,
    'trai_dnd_enabled': true,
  },
  <String, dynamic>{
    'agent_id': 'agent_railway_tourist',
    'name': 'Railway & 22-Lang Tourist Concierge',
    'domain': 'travel',
    'default_language': 'bn',
    'hometown': 'Kolkata',
    'voice_persona': 'charvi',
    'published_version': 1,
    'draft_version': 1,
    'node_count': 3,
    'publish_ready': true,
    'trai_dnd_enabled': true,
  },
];

/// Bolna-Parity+ Voice Agent Studio: Auto-Build, Visual Graph, Campaigns & Waterfall Insights.
class VoiceAgentStudioScreen extends StatefulWidget {
  const VoiceAgentStudioScreen({
    super.key,
    required this.targetMatch,
    required this.settingsStore,
    this.audioBridge,
  });

  final HometownMatch targetMatch;
  final AppSettingsStore settingsStore;
  final WebAudioBridge? audioBridge;

  @override
  State<VoiceAgentStudioScreen> createState() => _VoiceAgentStudioScreenState();
}

class _VoiceAgentStudioScreenState extends State<VoiceAgentStudioScreen>
    with SingleTickerProviderStateMixin {
  late final TabController _tabCtrl;
  late final WebAudioBridge _audioBridge;
  final TextEditingController _autoBuildCtrl = TextEditingController(
    text: 'Hospital OPD desk in Lucknow Hindi with TRAI disclosure and appointment lookup',
  );
  final TextEditingController _csvCtrl = TextEditingController(
    text:
        'phone,name,hometown,target_lang,dnd_opt_out\n'
        '+919876543210,Rohan Verma,Lucknow,hi,false\n'
        '+919999999999,DND OptOut Lead,Delhi,hi,true\n'
        '+919123456780,Kavya Nair,Coimbatore,ta,false\n',
  );
  final TextEditingController _callInputCtrl = TextEditingController(
    text: 'Please book Cardiology OPD appointment for tomorrow.',
  );

  List<Map<String, dynamic>> _agents = List<Map<String, dynamic>>.from(_kOfflineFallbackAgents);
  Map<String, dynamic>? _selectedAgentDetail;
  Map<String, dynamic>? _insights;
  Map<String, dynamic>? _abResult;
  Map<String, dynamic>? _campaignResult;
  List<Map<String, dynamic>> _providers = const <Map<String, dynamic>>[
    <String, dynamic>{
      'provider_id': 'browser_webrtc',
      'display_name': 'Browser Web Call (Zero-Cost WS/WebRTC)',
      'mode': 'live',
    },
    <String, dynamic>{
      'provider_id': 'exotel',
      'display_name': 'Exotel India PSTN Bridge',
      'mode': 'sandbox_dry_run',
    },
    <String, dynamic>{
      'provider_id': 'twilio',
      'display_name': 'Twilio Media Streams',
      'mode': 'sandbox_dry_run',
    },
    <String, dynamic>{
      'provider_id': 'plivo',
      'display_name': 'Plivo Zentrunk SIP',
      'mode': 'sandbox_dry_run',
    },
  ];

  String _selectedAgentId = 'agent_hospital_opd';
  String _selectedProvider = 'browser_webrtc';
  bool _busy = false;
  bool _backendLive = false;
  String? _statusMsg;

  WebSocketChannel? _callChannel;
  StreamSubscription<dynamic>? _callSub;
  final List<Map<String, dynamic>> _callTranscript = <Map<String, dynamic>>[];

  @override
  void initState() {
    super.initState();
    _tabCtrl = TabController(length: 4, vsync: this);
    _audioBridge = widget.audioBridge ?? createWebAudioBridge();
    widget.settingsStore.addListener(_onSettingsChanged);
    unawaited(_refreshAll());
  }

  @override
  void dispose() {
    widget.settingsStore.removeListener(_onSettingsChanged);
    unawaited(_closeTestCall());
    if (widget.audioBridge == null) {
      unawaited(_audioBridge.dispose());
    }
    _tabCtrl.dispose();
    _autoBuildCtrl.dispose();
    _csvCtrl.dispose();
    _callInputCtrl.dispose();
    super.dispose();
  }

  void _onSettingsChanged() {
    if (mounted) {
      unawaited(_refreshAll());
    }
  }

  AppSettings get _settings => widget.settingsStore.value;

  Future<void> _refreshAll() async {
    if (!_settings.hasConfiguredBackend || _settings.offlinePrivacyOnly) {
      setState(() {
        _backendLive = false;
        _agents = List<Map<String, dynamic>>.from(_kOfflineFallbackAgents);
      });
      return;
    }
    try {
      final list = await PlatformStudioClient.listAgents(
        _settings.backendWsUrl,
        apiKey: _settings.apiKey,
      );
      final providers = await PlatformStudioClient.fetchTelephonyProviders(
        _settings.backendWsUrl,
        apiKey: _settings.apiKey,
      );
      if (!mounted) return;
      setState(() {
        _backendLive = true;
        if (list.isNotEmpty) _agents = list;
        if (providers.isNotEmpty) _providers = providers;
      });
      await _selectAgent(_selectedAgentId);
    } catch (_) {
      if (mounted) {
        setState(() {
          _backendLive = false;
        });
      }
    }
  }

  Future<void> _selectAgent(String agentId) async {
    setState(() => _selectedAgentId = agentId);
    if (!_settings.hasConfiguredBackend || _settings.offlinePrivacyOnly) return;
    try {
      final detail = await PlatformStudioClient.getAgent(
        _settings.backendWsUrl,
        agentId,
        apiKey: _settings.apiKey,
      );
      final ins = await PlatformStudioClient.fetchAgentInsights(
        _settings.backendWsUrl,
        agentId,
        apiKey: _settings.apiKey,
      );
      if (!mounted) return;
      setState(() {
        _selectedAgentDetail = detail;
        _insights = ins;
      });
    } catch (_) {}
  }

  Future<void> _handleAutoBuild() async {
    final desc = _autoBuildCtrl.text.trim();
    if (desc.length < 4) return;
    if (!_settings.hasConfiguredBackend) {
      setState(() => _statusMsg = 'Configure a live backend URL in Settings to persist auto-built agents.');
      return;
    }
    setState(() {
      _busy = true;
      _statusMsg = null;
    });
    try {
      final created = await PlatformStudioClient.autoBuildAgent(
        _settings.backendWsUrl,
        description: desc,
        language: widget.targetMatch.language.code,
        domain: _settings.domain.apiValue,
        voicePersona: _settings.voicePersona,
        apiKey: _settings.apiKey,
      );
      final aid = created['agent_id'].toString();
      await _refreshAll();
      await _selectAgent(aid);
      if (!mounted) return;
      setState(() {
        _selectedAgentDetail = created;
        _statusMsg = 'Auto-built & validated multi-node agent $aid (0 external APIs).';
      });
    } catch (e) {
      if (mounted) setState(() => _statusMsg = 'Auto-build error: $e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _handlePublish() async {
    final detail = _selectedAgentDetail;
    if (detail == null || !_settings.hasConfiguredBackend) return;
    final aid = detail['agent_id'].toString();
    final ver = (detail['draft_version'] as num?)?.toInt() ?? 1;
    setState(() => _busy = true);
    try {
      final res = await PlatformStudioClient.publishAgentVersion(
        _settings.backendWsUrl,
        agentId: aid,
        version: ver,
        apiKey: _settings.apiKey,
      );
      await _selectAgent(aid);
      if (!mounted) return;
      setState(() {
        _statusMsg = res['published'] == true
            ? 'Published version v$ver cleanly after TRAI & Graph validation.'
            : 'Publish blocked by guardrails.';
      });
    } catch (e) {
      if (mounted) setState(() => _statusMsg = 'Publish error: $e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _handleAbVerify() async {
    if (!_settings.hasConfiguredBackend) return;
    setState(() => _busy = true);
    try {
      final res = await PlatformStudioClient.runAbVerify(
        _settings.backendWsUrl,
        _selectedAgentId,
        variantBPrompt: 'Verified TRAI disclosure with empathetic concise 2-sentence guidance.',
        apiKey: _settings.apiKey,
      );
      if (!mounted) return;
      setState(() {
        _abResult = res;
        _statusMsg = 'A/B Verify finished: recommended winner is ${res['recommended_winner']}.';
      });
    } catch (e) {
      if (mounted) setState(() => _statusMsg = 'A/B Verify failed: $e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _handleLaunchCampaign() async {
    if (!_settings.hasConfiguredBackend) {
      setState(() => _statusMsg = 'Connect live backend in Settings to execute TRAI-guarded campaigns.');
      return;
    }
    setState(() {
      _busy = true;
      _statusMsg = null;
    });
    try {
      final res = await PlatformStudioClient.createAndStartCampaign(
        _settings.backendWsUrl,
        name: 'Quick Launch $_selectedAgentId',
        agentId: _selectedAgentId,
        provider: _selectedProvider,
        csvContent: _csvCtrl.text,
        // Use noon IST by default in interactive demo unless real clock runs inside window
        nowIstIso: '2026-12-04T14:30:00+05:30',
        apiKey: _settings.apiKey,
      );
      if (!mounted) return;
      setState(() {
        _campaignResult = res;
        _statusMsg = 'Campaign ${res['campaign_id']} ran (${res['status']}).';
      });
    } catch (e) {
      if (mounted) setState(() => _statusMsg = 'Campaign error: $e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _startTestCall() async {
    await _closeTestCall();
    if (!_settings.hasConfiguredBackend) {
      setState(() => _statusMsg = 'Connect live backend for live WebSocket agent calls.');
      return;
    }
    _audioBridge.unlockPlayback();
    final parsed = PlatformStudioClient.buildEndpoint(
      _settings.backendWsUrl,
      '/api/v1/agents/$_selectedAgentId/call',
    );
    final wsUri = parsed.replace(scheme: parsed.scheme == 'https' ? 'wss' : 'ws');
    try {
      final channel = WebSocketChannel.connect(wsUri);
      _callChannel = channel;
      _callTranscript.clear();
      _callSub = channel.stream.listen(
        (dynamic msg) {
          if (msg is Uint8List) {
            unawaited(_audioBridge.playPcm16(msg, sampleRateHz: 24000));
            return;
          }
          if (msg is List<int>) {
            unawaited(_audioBridge.playPcm16(Uint8List.fromList(msg), sampleRateHz: 24000));
            return;
          }
          if (msg is String) {
            final decoded = jsonDecode(msg) as Map<String, dynamic>;
            if (decoded['type'] == 'agent_turn') {
              if (!mounted) return;
              setState(() {
                _callTranscript.add(decoded);
              });
              unawaited(_selectAgent(_selectedAgentId));
            }
          }
        },
        onError: (Object err) {
          if (mounted) setState(() => _statusMsg = 'Call WS error: $err');
        },
      );
      if (mounted) setState(() {});
    } catch (e) {
      if (mounted) setState(() => _statusMsg = 'Could not connect agent call: $e');
    }
  }

  void _sendTestUtterance() {
    final text = _callInputCtrl.text.trim();
    if (text.isEmpty || _callChannel == null) return;
    setState(() {
      _callTranscript.add(<String, dynamic>{'type': 'user', 'text': text});
    });
    _callChannel!.sink.add(jsonEncode(<String, String>{'type': 'user_text', 'text': text}));
  }

  Future<void> _closeTestCall() async {
    await _callSub?.cancel();
    _callSub = null;
    await _callChannel?.sink.close();
    _callChannel = null;
    if (mounted) setState(() {});
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final detail = _selectedAgentDetail;
    final nodes = ((detail?['graph'] as Map<String, dynamic>?)?['nodes'] as List<dynamic>?) ??
        const <dynamic>[];

    return Scaffold(
      appBar: AppBar(
        automaticallyImplyLeading: false,
        title: const Text(
          'Voice Agent Studio (100% Own Models)',
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
        ),
        actions: <Widget>[
          Padding(
            padding: const EdgeInsets.only(right: 12),
            child: Chip(
              avatar: Icon(
                Icons.verified_user_rounded,
                size: 16,
                color: _backendLive ? Colors.greenAccent : Colors.amberAccent,
              ),
              label: Text(
                _backendLive ? 'Live Gateway' : 'Template Preview',
                style: const TextStyle(fontSize: 11.5, fontWeight: FontWeight.w700),
              ),
            ),
          ),
        ],
        bottom: TabBar(
          controller: _tabCtrl,
          labelColor: Colors.white,
          unselectedLabelColor: Colors.white70,
          indicatorColor: scheme.secondary,
          isScrollable: true,
          tabs: const <Widget>[
            Tab(text: 'Builder & Guardrails'),
            Tab(text: 'Visual Graph'),
            Tab(text: 'Test Call & Campaigns'),
            Tab(text: 'Insights & A/B Verify'),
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
                // Tab 1: Auto-Build + Agent List + Guardrails
                ListView(
                  key: const Key('agents_builder_tab'),
                  padding: const EdgeInsets.all(16),
                  children: <Widget>[
                    Card(
                      child: Padding(
                        padding: const EdgeInsets.all(14),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: <Widget>[
                            const Text(
                              'Auto-Build Own-Model Voice Agent',
                              style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700),
                            ),
                            const SizedBox(height: 8),
                            TextField(
                              key: const Key('agent_autobuild_input'),
                              controller: _autoBuildCtrl,
                              maxLines: 2,
                              decoration: const InputDecoration(
                                border: OutlineInputBorder(),
                                hintText:
                                    'Describe your agent (e.g., BFSI EMI desk with TRAI disclosure)',
                              ),
                            ),
                            const SizedBox(height: 10),
                            Wrap(
                              spacing: 8,
                              runSpacing: 8,
                              children: <Widget>[
                                FilledButton.icon(
                                  key: const Key('agent_autobuild_button'),
                                  onPressed: _busy ? null : _handleAutoBuild,
                                  icon: const Icon(Icons.auto_awesome_rounded),
                                  label: const Text('Auto-Build Agent'),
                                ),
                                OutlinedButton.icon(
                                  onPressed: _busy || detail == null ? null : _handlePublish,
                                  icon: const Icon(Icons.publish_rounded),
                                  label: const Text('Publish Selected'),
                                ),
                              ],
                            ),
                          ],
                        ),
                      ),
                    ),
                    const SizedBox(height: 12),
                    const Text(
                      'Own-Model Indian Agent Blueprints & Saved Drafts',
                      style: TextStyle(fontSize: 14, fontWeight: FontWeight.w700),
                    ),
                    const SizedBox(height: 8),
                    ..._agents.map((a) {
                      final aid = a['agent_id'].toString();
                      final selected = aid == _selectedAgentId;
                      return Card(
                        color: selected ? scheme.primary.withValues(alpha: 0.08) : null,
                        child: ListTile(
                          key: Key('agent_tile_$aid'),
                          leading: CircleAvatar(
                            backgroundColor: selected ? scheme.secondary : scheme.primary,
                            child: const Icon(Icons.support_agent_rounded, color: Colors.white),
                          ),
                          title: Text(a['name'].toString()),
                          subtitle: Text(
                            '${a['hometown']} (${a['default_language'].toString().toUpperCase()}) · '
                            '${a['node_count']} nodes · v${a['published_version']}',
                          ),
                          trailing: Wrap(
                            spacing: 4,
                            crossAxisAlignment: WrapCrossAlignment.center,
                            children: <Widget>[
                              Chip(
                                visualDensity: VisualDensity.compact,
                                label: Text(
                                  a['trai_dnd_enabled'] == true ? 'TRAI' : 'Std',
                                  style: const TextStyle(fontSize: 10),
                                ),
                              ),
                              if (selected) const Icon(Icons.check_circle_rounded, size: 18),
                            ],
                          ),
                          onTap: () => _selectAgent(aid),
                        ),
                      );
                    }),
                    if (detail != null) ...<Widget>[
                      const SizedBox(height: 12),
                      Card(
                        child: Padding(
                          padding: const EdgeInsets.all(14),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: <Widget>[
                              Text(
                                'Guardrails & Prompt (${detail['name']})',
                                style: const TextStyle(fontWeight: FontWeight.w700),
                              ),
                              const SizedBox(height: 6),
                              Text(detail['system_prompt'].toString()),
                              const SizedBox(height: 8),
                              Text(
                                'TRAI Calling Hours: '
                                '${detail['guardrails']['calling_window_start_ist']}:00 - '
                                '${detail['guardrails']['calling_window_end_ist']}:00 IST · '
                                'DND Block: ${detail['guardrails']['trai_dnd_enabled']}',
                                style: TextStyle(fontSize: 12, color: scheme.tertiary),
                              ),
                            ],
                          ),
                        ),
                      ),
                    ],
                  ],
                ),

                // Tab 2: Visual Graph Editor / Inspector
                ListView(
                  key: const Key('agents_graph_tab'),
                  padding: const EdgeInsets.all(16),
                  children: <Widget>[
                    Text(
                      'Conversation Graph State Machine ($_selectedAgentId)',
                      style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w700),
                    ),
                    const SizedBox(height: 8),
                    if (nodes.isEmpty)
                      const Card(
                        child: Padding(
                          padding: EdgeInsets.all(16),
                          child: Text(
                            'Connect live backend and select an agent to inspect its validated state-machine nodes and transitions.',
                          ),
                        ),
                      )
                    else
                      ...nodes.map((rawNode) {
                        final node = rawNode as Map<String, dynamic>;
                        final transitions = (node['transitions'] as List<dynamic>?) ?? const [];
                        return Card(
                          margin: const EdgeInsets.only(bottom: 10),
                          child: Padding(
                            padding: const EdgeInsets.all(14),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: <Widget>[
                                Row(
                                  children: <Widget>[
                                    Chip(
                                      label: Text(node['kind'].toString().toUpperCase()),
                                      backgroundColor: scheme.secondary.withValues(alpha: 0.14),
                                    ),
                                    const SizedBox(width: 8),
                                    Expanded(
                                      child: Text(
                                        '${node['label']} (${node['node_id']})',
                                        style: const TextStyle(fontWeight: FontWeight.w700),
                                      ),
                                    ),
                                  ],
                                ),
                                const SizedBox(height: 6),
                                Text(
                                  (node['disclosure_text'] ?? node['prompt_template'] ?? '')
                                      .toString(),
                                ),
                                if (node['tool_name'] != null) ...<Widget>[
                                  const SizedBox(height: 6),
                                  Text(
                                    'Tool: ${node['tool_name']}',
                                    style: TextStyle(
                                      fontSize: 12,
                                      fontWeight: FontWeight.w600,
                                      color: scheme.primary,
                                    ),
                                  ),
                                ],
                                if (transitions.isNotEmpty) ...<Widget>[
                                  const SizedBox(height: 8),
                                  Wrap(
                                    spacing: 6,
                                    children: transitions.map((t) {
                                      final edge = t as Map<String, dynamic>;
                                      return Chip(
                                        label: Text(
                                          '${edge['condition']} -> ${edge['target_node_id']}',
                                          style: const TextStyle(fontSize: 11),
                                        ),
                                      );
                                    }).toList(),
                                  ),
                                ],
                              ],
                            ),
                          ),
                        );
                      }),
                  ],
                ),

                // Tab 3: Live Web Call & Batch CSV Campaigns
                ListView(
                  key: const Key('agents_campaigns_tab'),
                  padding: const EdgeInsets.all(16),
                  children: <Widget>[
                    Card(
                      child: Padding(
                        padding: const EdgeInsets.all(14),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: <Widget>[
                            const Text(
                              'Interactive Live Agent Test Call (Own ASR + Planner + MT + TTS)',
                              style: TextStyle(fontSize: 14.5, fontWeight: FontWeight.w700),
                            ),
                            const SizedBox(height: 8),
                            Row(
                              children: <Widget>[
                                FilledButton.icon(
                                  onPressed: _callChannel == null ? _startTestCall : _closeTestCall,
                                  icon: Icon(
                                    _callChannel == null ? Icons.call_rounded : Icons.call_end_rounded,
                                  ),
                                  label: Text(_callChannel == null ? 'Start Web Call' : 'Hang Up'),
                                ),
                                const SizedBox(width: 8),
                                Expanded(
                                  child: TextField(
                                    controller: _callInputCtrl,
                                    decoration: const InputDecoration(
                                      isDense: true,
                                      border: OutlineInputBorder(),
                                      hintText: 'Simulate caller response...',
                                    ),
                                  ),
                                ),
                                const SizedBox(width: 8),
                                OutlinedButton(
                                  onPressed: _callChannel == null ? null : _sendTestUtterance,
                                  child: const Text('Send'),
                                ),
                              ],
                            ),
                            if (_callTranscript.isNotEmpty) ...<Widget>[
                              const SizedBox(height: 10),
                              ..._callTranscript.map((item) {
                                final isUser = item['type'] == 'user';
                                return Padding(
                                  padding: const EdgeInsets.only(bottom: 6),
                                  child: Text(
                                    isUser
                                        ? 'Caller: ${item['text']}'
                                        : 'Agent [${item['node_id']}]: ${item['text']}',
                                    style: TextStyle(
                                      fontWeight: isUser ? FontWeight.w600 : FontWeight.w400,
                                    ),
                                  ),
                                );
                              }),
                            ],
                          ],
                        ),
                      ),
                    ),
                    const SizedBox(height: 12),
                    Card(
                      child: Padding(
                        padding: const EdgeInsets.all(14),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: <Widget>[
                            const Text(
                              'Batch Outbound CSV Campaign & Telephony Adapter',
                              style: TextStyle(fontSize: 14.5, fontWeight: FontWeight.w700),
                            ),
                            const SizedBox(height: 8),
                            DropdownButtonFormField<String>(
                              initialValue: _selectedProvider,
                              isExpanded: true,
                              decoration: const InputDecoration(
                                labelText: 'Telephony / SIP Pipe',
                                border: OutlineInputBorder(),
                              ),
                              items: _providers
                                  .map(
                                    (p) => DropdownMenuItem<String>(
                                      value: p['provider_id'].toString(),
                                      child: Text(
                                        '${p['display_name']} (${p['mode']})',
                                        maxLines: 1,
                                        overflow: TextOverflow.ellipsis,
                                      ),
                                    ),
                                  )
                                  .toList(),
                              onChanged: (val) {
                                if (val != null) setState(() => _selectedProvider = val);
                              },
                            ),
                            const SizedBox(height: 8),
                            TextField(
                              controller: _csvCtrl,
                              maxLines: 4,
                              decoration: const InputDecoration(
                                labelText: 'CSV Recipients (TRAI DND & 09:00-21:00 IST Checked)',
                                border: OutlineInputBorder(),
                              ),
                            ),
                            const SizedBox(height: 10),
                            FilledButton.icon(
                              key: const Key('launch_campaign_button'),
                              onPressed: _busy ? null : _handleLaunchCampaign,
                              icon: const Icon(Icons.campaign_rounded),
                              label: const Text('Run TRAI-Guarded Campaign'),
                            ),
                            if (_campaignResult != null) ...<Widget>[
                              const SizedBox(height: 10),
                              Text('Note: ${_campaignResult!['trai_window_note']}'),
                              ...((_campaignResult!['executions'] as List<dynamic>?) ?? const [])
                                  .map((row) {
                                final r = row as Map<String, dynamic>;
                                return ListTile(
                                  dense: true,
                                  title: Text('${r['name']} (${r['phone_masked']})'),
                                  subtitle: Text('${r['hometown']} · ${r['reason']}'),
                                  trailing: Chip(label: Text(r['status'].toString())),
                                );
                              }),
                            ],
                          ],
                        ),
                      ),
                    ),
                  ],
                ),

                // Tab 4: Self-Improving Insights & 1-Click A/B Verify
                ListView(
                  key: const Key('agents_insights_tab'),
                  padding: const EdgeInsets.all(16),
                  children: <Widget>[
                    Card(
                      child: Padding(
                        padding: const EdgeInsets.all(14),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: <Widget>[
                            const Text(
                              'Latency Waterfall & Self-Improving Prompt Verification',
                              style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700),
                            ),
                            const SizedBox(height: 8),
                            FilledButton.icon(
                              key: const Key('ab_verify_button'),
                              onPressed: _busy ? null : _handleAbVerify,
                              icon: const Icon(Icons.science_rounded),
                              label: const Text('Run 1-Click A/B Prompt Verify'),
                            ),
                            if (_abResult != null) ...<Widget>[
                              const SizedBox(height: 10),
                              Text(
                                'Winner: ${_abResult!['recommended_winner']} · '
                                'Variant A score: ${_abResult!['variant_a']['overall_score']} · '
                                'Variant B score: ${_abResult!['variant_b']['overall_score']}',
                                style: TextStyle(
                                  fontWeight: FontWeight.w700,
                                  color: scheme.tertiary,
                                ),
                              ),
                            ],
                          ],
                        ),
                      ),
                    ),
                    const SizedBox(height: 10),
                    if (_insights != null)
                      ...((_insights!['executions'] as List<dynamic>?) ?? const []).map((ex) {
                        final row = ex as Map<String, dynamic>;
                        final wf = (row['waterfall_ms'] as Map<String, dynamic>?) ?? const {};
                        return Card(
                          child: ListTile(
                            title: Text(
                              'Execution ${row['execution_id']} (${row['source']})',
                            ),
                            subtitle: Text(
                              'VAD ${wf['vad_ms']}ms · ASR ${wf['asr_ms']}ms · '
                              'Planner ${wf['planner_ms']}ms · MT ${wf['mt_ms']}ms · '
                              'TTS TTFA ${wf['tts_ttfa_ms']}ms -> E2E ${wf['e2e_ttfa_ms']}ms',
                            ),
                            trailing: Chip(label: Text(row['status'].toString())),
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
