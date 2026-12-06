import 'dart:async';
import 'dart:convert';

import 'package:flutter/services.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';

import '../audio/audio_pipeline.dart';
import '../audio/web_audio_bridge.dart';
import '../models/s2s_models.dart';
import '../network/platform_studio_client.dart';
import '../network/s2s_ws_client.dart';
import '../network/ws_channel_transport.dart';
import '../storage/app_settings.dart';

/// Opens the native QR Group Bridge Room sheet on Mobile & Tablet.
Future<void> showBridgeRoomSheet(
  BuildContext context, {
  required HometownMatch targetMatch,
  required AppSettingsStore settingsStore,
  http.Client? httpClient,
  S2STransport Function(Uri uri)? wsTransportFactory,
  WebAudioBridge? audioBridge,
}) {
  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    useSafeArea: true,
    builder: (ctx) => Padding(
      padding: EdgeInsets.only(bottom: MediaQuery.viewInsetsOf(ctx).bottom),
      child: BridgeRoomSheet(
        targetMatch: targetMatch,
        settingsStore: settingsStore,
        httpClient: httpClient,
        wsTransportFactory: wsTransportFactory,
        audioBridge: audioBridge,
      ),
    ),
  );
}

class BridgeRoomSheet extends StatefulWidget {
  const BridgeRoomSheet({
    super.key,
    required this.targetMatch,
    required this.settingsStore,
    this.httpClient,
    this.wsTransportFactory,
    this.audioBridge,
  });

  final HometownMatch targetMatch;
  final AppSettingsStore settingsStore;
  final http.Client? httpClient;
  final S2STransport Function(Uri uri)? wsTransportFactory;
  final WebAudioBridge? audioBridge;

  @override
  State<BridgeRoomSheet> createState() => _BridgeRoomSheetState();
}

class _BridgeRoomSheetState extends State<BridgeRoomSheet> {
  final TextEditingController _nameCtrl = TextEditingController(text: 'Host');
  final TextEditingController _titleCtrl = TextEditingController(text: 'OPD Helpdesk');
  final TextEditingController _codeCtrl = TextEditingController();
  final TextEditingController _msgCtrl = TextEditingController();

  late final WebAudioBridge _audioBridge = widget.audioBridge ?? createWebAudioBridge();
  late final ProgressiveAudioPlayer _player = ProgressiveAudioPlayer(bridge: _audioBridge);

  S2STransport? _transport;
  StreamSubscription<dynamic>? _sub;
  String? _activeRoomCode;
  String? _activeTitle;
  int _seatCount = 1;
  bool _connected = false;
  bool _busy = false;
  String _statusMsg = 'Create a multi-speaker room or join with a 6-char VS-XXXX code.';
  final List<String> _participants = <String>[];
  final List<({String speaker, String src, String tx})> _turns =
      <({String speaker, String src, String tx})>[];

  @override
  void dispose() {
    unawaited(_sub?.cancel());
    unawaited(_transport?.close());
    _nameCtrl.dispose();
    _titleCtrl.dispose();
    _codeCtrl.dispose();
    _msgCtrl.dispose();
    if (widget.audioBridge == null) {
      unawaited(_audioBridge.dispose());
    }
    super.dispose();
  }

  Future<void> _createRoom() async {
    setState(() => _busy = true);
    final settings = widget.settingsStore.value;
    String code = 'VS-OPD4';
    String title = _titleCtrl.text.trim().isEmpty ? 'OPD Helpdesk' : _titleCtrl.text.trim();
    if (settings.hasConfiguredBackend && !settings.offlinePrivacyOnly) {
      try {
        final created = await PlatformStudioClient.createBridgeRoom(
          settings.backendWsUrl,
          hostName: _nameCtrl.text,
          hostLang: widget.targetMatch.language.code,
          hometown: widget.targetMatch.hometown?.city ?? '',
          title: title,
          apiKey: settings.apiKey,
          client: widget.httpClient,
        );
        code = (created['room_code'] ?? code).toString();
        title = (created['title'] ?? title).toString();
      } catch (err) {
        if (mounted) {
          setState(() {
            _statusMsg = 'Created offline preview room (${err.toString().split('\n').first})';
          });
        }
      }
    }
    if (!mounted) return;
    _codeCtrl.text = code;
    setState(() {
      _activeRoomCode = code;
      _activeTitle = title;
      _seatCount = 1;
      _busy = false;
      _statusMsg = 'Room $code ready · Share link or tap Join Room below · 0 B Disk';
    });
    if (settings.hasConfiguredBackend && !settings.offlinePrivacyOnly) {
      await _joinRoom(code);
    }
  }

  Future<void> _joinRoom([String? explicitCode]) async {
    final code = (explicitCode ?? _codeCtrl.text).trim().toUpperCase();
    if (code.isEmpty) return;
    setState(() => _busy = true);
    final settings = widget.settingsStore.value;
    final name = _nameCtrl.text.trim().isEmpty ? 'Guest' : _nameCtrl.text.trim();

    if (settings.hasConfiguredBackend && !settings.offlinePrivacyOnly) {
      try {
        final snap = await PlatformStudioClient.getBridgeRoom(
          settings.backendWsUrl,
          code,
          apiKey: settings.apiKey,
          client: widget.httpClient,
        );
        final list = (snap['participants'] as List<dynamic>?) ?? const <dynamic>[];
        if (mounted) {
          setState(() {
            _activeRoomCode = (snap['room_code'] ?? code).toString();
            _activeTitle = (snap['title'] ?? 'Bridge Room').toString();
            _seatCount = (snap['seat_count'] as num?)?.toInt() ?? list.length;
            _participants
              ..clear()
              ..addAll(list.whereType<Map<dynamic, dynamic>>().map((p) => '${p['name']} (${p['lang']})'));
          });
        }
      } catch (_) {
        // Proceed cleanly to WebSocket handshake or offline simulation
      }
    }

    final baseHttp = S2SWebSocketClient.normalizeHttpBaseUri(settings.backendWsUrl);
    if (baseHttp != null && (settings.hasConfiguredBackend || widget.wsTransportFactory != null)) {
      try {
        final wsScheme = baseHttp.scheme == 'https' ? 'wss' : 'ws';
        final wsUri = baseHttp.replace(
          scheme: wsScheme,
          path: '/api/v1/rooms/$code/ws',
          queryParameters: <String, String>{
            'name': name,
            'lang': widget.targetMatch.language.code,
            if (widget.targetMatch.hometown?.city.isNotEmpty ?? false)
              'hometown': widget.targetMatch.hometown!.city,
          },
        );
        await _sub?.cancel();
        await _transport?.close();
        final transport = widget.wsTransportFactory != null
            ? widget.wsTransportFactory!(wsUri)
            : WebSocketChannelTransport.connect(wsUri);
        _transport = transport;
        _sub = transport.incomingMessages.listen((raw) {
          if (raw is! String || !mounted) return;
          final msg = jsonDecode(raw) as Map<String, dynamic>;
          final kind = (msg['type'] ?? '').toString();
          if (kind == 'room_ready' || kind == 'room_state') {
            final pList = (msg['participants'] as List<dynamic>?) ?? const <dynamic>[];
            setState(() {
              _connected = true;
              _activeRoomCode = (msg['room_code'] ?? code).toString();
              _seatCount = (msg['seat_count'] as num?)?.toInt() ?? pList.length;
              _participants
                ..clear()
                ..addAll(
                  pList.whereType<Map<dynamic, dynamic>>().map((p) => '${p['name']} (${p['lang']})'),
                );
            });
          } else if (kind == 'room_turn') {
            final wavB64 = (msg['audio_wav_b64'] ?? '').toString();
            if (wavB64.isNotEmpty) {
              _player.unlock();
              _player.enqueueWav(base64Decode(wavB64));
            }
            setState(() {
              _turns.insert(0, (
                speaker: (msg['speaker_name'] ?? 'Speaker').toString(),
                src: (msg['src_text'] ?? '').toString(),
                tx: (msg['translated_text'] ?? '').toString(),
              ));
            });
          }
        });
        if (mounted) {
          setState(() {
            _connected = true;
            _activeRoomCode = code;
            _busy = false;
            _statusMsg = 'Joined room $code · 0 B Disk';
          });
        }
        return;
      } catch (_) {
        // Offline preview fallback below
      }
    }

    if (!mounted) return;
    setState(() {
      _connected = true;
      _activeRoomCode = code;
      _activeTitle ??= 'Interactive Bridge Preview';
      _participants
        ..clear()
        ..add('$name (${widget.targetMatch.language.code})');
      _busy = false;
      _statusMsg = 'Preview room $code active · 0 B Disk';
    });
  }

  void _sendTurn() {
    final txt = _msgCtrl.text.trim();
    if (txt.isEmpty) return;
    _msgCtrl.clear();
    if (_transport != null) {
      _transport!.sendText(
        jsonEncode(<String, dynamic>{
          'type': 'text',
          'text': txt,
          'src_lang': 'auto',
          'speak': true,
        }),
      );
    } else {
      setState(() {
        _turns.insert(0, (
          speaker: _nameCtrl.text.trim().isEmpty ? 'You' : _nameCtrl.text.trim(),
          src: txt,
          tx: '[${widget.targetMatch.language.nativeName}] $txt',
        ));
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final roomUrl = _activeRoomCode != null
        ? 'https://vaanisetu.pages.dev/products/speech-to-speech?room=$_activeRoomCode'
        : '';

    return SingleChildScrollView(
      padding: const EdgeInsets.fromLTRB(16, 12, 16, 20),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Row(
            children: <Widget>[
              Icon(Icons.qr_code_2_rounded, color: scheme.secondary),
              const SizedBox(width: 8),
              const Expanded(
                child: Text(
                  'Group Bridge Room (QR)',
                  style: TextStyle(fontSize: 17, fontWeight: FontWeight.w800),
                ),
              ),
              Chip(
                label: const Text('0 B · DPDP Safe', style: TextStyle(fontSize: 11)),
                backgroundColor: scheme.tertiary.withValues(alpha: 0.12),
              ),
              IconButton(
                onPressed: () => Navigator.of(context).pop(),
                icon: const Icon(Icons.close_rounded),
              ),
            ],
          ),
          Text(_statusMsg, style: Theme.of(context).textTheme.bodySmall),
          const SizedBox(height: 12),
          Row(
            children: <Widget>[
              Expanded(
                child: TextField(
                  controller: _nameCtrl,
                  decoration: const InputDecoration(
                    labelText: 'Your Name',
                    border: OutlineInputBorder(),
                    isDense: true,
                  ),
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: TextField(
                  controller: _titleCtrl,
                  decoration: const InputDecoration(
                    labelText: 'Room Title',
                    border: OutlineInputBorder(),
                    isDense: true,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 10),
          FilledButton.icon(
            key: const Key('bridge_create_room_btn'),
            style: FilledButton.styleFrom(backgroundColor: scheme.secondary),
            onPressed: _busy ? null : () => unawaited(_createRoom()),
            icon: const Icon(Icons.add_circle_outline_rounded, size: 18),
            label: const Text('Create Live Bridge Room'),
          ),
          const SizedBox(height: 10),
          Row(
            children: <Widget>[
              Expanded(
                child: TextField(
                  key: const Key('bridge_join_code_input'),
                  controller: _codeCtrl,
                  textCapitalization: TextCapitalization.characters,
                  decoration: const InputDecoration(
                    labelText: 'Join Code (e.g. VS-OPD4)',
                    border: OutlineInputBorder(),
                    isDense: true,
                  ),
                ),
              ),
              const SizedBox(width: 8),
              OutlinedButton(
                key: const Key('bridge_join_room_btn'),
                onPressed: _busy ? null : () => unawaited(_joinRoom()),
                child: const Text('Join Room'),
              ),
            ],
          ),
          if (_activeRoomCode != null) ...<Widget>[
            const SizedBox(height: 12),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Row(
                      children: <Widget>[
                        Expanded(
                          child: Text(
                            'Room: $_activeRoomCode · ${_activeTitle ?? 'Bridge'} ($_seatCount/8)',
                            style: const TextStyle(fontWeight: FontWeight.w800),
                          ),
                        ),
                        TextButton.icon(
                          onPressed: () {
                            unawaited(Clipboard.setData(ClipboardData(text: roomUrl)));
                            ScaffoldMessenger.of(context).showSnackBar(
                              const SnackBar(content: Text('Bridge invite link copied.')),
                            );
                          },
                          icon: const Icon(Icons.copy_rounded, size: 15),
                          label: const Text('Copy Link'),
                        ),
                      ],
                    ),
                    if (_participants.isNotEmpty)
                      Wrap(
                        spacing: 6,
                        children: _participants
                            .map((p) => Chip(label: Text(p, style: const TextStyle(fontSize: 11))))
                            .toList(growable: false),
                      ),
                    if (_connected) ...<Widget>[
                      const SizedBox(height: 8),
                      Row(
                        children: <Widget>[
                          Expanded(
                            child: TextField(
                              controller: _msgCtrl,
                              decoration: const InputDecoration(
                                hintText: 'Type message to broadcast in room...',
                                border: OutlineInputBorder(),
                                isDense: true,
                              ),
                              onSubmitted: (_) => _sendTurn(),
                            ),
                          ),
                          const SizedBox(width: 8),
                          IconButton.filled(
                            key: const Key('bridge_send_turn_btn'),
                            onPressed: _sendTurn,
                            icon: const Icon(Icons.send_rounded),
                          ),
                        ],
                      ),
                    ],
                    if (_turns.isNotEmpty) ...<Widget>[
                      const SizedBox(height: 8),
                      for (final t in _turns.take(4))
                        Padding(
                          padding: const EdgeInsets.only(bottom: 4),
                          child: Text(
                            '${t.speaker}: ${t.tx} (${t.src})',
                            style: const TextStyle(fontSize: 12.5),
                          ),
                        ),
                    ],
                  ],
                ),
              ),
            ),
          ],
        ],
      ),
    );
  }
}
