import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math' as math;
import 'dart:typed_data';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:vaanisetu/audio/audio_pipeline.dart';
import 'package:vaanisetu/audio/web_audio_bridge.dart';
import 'package:vaanisetu/core/hometown_resolver.dart';
import 'package:vaanisetu/edge/edge_engine.dart';
import 'package:vaanisetu/edge/hardware_router.dart';
import 'package:vaanisetu/main.dart';
import 'package:vaanisetu/models/s2s_models.dart';
import 'package:vaanisetu/models/smart_frame_models.dart';
import 'package:vaanisetu/network/doc_file_bridge.dart';
import 'package:vaanisetu/network/doc_file_bridge_native.dart';
import 'package:vaanisetu/network/document_ai_client.dart';
import 'package:vaanisetu/network/os_share_bridge.dart';
import 'package:vaanisetu/network/os_share_bridge_native.dart';
import 'package:vaanisetu/network/platform_studio_client.dart';
import 'package:vaanisetu/network/s2s_ws_client.dart';
import 'package:vaanisetu/storage/app_settings.dart';
import 'package:vaanisetu/storage/pack_manager.dart';
import 'package:vaanisetu/storage/pack_storage_io_native.dart';
import 'package:vaanisetu/theme/app_theme.dart';
import 'package:vaanisetu/ui/bridge_room_sheet.dart';
import 'package:vaanisetu/ui/content_studio_screen.dart';
import 'package:vaanisetu/ui/document_ai_screen.dart';
import 'package:vaanisetu/ui/home_showcase_screen.dart';
import 'package:vaanisetu/ui/hometown_picker_screen.dart';
import 'package:vaanisetu/ui/pack_manager_screen.dart';
import 'package:vaanisetu/ui/settings_sheet.dart';
import 'package:vaanisetu/ui/smart_frame_screen.dart';
import 'package:vaanisetu/ui/translator_screen.dart';
import 'package:vaanisetu/ui/voice_agent_studio_screen.dart';
import 'package:vaanisetu/ui/widgets/acoustic_orb_3d.dart';
import 'package:vaanisetu/ui/widgets/vaanisetu_brand_logo.dart';

class _SpyWebAudioBridge implements WebAudioBridge {
  int unlockCalls = 0;
  int playCalls = 0;
  int? lastSampleRateHz;
  Uint8List? lastPcm;
  bool stopped = false;

  @override
  bool get isCapturing => false;

  @override
  bool get isSupported => true;

  @override
  void unlockPlayback() {
    unlockCalls += 1;
  }

  @override
  Future<void> playPcm16(Uint8List pcmBytes, {int sampleRateHz = 24000}) async {
    playCalls += 1;
    lastSampleRateHz = sampleRateHz;
    lastPcm = pcmBytes;
  }

  @override
  void stopPlayback() {
    stopped = true;
  }

  @override
  Future<void> startCapture({
    required void Function(Uint8List pcm16kFrame) onPcm16kFrame,
    required void Function(double rms) onAmplitude,
    void Function(String errorMessage)? onError,
  }) async {}

  @override
  Future<void> stopCapture() async {}

  @override
  Future<void> dispose() async {}
}

void main() {
  final hometownJson = File('assets/hometown_to_lang_india.json').readAsStringSync();
  final vectorsJson = File('assets/hardware_router_test_vectors.json').readAsStringSync();
  final manifestJson = File('assets/phase3_pack_manifest.json').readAsStringSync();
  final resolver = HometownResolver.fromJsonString(hometownJson);
  final bundledPacks = PackManagerService.parseManifestJson(manifestJson);

  test('1. Hometown & PIN lookup resolves 23 languages offline cleanly', () {
    expect(resolver.listLanguages().length, 23);
    expect(resolver.resolve('208001').language.code, 'hi');
    expect(resolver.resolve('625001').language.code, 'ta');
    expect(resolver.resolve('795001').language.code, 'mni');
    expect(resolver.resolve('Imphal').language.code, 'mni');
    expect(resolver.resolve('Maduraai').language.code, 'ta');
    expect(resolver.resolve('Srinagar').language.rtl, isTrue);
    expect(resolver.resolve('Urdu').language.textDirection, TextDirection.rtl);
    expect(resolver.resolve('hi').language.textDirection, TextDirection.ltr);
  });

  test('2. HardwareRouter matches all 16 canonical cross-language vectors', () {
    const router = HardwareRouter();
    final decoded = jsonDecode(vectorsJson) as Map<String, dynamic>;
    final vectors = decoded['vectors'] as List<dynamic>;
    expect(vectors.length, greaterThanOrEqualTo(15));

    for (final raw in vectors) {
      final vec = raw as Map<String, dynamic>;
      final telemetry = DeviceTelemetry.fromJson(vec['telemetry'] as Map<String, dynamic>);
      final decision = router.selectTier(telemetry);
      final exp = vec['expected'] as Map<String, dynamic>;

      expect(decision.tier.name, exp['tier'], reason: vec['name'] as String);
      expect(decision.asrBackend, exp['asr_backend'], reason: vec['name'] as String);
      expect(decision.ttsBackend, exp['tts_backend'], reason: vec['name'] as String);
      expect(decision.failoverActive, exp['failover_active'], reason: vec['name'] as String);
      expect(decision.edgeReady, exp['edge_ready'], reason: vec['name'] as String);
    }
  });

  test('3. PackManager verifies SHA-256, deletes corrupted downloads, honors Wi-Fi lock',
      () async {
    final io = InMemoryPackStorageIo();
    final payload = Uint8List.fromList(utf8.encode('valid-onnx-model-bytes-v1'));
    final sha = PackManagerService.computeSha256Hex(payload);
    final packUrl = Uri.parse(
      'https://huggingface.co/ankitsrhbtu/vaanisetu-edge-packs/resolve/main/test.tar',
    );
    io.remotePayloads[packUrl] = payload;

    final manager = PackManagerService(storageIo: io, wifiOnly: true);
    final goodPack = EdgePack(
      packId: 'tier2-midrange-ta',
      tier: 'MIDRANGE_EDGE',
      role: 'asr',
      languages: const <String>['ta'],
      minRamGb: 4.0,
      sizeBytes: payload.length,
      sha256: sha,
      license: 'MIT',
      attribution: 'AI4Bharat',
      downloadUrl: packUrl.toString(),
    );

    expect(
      () => manager.downloadAndVerifyPack(goodPack, isOnWifi: false),
      throwsA(isA<StateError>()),
    );

    await manager.downloadAndVerifyPack(goodPack, isOnWifi: true);
    expect(manager.installedPackIds.contains('tier2-midrange-ta'), isTrue);
    expect(io.isActivated('tier2-midrange-ta'), isTrue);

    final corruptPack = EdgePack(
      packId: 'tier2-midrange-hi',
      tier: 'MIDRANGE_EDGE',
      role: 'asr',
      languages: const <String>['hi'],
      minRamGb: 4.0,
      sizeBytes: payload.length,
      sha256: '0' * 64,
      license: 'MIT',
      attribution: 'AI4Bharat',
      downloadUrl: packUrl.toString(),
    );

    await expectLater(
      () => manager.downloadAndVerifyPack(corruptPack, isOnWifi: true),
      throwsA(isA<PackVerificationException>()),
    );
    expect(manager.installedPackIds.contains('tier2-midrange-hi'), isFalse);
    expect(io.isActivated('tier2-midrange-hi'), isFalse);

    await manager.deletePack('tier2-midrange-ta');
    expect(manager.installedPackIds, isEmpty);
  });

  test('4. Bundled manifest exposes 17 verified packs grouped into 3 clean categories', () {
    expect(bundledPacks.length, 17);
    final grouped = PackManagerService.groupPacksByCategory(bundledPacks);
    expect(grouped[PackCategory.translation]!.length, 3);
    expect(grouped[PackCategory.asr]!.length, 12);
    expect(grouped[PackCategory.voice]!.length, 2);
  });

  test('5. AppSettingsStore validates backend URLs & parses ?backend= query override', () async {
    expect(AppSettingsStore.sanitizeBackendUrl('javascript:alert(1)'), isEmpty);
    expect(AppSettingsStore.sanitizeBackendUrl('ftp://example.com'), isEmpty);
    expect(
      AppSettingsStore.sanitizeBackendUrl('https://demo.trycloudflare.com/'),
      'https://demo.trycloudflare.com',
    );

    final store = AppSettingsStore(useSharedPreferences: false);
    await store.load(
      overrideBaseUri: Uri.parse('https://vaanisetu.pages.dev/?backend=wss://vaani.trycloudflare.com'),
    );
    expect(store.value.backendWsUrl, 'wss://vaani.trycloudflare.com');
    expect(store.value.hasConfiguredBackend, isTrue);

    await store.update(store.value.copyWith(tone: SpeechTone.polite, themeMode: ThemeMode.dark));
    expect(store.value.tone, SpeechTone.polite);
    expect(store.value.themeMode, ThemeMode.dark);
  });

  test('6. S2SWebSocketClient builds tone-aware WSS URIs and handles barge-in & failover',
      () async {
    final builtUri = S2SWebSocketClient.buildStreamUri(
      baseUrl: 'https://demo.trycloudflare.com',
      hometown: 'Madurai',
      tone: 'polite',
      apiKey: 'secret123',
    );
    expect(builtUri.scheme, 'wss');
    expect(builtUri.path, '/v1/s2s/stream');
    expect(builtUri.queryParameters['hometown'], 'Madurai');
    expect(builtUri.queryParameters['tone'], 'polite');
    expect(builtUri.queryParameters['token'], 'secret123');

    final transport = MockS2STransport();
    final player = ProgressiveAudioPlayer();
    final lidEvents = <String>[];
    var bargeAcked = false;
    var failoverTriggered = false;

    final client = S2SWebSocketClient(
      transport: transport,
      onLid: (lang, _) => lidEvents.add(lang),
      onAudioChunk: player.enqueuePcm16,
      onRttUpdate: (_, shouldFailover) => failoverTriggered = shouldFailover,
      onBargeInAck: () => bargeAcked = true,
    );

    client.sendConfig(hometown: 'Madurai', tone: 'polite');
    final sentConfig = jsonDecode(transport.sentTextFrames.last) as Map<String, dynamic>;
    expect(sentConfig['type'], 'config');
    expect(sentConfig['tone'], 'polite');

    transport.emitServerJson(<String, dynamic>{'type': 'lid', 'lang': 'te', 'confidence': 0.96});
    transport.emitServerPcm16(Uint8List(960));
    await Future<void>.delayed(Duration.zero);

    expect(lidEvents, <String>['te']);
    expect(player.isPlaying, isTrue);

    player.stopAndFlush();
    client.sendBargeIn();
    transport.emitServerJson(<String, dynamic>{'type': 'barge_in_ack'});
    await Future<void>.delayed(Duration.zero);

    expect(player.isPlaying, isFalse);
    expect(bargeAcked, isTrue);

    client.recordMeasuredRtt(900.0);
    client.recordMeasuredRtt(900.0);
    expect(failoverTriggered, isTrue);

    await client.dispose();
  });

  test('7. S2SWebSocketClient probes /health RTT and posts contract-aligned RL feedback',
      () async {
    final mockHttp = MockClient((req) async {
      if (req.url.path == '/health') {
        expect(req.headers['X-API-Key'], 'k1');
        return http.Response(
          jsonEncode(<String, dynamic>{'status': 'ok', 'brand': 'VaaniSetu', 'version': '0.7.0'}),
          200,
        );
      }
      if (req.url.path == '/v1/feedback/preference') {
        final decoded = jsonDecode(req.body) as Map<String, dynamic>;
        expect(decoded['rating'], 'down');
        expect(decoded['corrected_mt_text'], 'आप आइए।');
        expect(decoded['asr_text'], 'Please come.');
        expect(decoded['engine_tier'], 'MIDRANGE_EDGE');
        return http.Response(jsonEncode(<String, dynamic>{'accepted': true}), 200);
      }
      return http.Response('Not found', 404);
    });

    final probe = await S2SWebSocketClient.probeServerHealth(
      'wss://demo.trycloudflare.com',
      apiKey: 'k1',
      client: mockHttp,
    );
    expect(probe.reachable, isTrue);
    expect(probe.brand, 'VaaniSetu');

    final fbOk = await S2SWebSocketClient.submitPreferenceFeedback(
      baseUrl: 'wss://demo.trycloudflare.com',
      srcLang: 'en',
      tgtLang: 'hi',
      srcText: 'Please come.',
      mtText: 'तुम आओ।',
      vote: 'down',
      engineTier: 'MIDRANGE_EDGE',
      tone: 'polite',
      correctedText: 'आप आइए।',
      apiKey: 'k1',
      client: mockHttp,
    );
    expect(fbOk, isTrue);

    final badProbe = await S2SWebSocketClient.probeServerHealth('not-a-url', client: mockHttp);
    expect(badProbe.reachable, isFalse);
  });

  test('8. Audio helpers generate valid chime buffer and flag sustained ambient noise', () {
    final chime = buildWarmChimePcm16(durationMs: 100);
    expect(chime.lengthInBytes, 2400 * 2);
    expect(computePcm16Rms(chime), greaterThan(0.05));

    const cfg = AudioCaptureConfig();
    expect(cfg.toPlatformHints()['sampleRate'], 16000);

    final monitor = AmbientNoiseMonitor(highNoiseThreshold: 0.05, sustainedFramesThreshold: 2);
    final loud = Int16List.fromList(List<int>.filled(512, 9000));
    final loudBytes = Uint8List.view(loud.buffer);
    expect(monitor.pushFrame(loudBytes, isUserSpeaking: false), isFalse);
    expect(monitor.pushFrame(loudBytes, isUserSpeaking: false), isTrue);
  });

  test('9. Remote manifest fetch falls back cleanly and parses HF JSON', () async {
    final mockHttp = MockClient((req) async {
      if (req.url.host == 'huggingface.co') {
        return http.Response(manifestJson, 200);
      }
      return http.Response('Unavailable', 503);
    });
    final fetched = await PackManagerService.fetchRemoteCatalog(
      backendBaseUrl: 'https://offline.invalid',
      client: mockHttp,
    );
    expect(fetched, isNotNull);
    expect(fetched!.length, 17);
  });

  testWidgets('10. Speak UI shows VaaniSetu consumer copy with ZERO dev jargon & clean subtitle',
      (tester) async {
    await tester.pumpWidget(
      VaaniSetuApp(
        initialTabIndex: 1,
        resolver: resolver,
        initialPacks: bundledPacks,
        settingsStore: AppSettingsStore(useSharedPreferences: false),
      ),
    );

    expect(find.text('VaaniSetu'), findsWidgets);
    expect(find.textContaining('Tap any sample card below to hear real VaaniSetu voices'),
        findsOneWidget);
    expect(find.textContaining('Auto-LID'), findsNothing);
    expect(find.textContaining('Audio Amp'), findsNothing);
    expect(find.textContaining('Barge-In'), findsNothing);
    expect(find.byKey(const Key('hold_to_talk_orb')), findsOneWidget);
    expect(find.byKey(const Key('offline_privacy_switch')), findsOneWidget);
    expect(find.byKey(const Key('split_mode_toggle')), findsOneWidget);
  });

  testWidgets('11. Quick Start Interactive Preview Demo creates bubbles, copies, & accepts votes',
      (tester) async {
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(SystemChannels.platform, (MethodCall methodCall) async => null);

    await tester.pumpWidget(
      VaaniSetuApp(
        initialTabIndex: 1,
        resolver: resolver,
        initialPacks: bundledPacks,
        settingsStore: AppSettingsStore(useSharedPreferences: false),
      ),
    );

    expect(find.text('Quick Start · Preview Translation Demo'), findsOneWidget);
    await tester.tap(find.byKey(const Key('preview_demo_btn_0')));
    await tester.pump();

    expect(find.byKey(const Key('turn_card_0')), findsOneWidget);
    expect(find.textContaining('Heard Hindi'), findsOneWidget);

    await tester.tap(find.byKey(const Key('copy_turn_0')));
    await tester.pump();
    expect(find.text('Copied translation to clipboard'), findsOneWidget);

    await tester.tap(find.byKey(const Key('thumb_up_0')));
    await tester.pump();
    expect(find.textContaining('Marked translation helpful'), findsOneWidget);

    await tester.tap(find.byKey(const Key('barge_in_stop_button')));
    await tester.pump();
  });

  testWidgets('12. Improve dialog lets users suggest phrasing without audio upload',
      (tester) async {
    await tester.pumpWidget(
      VaaniSetuApp(
        initialTabIndex: 1,
        resolver: resolver,
        initialPacks: bundledPacks,
        settingsStore: AppSettingsStore(useSharedPreferences: false),
      ),
    );

    await tester.ensureVisible(find.byKey(const Key('preview_demo_btn_1')));
    await tester.tap(find.byKey(const Key('preview_demo_btn_1')));
    await tester.pump();
    await tester.tap(find.byKey(const Key('improve_turn_0')));
    await tester.pumpAndSettle();

    expect(find.text('Suggest Natural Phrasing'), findsOneWidget);
    await tester.enterText(
      find.byKey(const Key('improve_translation_field')),
      'कृपया बिल दे दीजिए।',
    );
    await tester.tap(find.text('Submit Suggestion'));
    await tester.pumpAndSettle();

    expect(find.textContaining('Suggestion recorded locally'), findsOneWidget);
  });

  testWidgets('13. Face-to-Face split mode renders opposite rotated bubble cleanly',
      (tester) async {
    await tester.pumpWidget(
      VaaniSetuApp(
        initialTabIndex: 1,
        resolver: resolver,
        initialPacks: bundledPacks,
        settingsStore: AppSettingsStore(useSharedPreferences: false),
      ),
    );

    await tester.tap(find.byKey(const Key('preview_demo_btn_0')));
    await tester.pump();
    await tester.tap(find.byKey(const Key('split_mode_toggle')));
    await tester.pump();

    expect(find.textContaining('Face-to-Face 180° Split Active'), findsOneWidget);
    expect(find.byType(RotatedBox), findsOneWidget);
  });

  testWidgets(
      '14. Offline Packs renders clean headings, wrapped filter chips, Pack Details modal, & attribution',
      (tester) async {
    await tester.pumpWidget(
      VaaniSetuApp(
        initialTabIndex: 1,
        resolver: resolver,
        initialPacks: bundledPacks,
        settingsStore: AppSettingsStore(useSharedPreferences: false),
      ),
    );

    await tester.tap(find.text('Packs'));
    await tester.pumpAndSettle();

    expect(find.byType(PackManagerScreen), findsOneWidget);
    expect(find.textContaining('17 verified packs'), findsOneWidget);
    expect(find.text('All Packs (17)'), findsOneWidget);
    expect(find.text('Translation · CT2 INT8 (3)'), findsOneWidget);
    expect(find.text('Speech Recognition (12)'), findsOneWidget);
    expect(find.text('Offline Voices (2)'), findsOneWidget);
    expect(find.text('Translation Packs (CT2 INT8) · 3 Packs'), findsOneWidget);

    // Tapping a pack card opens interactive Pack Details & Verification Sheet
    await tester.tap(find.byKey(const Key('pack_card_mt-ct2-indic-indic-320m-int8')));
    await tester.pumpAndSettle();
    expect(find.text('Full SHA-256 Digest'), findsOneWidget);
    expect(find.byKey(const Key('copy_pack_url_mt-ct2-indic-indic-320m-int8')), findsOneWidget);
    await tester.tap(find.byIcon(Icons.close).last);
    await tester.pumpAndSettle();

    final packsScroll = find.descendant(
      of: find.byType(PackManagerScreen),
      matching: find.byType(Scrollable),
    );
    await tester.scrollUntilVisible(
      find.text('Offline Speech Recognition · 12 Packs'),
      300,
      scrollable: packsScroll.first,
    );
    expect(find.text('Offline Speech Recognition · 12 Packs'), findsOneWidget);

    await tester.scrollUntilVisible(
      find.text('Offline Voices (Vaani-Voice™ HD) · 2 Packs'),
      350,
      scrollable: packsScroll.first,
    );
    expect(find.text('Offline Voices (Vaani-Voice™ HD) · 2 Packs'), findsOneWidget);

    await tester.scrollUntilVisible(
      find.textContaining('Ankit Srivastava'),
      350,
      scrollable: packsScroll.first,
    );
    expect(find.textContaining('Quantum Mind Network'), findsWidgets);
    expect(find.textContaining('Ankit Srivastava'), findsWidgets);

    await tester.scrollUntilVisible(
      find.byKey(const Key('wifi_only_switch')),
      -500,
      scrollable: packsScroll.first,
    );
    await tester.drag(packsScroll.first, const Offset(0, 300));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('pack_filter_translation')));
    await tester.pumpAndSettle();
    expect(find.text('Direct 22x22 Indian Translation'), findsOneWidget);

    await tester.tap(find.byKey(const Key('pack_filter_all')));
    await tester.pumpAndSettle();
  });

  testWidgets('15. Hometown picker wraps all Popular Cities, filters HD/Beta tiers, & resolves RTL',
      (tester) async {
    await tester.pumpWidget(
      VaaniSetuApp(
        initialTabIndex: 1,
        resolver: resolver,
        initialPacks: bundledPacks,
        settingsStore: AppSettingsStore(useSharedPreferences: false),
      ),
    );

    await tester.tap(find.text('Hometown'));
    await tester.pumpAndSettle();
    expect(find.byType(HometownPickerScreen), findsOneWidget);
    expect(find.text('Choose Output Language or Hometown'), findsOneWidget);
    expect(find.byKey(const Key('popular_cities_wrap')), findsOneWidget);
    for (final city in const <String>[
      'Kanpur',
      'Madurai',
      'Hyderabad',
      'Bengaluru',
      'Mumbai',
      'Kolkata',
      'Imphal',
      'Srinagar',
      'Guwahati',
    ]) {
      expect(find.byKey(Key('popular_city_$city')), findsOneWidget);
    }

    final hometownScroll = find.descendant(
      of: find.byType(HometownPickerScreen),
      matching: find.byType(Scrollable),
    );
    // Scroll down into the Supported Languages section so tier chips render inside viewport
    await tester.scrollUntilVisible(
      find.byKey(const Key('lang_tier_beta')),
      220,
      scrollable: hometownScroll.first,
    );
    await tester.ensureVisible(find.byKey(const Key('lang_tier_beta')));
    await tester.pumpAndSettle();

    // Filter tier chips work cleanly (23 = 13 HD + 10 Beta)
    expect(find.text('All (23)'), findsOneWidget);
    expect(find.text('HD Production (13)'), findsOneWidget);
    expect(find.text('Beta (10)'), findsOneWidget);
    await tester.tap(find.byKey(const Key('lang_tier_beta')));
    await tester.pump();
    await tester.tap(find.byKey(const Key('lang_tier_all')));
    await tester.pump();

    await tester.drag(hometownScroll.first, const Offset(0, 600));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('hometown_search_field')), '625001');
    await tester.pump();
    expect(find.textContaining('Madurai'), findsWidgets);

    await tester.enterText(find.byKey(const Key('hometown_search_field')), '');
    await tester.pump();
    await tester.scrollUntilVisible(
      find.byKey(const Key('lang_tile_ur')),
      260,
      scrollable: hometownScroll.first,
    );
    await tester.ensureVisible(find.byKey(const Key('lang_tile_ur')));
    await tester.tap(find.byKey(const Key('lang_tile_ur')));
    await tester.pumpAndSettle();

    expect(find.textContaining('اردو'), findsWidgets);
  });

  testWidgets('16. Settings sheet updates theme mode, speaking tone, and server URL cleanly',
      (tester) async {
    final settingsStore = AppSettingsStore(useSharedPreferences: false);
    await tester.pumpWidget(
      VaaniSetuApp(
        initialTabIndex: 1,
        resolver: resolver,
        initialPacks: bundledPacks,
        settingsStore: settingsStore,
      ),
    );

    await tester.tap(find.byKey(const Key('open_settings_button')));
    await tester.pumpAndSettle();
    expect(find.text('VaaniSetu Settings'), findsOneWidget);

    await tester.ensureVisible(find.text('Polite'));
    await tester.tap(find.text('Polite'));
    await tester.pump();
    await tester.ensureVisible(find.text('Dark'));
    await tester.tap(find.text('Dark'));
    await tester.pumpAndSettle();

    await tester.ensureVisible(find.byKey(const Key('advanced_server_tile')));
    await tester.tap(find.byKey(const Key('advanced_server_tile')));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.byKey(const Key('server_url_field')));
    await tester.enterText(
      find.byKey(const Key('server_url_field')),
      'wss://vaani-demo.trycloudflare.com',
    );
    await tester.ensureVisible(find.byKey(const Key('save_server_button')));
    await tester.tap(find.byKey(const Key('save_server_button')));
    await tester.pumpAndSettle();

    expect(settingsStore.value.backendWsUrl, 'wss://vaani-demo.trycloudflare.com');
    expect(settingsStore.value.tone, SpeechTone.polite);
    expect(settingsStore.value.themeMode, ThemeMode.dark);
  });

  testWidgets('17. Mobile 390x844 viewport uses NavigationBar with zero overflow errors',
      (tester) async {
    tester.view.physicalSize = const Size(390, 844);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    await tester.pumpWidget(
      VaaniSetuApp(
        initialTabIndex: 1,
        resolver: resolver,
        initialPacks: bundledPacks,
        settingsStore: AppSettingsStore(useSharedPreferences: false),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('mobile_navigation_bar')), findsOneWidget);
    expect(find.byKey(const Key('desktop_navigation_rail')), findsNothing);
    expect(tester.takeException(), isNull);
  });

  testWidgets('18. Tablet 768x1024 and Desktop 1440x900 use NavigationRail with zero overflow',
      (tester) async {
    for (final size in const <Size>[Size(768, 1024), Size(1440, 900)]) {
      tester.view.physicalSize = size;
      tester.view.devicePixelRatio = 1.0;

      await tester.pumpWidget(
        VaaniSetuApp(
          initialTabIndex: 1,
          resolver: resolver,
          initialPacks: bundledPacks,
          settingsStore: AppSettingsStore(useSharedPreferences: false),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('desktop_navigation_rail')), findsOneWidget);
      expect(find.byKey(const Key('mobile_navigation_bar')), findsNothing);
      expect(tester.takeException(), isNull);
    }
    addTearDown(tester.view.reset);
  });

  testWidgets('19. Privacy Lock switch updates translator status cleanly when no pack installed',
      (tester) async {
    await tester.pumpWidget(
      VaaniSetuApp(
        initialTabIndex: 1,
        resolver: resolver,
        initialPacks: bundledPacks,
        settingsStore: AppSettingsStore(useSharedPreferences: false),
      ),
    );

    await tester.tap(find.byKey(const Key('offline_privacy_switch')));
    await tester.pump();
    expect(find.text('Offline Lock'), findsOneWidget);
  });

  testWidgets('20. Edge engine fallback executes offline translation when pack is marked ready',
      (tester) async {
    final io = InMemoryPackStorageIo();
    final payload = Uint8List.fromList(utf8.encode('edge-pack'));
    final sha = PackManagerService.computeSha256Hex(payload);
    final url =
        Uri.parse('https://huggingface.co/ankitsrhbtu/vaanisetu-edge-packs/resolve/main/ta.onnx');
    io.remotePayloads[url] = payload;
    final packManager = PackManagerService(storageIo: io, wifiOnly: false);
    await packManager.downloadAndVerifyPack(
      EdgePack(
        packId: 'tier2-midrange-ta',
        tier: 'MIDRANGE_EDGE',
        role: 'asr',
        languages: const <String>['ta'],
        minRamGb: 4.0,
        sizeBytes: payload.length,
        sha256: sha,
        license: 'MIT',
        attribution: 'AI4Bharat',
        downloadUrl: url.toString(),
      ),
      isOnWifi: true,
    );

    final settingsStore = AppSettingsStore(
      initialSettings: const AppSettings(micInputMode: MicInputMode.tapToSpeak),
      useSharedPreferences: false,
    );

    await tester.pumpWidget(
      VaaniSetuApp(
        initialTabIndex: 1,
        resolver: resolver,
        packManager: packManager,
        edgeEngine: MockEdgeS2SEngine(),
        initialPacks: bundledPacks,
        settingsStore: settingsStore,
      ),
    );

    await tester.tap(find.byKey(const Key('hold_to_talk_orb')));
    await tester.pump();
    await tester.tap(find.byKey(const Key('hold_to_talk_orb')));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('turn_card_0')), findsOneWidget);
  });

  test('21. decodeWavPcm16 decodes real bundled VaaniSetu demo WAVs at 16 kHz', () {
    for (final fileName in const <String>[
      'assets/demo_audio/demo_hi_to_ta.wav',
      'assets/demo_audio/demo_te_to_mr.wav',
      'assets/demo_audio/demo_ta_to_hi.wav',
    ]) {
      final bytes = File(fileName).readAsBytesSync();
      final decoded = decodeWavPcm16(bytes);
      expect(decoded.sampleRateHz, 16000, reason: fileName);
      expect(decoded.pcm16Bytes.lengthInBytes, greaterThan(16000), reason: fileName);
    }
  });

  testWidgets('22. VaaniSetuBrandLogo switches light and dark official lockup & mark assets',
      (tester) async {
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme(),
        home: const Scaffold(
          body: Column(
            children: <Widget>[
              VaaniSetuBrandLogo.mark(size: 36),
              VaaniSetuBrandLogo.lockup(height: 80),
            ],
          ),
        ),
      ),
    );
    expect(
      (tester.widget<Image>(find.byKey(const Key('vaani_brand_mark'))).image as AssetImage)
          .assetName,
      VaaniSetuBrandLogo.lightMarkAsset,
    );
    expect(
      (tester.widget<Image>(find.byKey(const Key('vaani_brand_lockup'))).image as AssetImage)
          .assetName,
      VaaniSetuBrandLogo.lightLockupAsset,
    );

    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme(),
        darkTheme: AppTheme.darkTheme(),
        themeMode: ThemeMode.dark,
        home: const Scaffold(
          body: Column(
            children: <Widget>[
              VaaniSetuBrandLogo.mark(size: 36),
              VaaniSetuBrandLogo.lockup(height: 80),
            ],
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(
      (tester.widget<Image>(find.byKey(const Key('vaani_brand_mark'))).image as AssetImage)
          .assetName,
      VaaniSetuBrandLogo.darkMarkAsset,
    );
    expect(
      (tester.widget<Image>(find.byKey(const Key('vaani_brand_lockup'))).image as AssetImage)
          .assetName,
      VaaniSetuBrandLogo.darkLockupAsset,
    );
  });

  testWidgets('23. Quick Start Hear Real Sample unlocks audio gesture & plays 16 kHz demo WAV',
      (tester) async {
    final spyBridge = _SpyWebAudioBridge();
    final store = AppSettingsStore(useSharedPreferences: false);
    const router = HardwareRouter();
    final target = resolver.resolve('ta');

    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme(),
        home: TranslatorScreen(
          targetMatch: target,
          routingDecision: router.selectTier(const DeviceTelemetry(
            totalRamGb: 6.0,
            freeRamGb: 2.6,
            freeStorageGb: 8.0,
            targetLang: 'ta',
          )),
          offlinePrivacyOnly: false,
          onOfflinePrivacyChanged: (_) {},
          onOpenHometownPicker: () {},
          settingsStore: store,
          audioBridge: spyBridge,
        ),
      ),
    );

    expect(find.text('Hear Real Sample'), findsWidgets);
    await tester.tap(find.byKey(const Key('preview_demo_btn_0')));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('turn_card_0')), findsOneWidget);
    expect(spyBridge.unlockCalls, greaterThanOrEqualTo(1));
    expect(spyBridge.playCalls, greaterThanOrEqualTo(1));
    expect(spyBridge.lastSampleRateHz, 16000);
    expect(spyBridge.lastPcm, isNotNull);
    expect(spyBridge.lastPcm!.lengthInBytes, greaterThan(16000));
  });

  testWidgets('24. Tapping Connection Status Pill opens VaaniSetu Settings sheet without emoji clip',
      (tester) async {
    await tester.pumpWidget(
      VaaniSetuApp(
        initialTabIndex: 1,
        resolver: resolver,
        initialPacks: bundledPacks,
        settingsStore: AppSettingsStore(useSharedPreferences: false),
      ),
    );

    expect(find.text('Demo Mode'), findsOneWidget);
    await tester.tap(find.byKey(const Key('connection_status_pill')));
    await tester.pumpAndSettle();

    expect(find.text('VaaniSetu Settings'), findsOneWidget);
  });

  testWidgets('25. WhatsApp Share formats bilingual VaaniSetu snippet with canonical vaanisetu.pages.dev',
      (tester) async {
    String? copiedClipboard;
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(SystemChannels.platform, (MethodCall call) async {
      if (call.method == 'Clipboard.setData') {
        final args = call.arguments as Map<dynamic, dynamic>?;
        copiedClipboard = args?['text'] as String?;
      }
      return null;
    });

    await tester.pumpWidget(
      VaaniSetuApp(
        initialTabIndex: 1,
        resolver: resolver,
        initialPacks: bundledPacks,
        settingsStore: AppSettingsStore(useSharedPreferences: false),
      ),
    );

    await tester.tap(find.byKey(const Key('preview_demo_btn_0')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('share_turn_0')));
    await tester.pump();

    expect(copiedClipboard, isNotNull);
    expect(copiedClipboard, contains('VaaniSetu (वाणीसेतु)'));
    expect(copiedClipboard, contains('https://vaanisetu.pages.dev'));
  });

  testWidgets('26. VaaniSetuApp displays dark mark and lockup in Dark Mode', (tester) async {
    final store = AppSettingsStore(
      initialSettings: const AppSettings(themeMode: ThemeMode.dark),
      useSharedPreferences: false,
    );
    await tester.pumpWidget(
      VaaniSetuApp(
        initialTabIndex: 1,
        resolver: resolver,
        initialPacks: bundledPacks,
        settingsStore: store,
      ),
    );
    await tester.pumpAndSettle();

    final speakMarks = tester.widgetList<Image>(find.byKey(const Key('vaani_brand_mark')));
    expect(speakMarks, isNotEmpty);
    expect(
      (speakMarks.first.image as AssetImage).assetName,
      VaaniSetuBrandLogo.darkMarkAsset,
    );

    await tester.tap(find.text('Packs'));
    await tester.pumpAndSettle();
    final packsScroll = find.descendant(
      of: find.byType(PackManagerScreen),
      matching: find.byType(Scrollable),
    );
    await tester.scrollUntilVisible(
      find.byKey(const Key('vaani_brand_lockup')),
      400,
      scrollable: packsScroll.first,
    );
    final packLockups = tester.widgetList<Image>(find.byKey(const Key('vaani_brand_lockup')));
    expect(packLockups, isNotEmpty);
    expect(
      (packLockups.first.image as AssetImage).assetName,
      VaaniSetuBrandLogo.darkLockupAsset,
    );
  });

  testWidgets('27. Zero RenderFlex overflow across 390x844, 768x1024, and 1440x900 on all tabs',
      (tester) async {
    for (final size in const <Size>[Size(390, 844), Size(768, 1024), Size(1440, 900)]) {
      tester.view.physicalSize = size;
      tester.view.devicePixelRatio = 1.0;

      await tester.pumpWidget(
        VaaniSetuApp(
          initialTabIndex: 1,
          resolver: resolver,
          initialPacks: bundledPacks,
          settingsStore: AppSettingsStore(useSharedPreferences: false),
        ),
      );
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull, reason: 'Speak overflow at $size');

      await tester.tap(find.text('Docs'));
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull, reason: 'Docs overflow at $size');

      await tester.tap(find.text('Agents'));
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull, reason: 'Agents overflow at $size');

      if (size.width >= 768) {
        await tester.tap(find.text('Studio'));
        await tester.pumpAndSettle();
        expect(tester.takeException(), isNull, reason: 'Studio overflow at $size');

        await tester.tap(find.text('Hometown'));
        await tester.pumpAndSettle();
        expect(tester.takeException(), isNull, reason: 'Hometown overflow at $size');

        await tester.tap(find.text('Packs'));
        await tester.pumpAndSettle();
        expect(tester.takeException(), isNull, reason: 'Packs overflow at $size');
      } else {
        await tester.tap(find.text('More'));
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const Key('more_sheet_studio')));
        await tester.pumpAndSettle();
        expect(tester.takeException(), isNull, reason: 'Studio overflow at $size');

        await tester.tap(find.text('More'));
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const Key('more_sheet_hometown')));
        await tester.pumpAndSettle();
        expect(tester.takeException(), isNull, reason: 'Hometown overflow at $size');

        await tester.tap(find.text('More'));
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const Key('more_sheet_packs')));
        await tester.pumpAndSettle();
        expect(tester.takeException(), isNull, reason: 'Packs overflow at $size');
      }
    }
    addTearDown(tester.view.reset);
  });

  testWidgets('28. About VaaniSetu Legal Dialog displays canonical ownership & model credits',
      (tester) async {
    await tester.pumpWidget(
      VaaniSetuApp(
        initialTabIndex: 1,
        resolver: resolver,
        initialPacks: bundledPacks,
        settingsStore: AppSettingsStore(useSharedPreferences: false),
      ),
    );

    await tester.tap(find.byKey(const Key('open_settings_button')));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('View DPDP Privacy & Open-Source Credits'));
    await tester.tap(find.text('View DPDP Privacy & Open-Source Credits'));
    await tester.pumpAndSettle();

    expect(find.text('About VaaniSetu, Privacy & Credits'), findsOneWidget);
    expect(find.textContaining('© 2026 Quantum Mind Network'), findsOneWidget);
    expect(find.textContaining('Ankit Srivastava'), findsOneWidget);
    expect(find.textContaining('https://vaanisetu.pages.dev'), findsOneWidget);
    expect(find.textContaining('Bodhan AI / AI4Bharat'), findsOneWidget);
  });

  double linearChannel(double c) =>
      c <= 0.03928 ? c / 12.92 : math.pow((c + 0.055) / 1.055, 2.4).toDouble();

  double relativeLuminance(Color color) {
    return 0.2126 * linearChannel(color.r) +
        0.7152 * linearChannel(color.g) +
        0.0722 * linearChannel(color.b);
  }

  Color alphaComposite(Color fg, Color bg) {
    final a = fg.a;
    return Color.from(
      alpha: 1.0,
      red: fg.r * a + bg.r * (1.0 - a),
      green: fg.g * a + bg.g * (1.0 - a),
      blue: fg.b * a + bg.b * (1.0 - a),
    );
  }

  double contrastRatio(Color fg, Color bg) {
    final l1 = relativeLuminance(fg);
    final l2 = relativeLuminance(bg);
    return (math.max(l1, l2) + 0.05) / (math.min(l1, l2) + 0.05);
  }

  test('29. Selected NavigationRail & NavigationBar icons pass WCAG AA >= 4.5:1 contrast', () {
    for (final theme in <ThemeData>[AppTheme.lightTheme(), AppTheme.darkTheme()]) {
      final railBg = theme.navigationRailTheme.backgroundColor!;
      final railPill = alphaComposite(theme.navigationRailTheme.indicatorColor!, railBg);
      final railSelectedIcon = theme.navigationRailTheme.selectedIconTheme!.color!;
      expect(
        contrastRatio(railSelectedIcon, railPill),
        greaterThanOrEqualTo(4.5),
        reason: 'NavigationRail contrast failed in ${theme.brightness}',
      );

      final barBg = theme.navigationBarTheme.backgroundColor!;
      final barPill = alphaComposite(theme.navigationBarTheme.indicatorColor!, barBg);
      final barSelectedIcon = theme.navigationBarTheme.iconTheme!
          .resolve(const <WidgetState>{WidgetState.selected})!.color!;
      expect(
        contrastRatio(barSelectedIcon, barPill),
        greaterThanOrEqualTo(4.5),
        reason: 'NavigationBar contrast failed in ${theme.brightness}',
      );
    }
  });

  testWidgets('30. VaaniSetuBrandLogo onDarkSurface override picks dark mark in Light Mode',
      (tester) async {
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme(),
        home: const Scaffold(
          body: VaaniSetuBrandLogo.mark(size: 32, onDarkSurface: true),
        ),
      ),
    );
    final mark = tester.widget<Image>(find.byKey(const Key('vaani_brand_mark')));
    expect((mark.image as AssetImage).assetName, VaaniSetuBrandLogo.darkMarkAsset);
  });

  testWidgets('31. Single Theme Switcher per viewport toggles Light and Dark mode cleanly',
      (tester) async {
    tester.view.physicalSize = const Size(1280, 840);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    final settingsStore = AppSettingsStore(useSharedPreferences: false);
    await tester.pumpWidget(
      VaaniSetuApp(
        initialTabIndex: 1,
        resolver: resolver,
        initialPacks: bundledPacks,
        settingsStore: settingsStore,
      ),
    );
    await tester.pumpAndSettle();
    expect(settingsStore.value.themeMode, isNot(ThemeMode.dark));
    expect(find.byKey(const Key('rail_theme_toggle')), findsOneWidget);
    expect(find.byKey(const Key('appbar_theme_toggle')), findsNothing);

    await tester.tap(find.byKey(const Key('rail_theme_toggle')));
    await tester.pumpAndSettle();
    expect(settingsStore.value.themeMode, ThemeMode.dark);

    // Switch viewport to 390x844 mobile: only AppBar theme toggle renders.
    tester.view.physicalSize = const Size(390, 844);
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('rail_theme_toggle')), findsNothing);
    expect(find.byKey(const Key('appbar_theme_toggle')), findsOneWidget);

    await tester.tap(find.byKey(const Key('appbar_theme_toggle')));
    await tester.pumpAndSettle();
    expect(settingsStore.value.themeMode, ThemeMode.light);
  });

  testWidgets('32. Quick Start cards show exact AI audio-text parity & typographic arrows',
      (tester) async {
    tester.view.physicalSize = const Size(1280, 840);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    await tester.pumpWidget(
      VaaniSetuApp(
        initialTabIndex: 1,
        resolver: resolver,
        initialPacks: bundledPacks,
        settingsStore: AppSettingsStore(useSharedPreferences: false),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Kanpur → Madurai'), findsOneWidget);
    expect(find.text('Hyderabad → Pune'), findsOneWidget);
    expect(find.text('Chennai → Kanpur'), findsOneWidget);
    expect(find.textContaining('होशंगाबाद ज़िले'), findsOneWidget);
    expect(find.textContaining('అమెరికా ఇంగ్లాండ్'), findsOneWidget);
    expect(find.textContaining('नमस्ते, आज मौसम बहुत सुहावना है।'), findsOneWidget);
    expect(find.textContaining('Real AI Audio · 16 kHz · CER 0.0'), findsNWidgets(2));
    expect(find.textContaining('Real AI Audio · 16 kHz · Vaani-Voice™ HD'), findsOneWidget);
    expect(find.textContaining('->'), findsNothing);
    expect(find.byKey(const Key('voice_dock_hometown_button')), findsOneWidget);
  });

  test('33. probeServerWarmup hits /warmup and falls back to /health cleanly', () async {
    final warmupClient = MockClient((req) async {
      if (req.url.path == '/warmup') {
        return http.Response(
          jsonEncode({'status': 'warm', 'brand': 'VaaniSetu', 'version': '1.0.0'}),
          200,
        );
      }
      return http.Response('unexpected', 500);
    });
    final resWarm = await S2SWebSocketClient.probeServerWarmup(
      'wss://ankit--vaanisetu-s2s.modal.run',
      client: warmupClient,
    );
    expect(resWarm.reachable, isTrue);
    expect(resWarm.version, '1.0.0');

    final legacyClient = MockClient((req) async {
      if (req.url.path == '/warmup') {
        return http.Response('Not Found', 404);
      }
      return http.Response(
        jsonEncode({'status': 'ok', 'brand': 'VaaniSetu', 'version': '1.0.0'}),
        200,
      );
    });
    final resFallback = await S2SWebSocketClient.probeServerWarmup(
      'https://ankit--vaanisetu-s2s.modal.run',
      client: legacyClient,
    );
    expect(resFallback.reachable, isTrue);
  });

  testWidgets('34. Narrow 360x800 phone layout fits AppBar, Split, Status, Stop & Settings cleanly',
      (tester) async {
    tester.view.physicalSize = const Size(360, 800);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    final settingsStore = AppSettingsStore(useSharedPreferences: false);
    await tester.pumpWidget(
      VaaniSetuApp(
        initialTabIndex: 1,
        resolver: resolver,
        initialPacks: bundledPacks,
        settingsStore: settingsStore,
      ),
    );
    await tester.pumpAndSettle();

    expect(tester.takeException(), isNull);
    expect(find.text('VaaniSetu'), findsWidgets);
    expect(find.text('Split'), findsOneWidget);
    expect(find.text('Demo Mode'), findsOneWidget);
    expect(find.byKey(const Key('voice_dock_hometown_button')), findsOneWidget);

    // Tapping mic in Tap mode reveals compact 'Stop' instead of clipped 'Stop Speaking'
    await tester.tap(find.byKey(const Key('hold_to_talk_orb')));
    await tester.pump();
    expect(find.text('Stop'), findsOneWidget);
    await tester.tap(find.byKey(const Key('barge_in_stop_button')));
    await tester.pumpAndSettle();

    // Consumer Settings collapses Advanced Custom Server by default
    await tester.tap(find.byKey(const Key('open_settings_button')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('advanced_server_tile')), findsOneWidget);
    expect(find.byKey(const Key('server_url_field')), findsNothing);
    expect(tester.takeException(), isNull);
  });

  testWidgets('35. Cold-start warmup retries gently and transitions to Live AI Ready pill cleanly',
      (tester) async {
    var attempts = 0;
    final firstCompleter = Completer<HealthProbeResult>();
    final retryCompleter = Completer<HealthProbeResult>();
    final store = AppSettingsStore(
      initialSettings: const AppSettings(
        backendWsUrl: 'https://vaanisetu-api-demo.a.run.app',
      ),
      useSharedPreferences: false,
    );
    const router = HardwareRouter();
    final target = resolver.resolve('Kanpur');

    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme(),
        home: TranslatorScreen(
          targetMatch: target,
          routingDecision: router.selectTier(const DeviceTelemetry(
            totalRamGb: 6.0,
            freeRamGb: 2.6,
            freeStorageGb: 8.0,
            targetLang: 'hi',
          )),
          offlinePrivacyOnly: false,
          onOfflinePrivacyChanged: (_) {},
          onOpenHometownPicker: () {},
          settingsStore: store,
          warmupRetryDelays: const <Duration>[Duration(milliseconds: 5)],
          warmupProbe: (_, {apiKey}) {
            attempts += 1;
            return attempts == 1 ? firstCompleter.future : retryCompleter.future;
          },
        ),
      ),
    );
    await tester.pump();
    expect(find.text('Waking Voice AI (~25s)...'), findsOneWidget);
    // Quick Start demo cards remain interactive during cold-start warmup
    expect(find.byKey(const Key('preview_demo_btn_0')), findsOneWidget);

    firstCompleter.complete(const HealthProbeResult(reachable: false, error: '503 booting'));
    await tester.pump(const Duration(milliseconds: 20));
    expect(find.text('Waking Voice AI (~25s)...'), findsOneWidget);

    retryCompleter.complete(const HealthProbeResult(reachable: true, rttMs: 42, brand: 'VaaniSetu'));
    await tester.pumpAndSettle();
    expect(find.text('Live AI Ready · 42 ms'), findsOneWidget);
  });

  testWidgets('36. WebSocket idle_timeout resets gracefully and next Speak reconnects cleanly',
      (tester) async {
    final transports = <MockS2STransport>[];
    final store = AppSettingsStore(
      initialSettings: const AppSettings(
        backendWsUrl: 'https://vaanisetu-api-demo.a.run.app',
      ),
      useSharedPreferences: false,
    );
    const router = HardwareRouter();
    final target = resolver.resolve('Madurai');

    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme(),
        home: TranslatorScreen(
          targetMatch: target,
          routingDecision: router.selectTier(const DeviceTelemetry(
            totalRamGb: 6.0,
            freeRamGb: 2.6,
            freeStorageGb: 8.0,
            targetLang: 'ta',
          )),
          offlinePrivacyOnly: false,
          onOfflinePrivacyChanged: (_) {},
          onOpenHometownPicker: () {},
          settingsStore: store,
          warmupProbe: (_, {apiKey}) async =>
              const HealthProbeResult(reachable: true, rttMs: 38, brand: 'VaaniSetu'),
          wsTransportFactory: (_) {
            final t = MockS2STransport();
            transports.add(t);
            return t;
          },
        ),
      ),
    );
    await tester.pumpAndSettle();

    // First tap opens live transport #0
    await tester.tap(find.byKey(const Key('hold_to_talk_orb')));
    await tester.pump();
    expect(transports.length, 1);
    await tester.tap(find.byKey(const Key('barge_in_stop_button')));
    await tester.pump();

    // Server sends 90s idle_timeout
    transports.first.emitServerJson(<String, dynamic>{
      'type': 'idle_timeout',
      'message': 'Session paused to save GPU; tap Speak to reconnect.',
    });
    await tester.pumpAndSettle();
    expect(find.textContaining('Session paused to save GPU'), findsOneWidget);

    // Tapping Speak again seamlessly creates transport #1
    await tester.tap(find.byKey(const Key('hold_to_talk_orb')));
    await tester.pump();
    expect(transports.length, 2);
  });

  testWidgets('37. Offline Quick Phraseboard filters OPD phrases and inserts localized card',
      (tester) async {
    final store = AppSettingsStore(useSharedPreferences: false);
    final spyBridge = _SpyWebAudioBridge();
    const router = HardwareRouter();
    final target = resolver.resolve('Madurai');

    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme(),
        home: TranslatorScreen(
          targetMatch: target,
          routingDecision: router.selectTier(const DeviceTelemetry(
            totalRamGb: 6.0,
            freeRamGb: 2.6,
            freeStorageGb: 8.0,
            targetLang: 'ta',
          )),
          offlinePrivacyOnly: true,
          onOfflinePrivacyChanged: (_) {},
          onOpenHometownPicker: () {},
          settingsStore: store,
          audioBridge: spyBridge,
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const Key('quick_phraseboard_button')));
    await tester.pumpAndSettle();
    expect(find.textContaining('Offline Quick Phraseboard'), findsOneWidget);

    await tester.tap(find.byKey(const Key('phrase_cat_medical')));
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const Key('quick_phrase_tile_opd_pain')));
    await tester.pumpAndSettle();

    expect(find.textContaining('OPD கவுண்டருக்கு'), findsOneWidget);
    expect(spyBridge.playCalls, greaterThanOrEqualTo(1));
  });

  testWidgets(
      '38. Domain Mode selector in Settings updates WebSocket config & Investor Telemetry HUD toggles live',
      (tester) async {
    final transport = MockS2STransport();
    final store = AppSettingsStore(
      initialSettings: const AppSettings(backendWsUrl: 'https://demo.trycloudflare.com'),
      useSharedPreferences: false,
    );
    final wsClient = S2SWebSocketClient(transport: transport);
    const router = HardwareRouter();
    final target = resolver.resolve('Kanpur');

    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme(),
        home: TranslatorScreen(
          targetMatch: target,
          routingDecision: router.selectTier(const DeviceTelemetry(
            totalRamGb: 6.0,
            freeRamGb: 2.6,
            freeStorageGb: 8.0,
            targetLang: 'hi',
          )),
          offlinePrivacyOnly: false,
          onOfflinePrivacyChanged: (_) {},
          onOpenHometownPicker: () {},
          settingsStore: store,
          wsClient: wsClient,
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('investor_telemetry_hud')), findsNothing);
    expect(find.text('Domain: General'), findsOneWidget);

    await tester.tap(find.byKey(const Key('open_settings_button')));
    await tester.pumpAndSettle();

    await tester.ensureVisible(find.byKey(const Key('domain_chip_medical')));
    await tester.tap(find.byKey(const Key('domain_chip_medical')));
    await tester.pumpAndSettle();

    await tester.ensureVisible(find.byKey(const Key('telemetry_hud_switch')));
    await tester.tap(find.byKey(const Key('telemetry_hud_switch')));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('open_gpu_sandbox_button')), findsNothing);
    expect(find.byKey(const Key('settings_android_apk_button')), findsOneWidget);
    expect(find.byKey(const Key('advanced_server_tile')), findsOneWidget);
    await tester.tap(find.byTooltip('Close Settings'));
    await tester.pumpAndSettle();

    expect(find.text('Domain: Medical OPD'), findsOneWidget);
    expect(find.byKey(const Key('investor_telemetry_hud')), findsOneWidget);
    expect(find.textContaining('Audio Saved: 0 B'), findsOneWidget);
    expect(
      transport.sentTextFrames.any((f) => f.contains('"domain":"medical"')),
      isTrue,
    );
    await tester.runAsync(wsClient.dispose);
  });

  testWidgets('39. Hero CTAs gate dead HF sandbox & Settings Travel/Banking domains persist cleanly',
      (tester) async {
    final store = AppSettingsStore(useSharedPreferences: false);
    const router = HardwareRouter();
    final target = resolver.resolve('Madurai');

    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme(),
        home: TranslatorScreen(
          targetMatch: target,
          routingDecision: router.selectTier(const DeviceTelemetry(
            totalRamGb: 6.0,
            freeRamGb: 2.6,
            freeStorageGb: 8.0,
            targetLang: 'ta',
          )),
          offlinePrivacyOnly: false,
          onOfflinePrivacyChanged: (_) {},
          onOpenHometownPicker: () {},
          settingsStore: store,
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('demo_gpu_sandbox_link')), findsNothing);
    expect(find.byKey(const Key('empty_state_phraseboard_button')), findsNothing);
    expect(find.byKey(const Key('hero_face_to_face_button')), findsOneWidget);
    expect(find.byKey(const Key('hero_android_apk_button')), findsOneWidget);
    expect(find.byKey(const Key('dpdp_trust_pill')), findsOneWidget);
    expect(find.textContaining('Noise Shield:'), findsOneWidget);

    // Cycle domain through Travel & Banking chips directly from Translator status strip
    await tester.tap(find.byKey(const Key('domain_mode_chip')));
    await tester.pumpAndSettle();
    expect(find.text('Domain: Medical OPD'), findsOneWidget);

    await tester.tap(find.byKey(const Key('domain_mode_chip')));
    await tester.pumpAndSettle();
    expect(find.text('Domain: Travel'), findsOneWidget);

    await tester.tap(find.byKey(const Key('domain_mode_chip')));
    await tester.pumpAndSettle();
    expect(find.text('Domain: Banking/KYC'), findsOneWidget);
  });

  testWidgets('40. Responsive 360x800 phone and 1440x900 desktop zero overflow with Telemetry HUD',
      (tester) async {
    final errors = <FlutterErrorDetails>[];
    final prevHandler = FlutterError.onError;
    FlutterError.onError = (details) => errors.add(details);

    try {
      final store = AppSettingsStore(
        initialSettings: const AppSettings(
          domain: SpeechDomain.banking,
          showTelemetryHud: true,
        ),
        useSharedPreferences: false,
      );
      const router = HardwareRouter();
      final target = resolver.resolve('Pune');

      for (final size in const <Size>[Size(360, 800), Size(1440, 900)]) {
        tester.view.physicalSize = size;
        tester.view.devicePixelRatio = 1.0;

        await tester.pumpWidget(
          MaterialApp(
            theme: AppTheme.lightTheme(),
            home: TranslatorScreen(
              targetMatch: target,
              routingDecision: router.selectTier(const DeviceTelemetry(
                totalRamGb: 6.0,
                freeRamGb: 2.6,
                freeStorageGb: 8.0,
                targetLang: 'mr',
              )),
              offlinePrivacyOnly: false,
              onOfflinePrivacyChanged: (_) {},
              onOpenHometownPicker: () {},
              settingsStore: store,
            ),
          ),
        );
        await tester.pumpAndSettle();
        expect(find.byKey(const Key('investor_telemetry_hud')), findsOneWidget);
        expect(find.byKey(const Key('quick_phraseboard_button')), findsOneWidget);
      }
      expect(errors.where((e) => e.toString().contains('overflowed')), isEmpty);
    } finally {
      FlutterError.onError = prevHandler;
      tester.view.resetPhysicalSize();
      tester.view.resetDevicePixelRatio();
    }
  });

  test('41. LocalFilePackStorageIo resumes chunks, verifies SHA-256, extracts tar & restores offline',
      () async {
    final tmpDir = Directory.systemTemp.createTempSync('vaanisetu_pack_io_test_');
    try {
      // Build a minimal POSIX ustar tar archive containing tokens.txt
      final content = utf8.encode('<s> 0\n<unk> 1\n');
      final tarBytes = BytesBuilder();
      final header = Uint8List(512);
      final nameBytes = utf8.encode('tokens.txt');
      header.setRange(0, nameBytes.length, nameBytes);
      header.setRange(100, 108, utf8.encode('0000644\x00'));
      header.setRange(108, 116, utf8.encode('0000000\x00'));
      header.setRange(116, 124, utf8.encode('0000000\x00'));
      final sizeStr = '${content.length.toRadixString(8).padLeft(11, '0')}\x00';
      header.setRange(124, 136, utf8.encode(sizeStr));
      header.setRange(136, 148, utf8.encode('00000000000\x00'));
      for (var i = 148; i < 156; i++) {
        header[i] = 32;
      }
      header[156] = 48; // '0' regular file
      header.setRange(257, 263, utf8.encode('ustar\x00'));
      header.setRange(263, 265, utf8.encode('00'));
      var chksum = 0;
      for (final b in header) {
        chksum += b;
      }
      final chkStr = '${chksum.toRadixString(8).padLeft(6, '0')}\x00 ';
      header.setRange(148, 156, utf8.encode(chkStr));

      tarBytes.add(header);
      tarBytes.add(content);
      final rem = (512 - (content.length % 512)) % 512;
      if (rem > 0) tarBytes.add(Uint8List(rem));
      tarBytes.add(Uint8List(1024));
      final payload = tarBytes.toBytes();
      final expectedSha = PackManagerService.computeSha256Hex(payload);

      final fakeClient = MockClient.streaming((request, _) async {
        final range = request.headers['Range'] ?? '';
        var start = 0;
        if (range.startsWith('bytes=')) {
          start = int.parse(range.replaceFirst('bytes=', '').split('-').first);
        }
        final slice = payload.sublist(start);
        return http.StreamedResponse(
          Stream<List<int>>.value(slice),
          start > 0 ? 206 : 200,
        );
      });

      final io = LocalFilePackStorageIo(overrideRootPath: tmpDir.path, client: fakeClient);
      final manager = PackManagerService(storageIo: io, wifiOnly: true);
      final samplePack = EdgePack(
        packId: 'mt-ct2-indic-indic-320m-int8',
        tier: 'MIDRANGE_EDGE',
        role: 'mt',
        languages: const <String>['hi', 'ta'],
        minRamGb: 1.8,
        sizeBytes: payload.length,
        sha256: expectedSha,
        license: 'MIT',
        attribution: 'AI4Bharat IndicTrans2',
        downloadUrl: 'https://huggingface.co/ankitsrhbtu/vaanisetu-edge-packs/resolve/main/test.tar',
      );

      await manager.downloadAndVerifyPack(samplePack, isOnWifi: true);
      expect(manager.installedPackIds.contains(samplePack.packId), isTrue);

      final extracted = File(
        '${tmpDir.path}${Platform.pathSeparator}active${Platform.pathSeparator}'
        '${samplePack.packId}${Platform.pathSeparator}tokens.txt',
      );
      expect(extracted.existsSync(), isTrue);
      expect(extracted.readAsStringSync(), contains('<unk>'));

      // Simulate cold Airplane-Mode restart & verify installed packs restore cleanly
      final restartedManager = PackManagerService(
        storageIo: LocalFilePackStorageIo(overrideRootPath: tmpDir.path),
      );
      await restartedManager.restoreInstalledPacks(<EdgePack>[samplePack]);
      expect(restartedManager.installedPackIds, <String>{samplePack.packId});
    } finally {
      if (tmpDir.existsSync()) {
        tmpDir.deleteSync(recursive: true);
      }
    }
  });

  test('42. AppSettingsStore persists ?backend= override and resets cleanly to default', () async {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    final store = AppSettingsStore(useSharedPreferences: true);
    await store.load(
      overrideBaseUri: Uri.parse('https://vaanisetu.pages.dev/?backend=https://demo.trycloudflare.com'),
    );
    expect(store.value.backendWsUrl, 'https://demo.trycloudflare.com');
    expect(store.value.domain, SpeechDomain.general);

    final secondBoot = AppSettingsStore(useSharedPreferences: true);
    await secondBoot.load(overrideBaseUri: Uri.parse('https://vaanisetu.pages.dev/'));
    expect(secondBoot.value.backendWsUrl, 'https://demo.trycloudflare.com');

    await secondBoot.resetBackendToDefault();
    expect(secondBoot.value.backendWsUrl, kDefaultBackendWsUrl);
  });

  testWidgets('43. Live Metrics chip toggles Telemetry HUD in one tap with zero 360x800 overflow',
      (tester) async {
    final errors = <FlutterErrorDetails>[];
    final prevHandler = FlutterError.onError;
    FlutterError.onError = (details) => errors.add(details);

    try {
      final store = AppSettingsStore(
        initialSettings: const AppSettings(backendWsUrl: 'https://demo.trycloudflare.com'),
        useSharedPreferences: false,
      );
      const router = HardwareRouter();
      final target = resolver.resolve('Kanpur');
      tester.view.physicalSize = const Size(360, 800);
      tester.view.devicePixelRatio = 1.0;

      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.lightTheme(),
          home: TranslatorScreen(
            targetMatch: target,
            routingDecision: router.selectTier(const DeviceTelemetry(
              totalRamGb: 6.0,
              freeRamGb: 2.6,
              freeStorageGb: 8.0,
              targetLang: 'hi',
            )),
            offlinePrivacyOnly: false,
            onOfflinePrivacyChanged: (_) {},
            onOpenHometownPicker: () {},
            settingsStore: store,
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('dpdp_trust_pill')), findsOneWidget);
      expect(find.byKey(const Key('telemetry_hud_chip')), findsOneWidget);
      expect(find.byKey(const Key('investor_telemetry_hud')), findsNothing);

      await tester.tap(find.byKey(const Key('telemetry_hud_chip')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('investor_telemetry_hud')), findsOneWidget);
      expect(errors.where((e) => e.toString().contains('overflowed')), isEmpty);
    } finally {
      FlutterError.onError = prevHandler;
      tester.view.resetPhysicalSize();
      tester.view.resetDevicePixelRatio();
    }
  });

  testWidgets('44. Reset to Demo button in Settings clears server override cleanly', (tester) async {
    final store = AppSettingsStore(
      initialSettings: const AppSettings(backendWsUrl: 'https://demo.trycloudflare.com'),
      useSharedPreferences: false,
    );
    const router = HardwareRouter();
    final target = resolver.resolve('Pune');

    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme(),
        home: TranslatorScreen(
          targetMatch: target,
          routingDecision: router.selectTier(const DeviceTelemetry(
            totalRamGb: 6.0,
            freeRamGb: 2.6,
            freeStorageGb: 8.0,
            targetLang: 'mr',
          )),
          offlinePrivacyOnly: false,
          onOfflinePrivacyChanged: (_) {},
          onOpenHometownPicker: () {},
          settingsStore: store,
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const Key('open_settings_button')));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.byKey(const Key('advanced_server_tile')));
    await tester.tap(find.byKey(const Key('advanced_server_tile')));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.byKey(const Key('reset_server_button')));
    await tester.tap(find.byKey(const Key('reset_server_button')));
    await tester.pumpAndSettle();

    expect(store.value.backendWsUrl, kDefaultBackendWsUrl);
  });

  testWidgets('45. PackManagerScreen Offline Self-Test verifies Airplane-Mode readiness cleanly',
      (tester) async {
    final manager = PackManagerService(storageIo: InMemoryPackStorageIo());
    final mockEdge = MockEdgeS2SEngine();

    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme(),
        home: PackManagerScreen(
          packs: bundledPacks,
          packManager: manager,
          edgeEngine: mockEdge,
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('offline_selftest_card')), findsOneWidget);
    await tester.ensureVisible(find.byKey(const Key('run_offline_selftest_button')));
    await tester.tap(find.byKey(const Key('run_offline_selftest_button')));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('offline_selftest_result')), findsOneWidget);
    expect(find.textContaining('Airplane-Mode Ready'), findsOneWidget);
  });

  test('46. Offline phrasebook translation & MockEdgeS2SEngine speech stream yield 24 kHz audio',
      () async {
    final engine = MockEdgeS2SEngine();
    await engine.initialize(packRootPath: 'local_verified_packs', targetLang: 'ta');
    final turn = await engine.translateSpeechTurn(
      pcm16Samples: Int16List(512),
      sampleRate: 16000,
      targetLang: 'ta',
    );
    expect(turn.viaEdge, isTrue);
    final chunks = await engine.synthesizeSpeechStream(
      text: turn.targetText,
      targetLang: 'ta',
    ).toList();
    expect(chunks.length, greaterThanOrEqualTo(1));
    expect(chunks.first.length, 480);
  });

  testWidgets(
      '47. Quick Start Card 1 Hear Real Sample stays strictly inside card border across viewports',
      (tester) async {
    for (final size in const <Size>[Size(360, 800), Size(768, 1024), Size(1440, 900)]) {
      tester.view.physicalSize = size;
      tester.view.devicePixelRatio = 1.0;

      await tester.pumpWidget(
        VaaniSetuApp(
          initialTabIndex: 1,
          resolver: resolver,
          initialPacks: bundledPacks,
          settingsStore: AppSettingsStore(useSharedPreferences: false),
        ),
      );
      await tester.pumpAndSettle();

      final cardFinder = find.byKey(const Key('preview_demo_btn_0'));
      final hearFinder = find.byKey(const Key('demo_card_hear_row_0'));
      await tester.ensureVisible(hearFinder);
      await tester.pumpAndSettle();

      final cardRect = tester.getRect(cardFinder);
      final hearRect = tester.getRect(hearFinder);
      expect(hearRect.left, greaterThanOrEqualTo(cardRect.left - 0.5),
          reason: 'Left clip at $size');
      expect(hearRect.right, lessThanOrEqualTo(cardRect.right + 0.5),
          reason: 'Right overflow at $size');
      expect(hearRect.top, greaterThanOrEqualTo(cardRect.top - 0.5),
          reason: 'Top clip at $size');
      expect(hearRect.bottom, lessThanOrEqualTo(cardRect.bottom + 0.5),
          reason: 'Bottom overflow at $size');
      expect(tester.takeException(), isNull, reason: 'Layout exception at $size');
    }
    addTearDown(tester.view.reset);
  });

  testWidgets(
      '48. DocumentAiScreen extracts sample Indian OPD Rx, masks DPDP PII, exports CSV & reads aloud',
      (tester) async {
    tester.view.physicalSize = const Size(1280, 900);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    final spyAudio = _SpyWebAudioBridge();
    final store = AppSettingsStore(useSharedPreferences: false);
    final target = resolver.resolve('Madurai');

    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme(),
        home: DocumentAiScreen(
          targetMatch: target,
          settingsStore: store,
          offlinePrivacyOnly: false,
          onOpenHometownPicker: () {},
          audioBridge: spyAudio,
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('doc_ai_dpdp_banner')), findsOneWidget);
    await tester.tap(find.byKey(const Key('doc_sample_card_opd_rx')));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('doc_ai_result_card')), findsOneWidget);
    // Defaults to unredacted Clean Text
    expect(find.byKey(const Key('doc_clean_plain_text')), findsOneWidget);
    expect(find.textContaining('9810012345'), findsWidgets);

    // Enabling Mask PII toggle applies DPDP redaction cleanly
    await tester.ensureVisible(find.byKey(const Key('doc_pii_toggle')));
    await tester.tap(find.byKey(const Key('doc_pii_toggle')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('doc_redacted_badge')), findsOneWidget);

    await tester.ensureVisible(find.byKey(const Key('doc_tab_markdown')));
    await tester.tap(find.byKey(const Key('doc_tab_markdown')));
    await tester.pumpAndSettle();
    expect(find.textContaining('[REDACTED_PHONE]'), findsWidgets);
    expect(find.textContaining('[REDACTED_AADHAAR]'), findsWidgets);
    expect(find.textContaining('9810012345'), findsNothing);

    await tester.ensureVisible(find.byKey(const Key('doc_tab_tables')));
    await tester.tap(find.byKey(const Key('doc_tab_tables')));
    await tester.pumpAndSettle();
    expect(find.textContaining('Tab Paracetamol 650mg'), findsWidgets);
    expect(find.byKey(const Key('doc_copy_csv_btn')), findsOneWidget);

    await tester.ensureVisible(find.byKey(const Key('doc_read_aloud_btn')));
    await tester.tap(find.byKey(const Key('doc_read_aloud_btn')));
    await tester.pumpAndSettle();
    expect(spyAudio.unlockCalls, greaterThanOrEqualTo(1));
    expect(spyAudio.playCalls, greaterThanOrEqualTo(1));
    expect(tester.takeException(), isNull);
  });

  test('49. DocumentAiClient multipart upload & 24 kHz WAV Read-Aloud roundtrip cleanly via HTTP',
      () async {
    final mockWav = Uint8List(44 + 480);
    final bd = ByteData.view(mockWav.buffer);
    mockWav.setRange(0, 4, utf8.encode('RIFF'));
    bd.setUint32(4, 36 + 480, Endian.little);
    mockWav.setRange(8, 12, utf8.encode('WAVE'));
    mockWav.setRange(12, 16, utf8.encode('fmt '));
    bd.setUint32(16, 16, Endian.little);
    bd.setUint16(20, 1, Endian.little);
    bd.setUint16(22, 1, Endian.little);
    bd.setUint32(24, 24000, Endian.little);
    bd.setUint32(28, 48000, Endian.little);
    bd.setUint16(32, 2, Endian.little);
    bd.setUint16(34, 16, Endian.little);
    mockWav.setRange(36, 40, utf8.encode('data'));
    bd.setUint32(40, 480, Endian.little);

    final client = DocumentAiClient(
      httpClient: MockClient((request) async {
        if (request.url.path == '/v1/documents/process') {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'filename': 'bill.pdf',
              'detected_format': 'pdf',
              'page_count': 1,
              'source_flores': 'eng_Latn',
              'target_lang': 'hi',
              'target_language_name': 'Hindi',
              'domain': 'banking',
              'document_type': 'invoice_financial',
              'ocr_engine': 'pymupdf',
              'redacted_pii': true,
              'redacted_count': 1,
              'bytes_stored_on_disk': 0,
              'processing_ms': 18.5,
              'raw_text': 'Total INR 73632',
              'markdown': '# Invoice\n\nTotal INR 73632',
              'html': '<article><p>Total INR 73632</p></article>',
              'csv': 'Item,INR\nServo,48000',
              'tables': <dynamic>[],
              'fields': <String, dynamic>{'Invoice': 'BF-88'},
              'translated_text': 'कुल राशि 73632 रुपये',
              'translated_markdown': 'कुल राशि 73632 रुपये',
              'translated_html': '<article><p>कुल राशि 73632 रुपये</p></article>',
              'translated_csv': 'Item,INR\nServo,48000',
              'translated_tables': <dynamic>[],
              'translated_fields': <String, dynamic>{'Invoice': 'BF-88'},
              'summary_for_speech': 'कुल राशि 73632 रुपये',
              'sample_rate_hz': 24000,
            }),
            200,
            headers: <String, String>{'content-type': 'application/json'},
          );
        }
        if (request.url.path == '/v1/documents/speak') {
          return http.Response.bytes(
            mockWav,
            200,
            headers: <String, String>{'content-type': 'audio/wav'},
          );
        }
        return http.Response('Not found', 404);
      }),
    );

    final hiLang = resolver.resolve('Kanpur').language;
    final res = await client.processDocument(
      backendUrl: 'wss://api.vaanisetu.quantummindnetwork.com',
      bytes: Uint8List.fromList(utf8.encode('%PDF-1.4 dummy')),
      filename: 'bill.pdf',
      targetLanguage: hiLang,
      domain: SpeechDomain.banking,
    );
    expect(res.documentType, 'invoice_financial');
    expect(res.bytesStoredOnDisk, 0);
    expect(res.translatedText, 'कुल राशि 73632 रुपये');

    final wav = await client.synthesizeSpeechWav(
      backendUrl: 'wss://api.vaanisetu.quantummindnetwork.com',
      text: res.summaryForSpeech,
      targetLangCode: 'hi',
    );
    final decoded = decodeWavPcm16(wav);
    expect(decoded.sampleRateHz, 24000);
    expect(decoded.pcm16Bytes.length, 480);
  });

  testWidgets(
      '50. S2S Pipeline Stepper, collapsible Guide Strip & Same-Language Smart Guard swap cleanly',
      (tester) async {
    tester.view.physicalSize = const Size(1280, 900);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    String? switchedQuery;
    final transports = <MockS2STransport>[];
    final store = AppSettingsStore(
      initialSettings: const AppSettings(backendWsUrl: 'https://api.vaanisetu.quantummindnetwork.com'),
      useSharedPreferences: false,
    );
    const router = HardwareRouter();
    final hiTarget = resolver.resolve('Kanpur');

    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme(),
        home: TranslatorScreen(
          targetMatch: hiTarget,
          routingDecision: router.selectTier(const DeviceTelemetry(
            totalRamGb: 8.0,
            freeRamGb: 4.0,
            freeStorageGb: 16.0,
            targetLang: 'hi',
          )),
          offlinePrivacyOnly: false,
          onOfflinePrivacyChanged: (_) {},
          onOpenHometownPicker: () {},
          onQuickSwitchTargetQuery: (q) => switchedQuery = q,
          settingsStore: store,
          warmupProbe: (_, {apiKey}) async =>
              const HealthProbeResult(reachable: true, rttMs: 32, brand: 'VaaniSetu'),
          wsTransportFactory: (_) {
            final t = MockS2STransport();
            transports.add(t);
            return t;
          },
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('s2s_guide_strip')), findsOneWidget);
    await tester.tap(find.byKey(const Key('s2s_guide_dismiss')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('s2s_guide_strip')), findsNothing);

    await tester.tap(find.byKey(const Key('hold_to_talk_orb')));
    await tester.pump();
    transports.first.emitServerJson(<String, dynamic>{
      'type': 'lid',
      'lang': 'hi',
      'confidence': 0.96,
    });
    transports.first.emitServerJson(<String, dynamic>{
      'type': 'asr',
      'text': 'मेरा नाम अंकित है',
      'lang': 'hi',
    });
    await tester.pump(const Duration(milliseconds: 50));

    expect(find.byKey(const Key('s2s_pipeline_stepper')), findsOneWidget);
    expect(find.byKey(const Key('same_language_guard_banner')), findsOneWidget);

    await tester.tap(find.byKey(const Key('quick_swap_btn_ta')));
    await tester.pump(const Duration(milliseconds: 50));
    expect(switchedQuery, 'ta');
    await tester.tap(find.byKey(const Key('barge_in_stop_button')));
    await tester.pumpAndSettle();
  });

  testWidgets('51. Domain chip cycles glossary cleanly and resetBackendToDefault resets Domain',
      (tester) async {
    final store = AppSettingsStore(useSharedPreferences: false);
    const router = HardwareRouter();
    final target = resolver.resolve('Madurai');

    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme(),
        home: TranslatorScreen(
          targetMatch: target,
          routingDecision: router.selectTier(const DeviceTelemetry(
            totalRamGb: 8.0,
            freeRamGb: 4.0,
            freeStorageGb: 16.0,
            targetLang: 'ta',
          )),
          offlinePrivacyOnly: false,
          onOfflinePrivacyChanged: (_) {},
          onOpenHometownPicker: () {},
          settingsStore: store,
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(store.value.domain, SpeechDomain.general);
    await tester.tap(find.byKey(const Key('domain_mode_chip')));
    await tester.pumpAndSettle();
    expect(store.value.domain, SpeechDomain.medical);
    expect(find.textContaining('Medical OPD'), findsOneWidget);

    await store.resetBackendToDefault();
    await tester.pumpAndSettle();
    expect(store.value.domain, SpeechDomain.general);
    expect(store.value.backendWsUrl, kDefaultBackendWsUrl);
  });

  test('52. probeServerWarmup falls back to /health cleanly on HTTP 429 rate-limit', () async {
    final mockClient = MockClient((request) async {
      if (request.url.path == '/warmup') {
        return http.Response('Too Many Requests', 429);
      }
      if (request.url.path == '/health') {
        return http.Response(
          jsonEncode(<String, dynamic>{
            'status': 'ok',
            'brand': 'VaaniSetu',
            'version': '1.0.0',
          }),
          200,
        );
      }
      return http.Response('Not Found', 404);
    });

    final probe = await S2SWebSocketClient.probeServerWarmup(
      'https://api.vaanisetu.quantummindnetwork.com',
      client: mockClient,
    );
    expect(probe.reachable, isTrue);
    expect(probe.brand, 'VaaniSetu');
  });

  testWidgets(
      '53. Medicine Strip / Sign Photo 4th sample shows blur quality, visual scene details & Read Aloud',
      (tester) async {
    tester.view.physicalSize = const Size(1280, 900);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    final spyAudio = _SpyWebAudioBridge();
    final store = AppSettingsStore(useSharedPreferences: false);
    final target = resolver.resolve('Madurai');

    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme(),
        home: DocumentAiScreen(
          targetMatch: target,
          settingsStore: store,
          offlinePrivacyOnly: false,
          onOpenHometownPicker: () {},
          audioBridge: spyAudio,
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const Key('doc_sample_card_medicine_strip_photo')));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('doc_category_chip')), findsOneWidget);
    expect(find.textContaining('GENERAL_PICTURE'), findsOneWidget);
    expect(find.byKey(const Key('doc_quality_badge')), findsOneWidget);
    expect(find.textContaining('Enhanced ✓'), findsOneWidget);
    expect(find.byKey(const Key('doc_scene_details_card')), findsOneWidget);
    expect(find.textContaining('Dolo 650'), findsWidgets);

    await tester.ensureVisible(find.byKey(const Key('doc_read_aloud_btn')));
    await tester.tap(find.byKey(const Key('doc_read_aloud_btn')));
    await tester.pumpAndSettle();
    expect(spyAudio.playCalls, greaterThanOrEqualTo(1));
  });

  testWidgets(
      '54. DocumentAiScreen renders backend checksums, retake warning & 0 overflow at 360x800 and 1440x900',
      (tester) async {
    final mockClient = MockClient((request) async {
      if (request.url.path == '/v1/documents/process') {
        return http.Response.bytes(
          utf8.encode(
            jsonEncode(<String, dynamic>{
              'filename': 'blurry_id.png',
              'detected_format': 'png',
              'page_count': 1,
              'source_flores': 'eng_Latn',
              'target_lang': 'hi',
              'target_language_name': 'Hindi',
              'domain': 'banking',
              'document_type': 'id_form',
              'doc_category': 'ID_PAN',
              'ocr_engine': 'glm_ocr_http',
              'redacted_pii': true,
              'redacted_count': 2,
              'bytes_stored_on_disk': 0,
              'processing_ms': 42.0,
              'image_quality': <String, dynamic>{
                'sharpness_score': 6.0,
                'post_sharpness_score': 12.0,
                'brightness': 110.0,
                'blur_detected': true,
                'glare_detected': false,
                'low_dpi_detected': true,
                'auto_enhanced': true,
                'needs_retake_warning': true,
                'enhancements_applied': <String>['upscale_300dpi', 'unsharp_mask'],
              },
              'validation_report': <String, dynamic>{
                'needs_human_review': false,
                'checks_passed': 2,
                'checks_total': 2,
                'checks': <dynamic>[
                  <String, dynamic>{
                    'id': 'pan_format',
                    'label': 'PAN Format ✓',
                    'passed': true,
                    'detail': 'Masked AB***4F',
                  },
                  <String, dynamic>{
                    'id': 'gstin_checksum',
                    'label': 'GSTIN ✓',
                    'passed': true,
                    'detail': 'State 27',
                  },
                ],
              },
              'raw_text': 'PAN [REDACTED_PAN]',
              'markdown': 'PAN [REDACTED_PAN]',
              'html': '<article><p>PAN [REDACTED_PAN]</p></article>',
              'csv': '',
              'tables': <dynamic>[],
              'fields': <String, dynamic>{'Card': 'PAN'},
              'translated_text': 'पैन कार्ड सत्यापित',
              'translated_markdown': 'पैन कार्ड सत्यापित',
              'translated_html': '<article><p>पैन कार्ड सत्यापित</p></article>',
              'translated_csv': '',
              'translated_tables': <dynamic>[],
              'translated_fields': <String, dynamic>{'Card': 'PAN'},
              'summary_for_speech': 'पैन कार्ड सत्यापित',
            }),
          ),
          200,
          headers: <String, String>{'content-type': 'application/json; charset=utf-8'},
        );
      }
      return http.Response('Not Found', 404);
    });

    final store = AppSettingsStore(
      initialSettings: const AppSettings(
        backendWsUrl: 'https://api.vaanisetu.quantummindnetwork.com',
      ),
      useSharedPreferences: false,
    );
    final hiTarget = resolver.resolve('Kanpur');

    for (final size in const <Size>[Size(360, 800), Size(1440, 900)]) {
      tester.view.physicalSize = size;
      tester.view.devicePixelRatio = 1.0;

      final bridge = NativeDocFileBridge(
        fileOpenOverride: () async => PickedDocumentFile(
          filename: 'blurry_id.png',
          bytes: Uint8List.fromList(<int>[137, 80, 78, 71]),
          mimeType: 'image/png',
        ),
      );

      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.lightTheme(),
          home: DocumentAiScreen(
            targetMatch: hiTarget,
            settingsStore: store,
            offlinePrivacyOnly: false,
            onOpenHometownPicker: () {},
            docClient: DocumentAiClient(httpClient: mockClient),
            fileBridge: bridge,
          ),
        ),
      );
      await tester.pumpAndSettle();

      await tester.ensureVisible(find.byKey(const Key('doc_upload_btn')));
      await tester.tap(find.byKey(const Key('doc_upload_btn')));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('doc_retake_warning_banner')), findsOneWidget);
      expect(find.byKey(const Key('doc_validation_checks_wrap')), findsOneWidget);
      expect(find.byKey(const Key('doc_check_pan_format')), findsOneWidget);
      expect(find.byKey(const Key('doc_check_gstin_checksum')), findsOneWidget);
      expect(tester.takeException(), isNull, reason: 'Docs overflow at $size');
    }
    addTearDown(tester.view.reset);
  });

  test('55. NativeDocFileBridge dispatches camera scan & document file picker cleanly', () async {
    var cameraCalls = 0;
    var fileCalls = 0;
    final bridge = NativeDocFileBridge(
      cameraPickOverride: () async {
        cameraCalls += 1;
        return PickedDocumentFile(
          filename: 'camera_scan.jpg',
          bytes: Uint8List.fromList(<int>[0xFF, 0xD8, 0xFF, 0xE0]),
          mimeType: 'image/jpeg',
        );
      },
      fileOpenOverride: () async {
        fileCalls += 1;
        return PickedDocumentFile(
          filename: 'invoice.pdf',
          bytes: Uint8List.fromList(utf8.encode('%PDF-1.4 mock')),
          mimeType: 'application/pdf',
        );
      },
    );

    expect(bridge.isFilePickerSupported, isTrue);
    expect(bridge.isCameraCaptureSupported, isTrue);

    final camDoc = await bridge.pickFile(captureCamera: true);
    expect(camDoc?.filename, 'camera_scan.jpg');
    expect(cameraCalls, 1);

    final pdfDoc = await bridge.pickFile(captureCamera: false);
    expect(pdfDoc?.filename, 'invoice.pdf');
    expect(fileCalls, 1);
  });

  testWidgets(
      '56. DocumentAiScreen Scan with Camera button uploads mobile capture to backend seamlessly',
      (tester) async {
    tester.view.physicalSize = const Size(1024, 800);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    final mockClient = MockClient((request) async {
      return http.Response.bytes(
        utf8.encode(
          jsonEncode(<String, dynamic>{
            'filename': 'cam.jpg',
            'detected_format': 'jpeg',
            'page_count': 1,
            'source_flores': 'eng_Latn',
            'target_lang': 'ta',
            'target_language_name': 'Tamil',
            'domain': 'general',
            'document_type': 'general',
            'doc_category': 'GENERAL_PICTURE',
            'ocr_engine': 'rapidocr_onnx',
            'redacted_pii': true,
            'redacted_count': 0,
            'bytes_stored_on_disk': 0,
            'processing_ms': 35.0,
            'scene_details': <String, dynamic>{
              'scene_summary': 'Street sign pointing to Station Gate 2',
              'actionable_details': 'Platform 2 ahead 50m',
            },
            'raw_text': 'Station Gate 2',
            'markdown': 'Station Gate 2',
            'html': '<article><p>Station Gate 2</p></article>',
            'csv': '',
            'tables': <dynamic>[],
            'fields': <String, dynamic>{},
            'translated_text': 'ரயில் நிலையம் கேட் 2',
            'translated_markdown': 'ரயில் நிலையம் கேட் 2',
            'translated_html': '<article><p>ரயில் நிலையம் கேட் 2</p></article>',
            'translated_csv': '',
            'translated_tables': <dynamic>[],
            'translated_fields': <String, dynamic>{},
            'summary_for_speech': 'ரயில் நிலையம் கேட் 2',
          }),
        ),
        200,
        headers: <String, String>{'content-type': 'application/json; charset=utf-8'},
      );
    });

    final store = AppSettingsStore(
      initialSettings: const AppSettings(
        backendWsUrl: 'https://api.vaanisetu.quantummindnetwork.com',
      ),
      useSharedPreferences: false,
    );
    final bridge = NativeDocFileBridge(
      cameraPickOverride: () async => PickedDocumentFile(
        filename: 'cam.jpg',
        bytes: Uint8List.fromList(<int>[0xFF, 0xD8, 0xFF, 0xE0]),
        mimeType: 'image/jpeg',
      ),
    );

    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme(),
        home: DocumentAiScreen(
          targetMatch: resolver.resolve('Madurai'),
          settingsStore: store,
          offlinePrivacyOnly: false,
          onOpenHometownPicker: () {},
          docClient: DocumentAiClient(httpClient: mockClient),
          fileBridge: bridge,
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const Key('doc_camera_btn')));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('doc_scene_details_card')), findsOneWidget);
    expect(find.textContaining('Station Gate 2'), findsWidgets);
  });

  testWidgets(
      '57. DocumentAiScreen renders friendly message cleanly without raw ClientException on network failure',
      (tester) async {
    final mockClient = MockClient(
      (_) async => throw http.ClientException(
        'Failed to fetch',
        Uri.parse('https://stale.trycloudflare.com/v1/documents/process'),
      ),
    );
    final store = AppSettingsStore(
      initialSettings: const AppSettings(backendWsUrl: 'https://stale.trycloudflare.com'),
      useSharedPreferences: false,
    );
    final bridge = NativeDocFileBridge(
      fileOpenOverride: () async => PickedDocumentFile(
        filename: 'scan.pdf',
        bytes: Uint8List.fromList(utf8.encode('%PDF-1.4 test')),
        mimeType: 'application/pdf',
      ),
    );

    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme(),
        home: DocumentAiScreen(
          targetMatch: resolver.resolve('Kanpur'),
          settingsStore: store,
          offlinePrivacyOnly: false,
          onOpenHometownPicker: () {},
          docClient: DocumentAiClient(httpClient: mockClient),
          fileBridge: bridge,
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const Key('doc_upload_btn')));
    await tester.pumpAndSettle();

    expect(find.textContaining('reconnecting'), findsOneWidget);
    expect(find.textContaining('ClientException'), findsNothing);
    expect(find.textContaining('trycloudflare.com'), findsNothing);
    expect(find.textContaining('?#'), findsNothing);
  });

  test('58. normalizeHttpBaseUri omits empty ?# suffix cleanly', () {
    final normalized = S2SWebSocketClient.normalizeHttpBaseUri(
      'wss://mods-console-cause-defend.trycloudflare.com',
    );
    expect(normalized, isNotNull);
    expect(
      normalized!.replace(path: '/v1/documents/process').toString(),
      'https://mods-console-cause-defend.trycloudflare.com/v1/documents/process',
    );
  });

  testWidgets(
      '59. AppBar Face-to-Face, Settings & Docs lang chip stay strictly inside viewport bounds at 360px to 1440px',
      (tester) async {
    for (final size in const <Size>[
      Size(360, 800),
      Size(768, 1024),
      Size(1280, 800),
      Size(1440, 900),
    ]) {
      tester.view.physicalSize = size;
      tester.view.devicePixelRatio = 1.0;

      final store = AppSettingsStore(useSharedPreferences: false);
      await tester.pumpWidget(
        VaaniSetuApp(
          key: ValueKey<Size>(size),
          initialTabIndex: 1,
          resolver: resolver,
          initialPacks: bundledPacks,
          settingsStore: store,
        ),
      );
      await tester.pumpAndSettle();

      final splitRect = tester.getRect(find.byKey(const Key('split_mode_toggle')));
      final settingsRect = tester.getRect(find.byKey(const Key('open_settings_button')));

      expect(splitRect.left, greaterThanOrEqualTo(0), reason: 'Split left at $size');
      expect(splitRect.right, lessThanOrEqualTo(size.width), reason: 'Split right clip at $size');
      expect(settingsRect.left, greaterThanOrEqualTo(splitRect.right - 0.5),
          reason: 'Settings overlap at $size');
      expect(settingsRect.right, lessThanOrEqualTo(size.width),
          reason: 'Settings right clip at $size');

      // Switch to Docs tab and assert doc_target_lang_chip never clips right edge
      await tester.tap(find.text('Docs').first);
      await tester.pumpAndSettle();

      final docLangRect = tester.getRect(find.byKey(const Key('doc_target_lang_chip')));
      expect(docLangRect.left, greaterThanOrEqualTo(0), reason: 'Doc chip left at $size');
      expect(docLangRect.right, lessThanOrEqualTo(size.width - 4),
          reason: 'Doc chip right clip at $size');
      expect(tester.takeException(), isNull, reason: 'Layout exception at $size');
    }
    addTearDown(tester.view.reset);
  });

  test('60. Non-overlapping PII redaction & placeholder normalizer block double-redaction', () {
    const raw =
        'Email visa@university.edu.my or accounts@sbi.co.in, or UPI raj@okaxis and [REDACTED_EMAIL].';
    final res = DocumentAiClient.redactIndianPii(raw);
    expect(res.count, 3);
    expect(RegExp(r'\[REDACTED_EMAIL\]').allMatches(res.cleanText).length, 3);
    expect(RegExp(r'\[REDACTED_UPI\]').allMatches(res.cleanText).length, 1);

    final normalized = DocumentAiClient.normalizeRedactedTags(
      'कृपया [REDACTED _ EMAIL] @[REDACTED _ EMAIL] पर संपर्क करें',
    );
    expect(normalized, 'कृपया [REDACTED_EMAIL] पर संपर्क करें');
  });

  testWidgets(
      '61. DocumentAiScreen renders formatted Markdown (zero raw #), Side-by-Side, Ask-Doc Q&A & DOCX export',
      (tester) async {
    tester.view.physicalSize = const Size(1440, 900);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    final spyBridge = _SpyDocExportBridge();
    final mockClient = MockClient((request) async {
      if (request.url.path == '/v1/documents/process') {
        return http.Response.bytes(
          utf8.encode(
            jsonEncode(<String, dynamic>{
              'filename': 'visa_guide.pdf',
              'detected_format': 'pdf',
              'page_count': 1,
              'source_flores': 'eng_Latn',
              'target_lang': 'hi',
              'target_language_name': 'Hindi',
              'domain': 'general',
              'document_type': 'govt_notice',
              'doc_category': 'DIGITAL_DOC',
              'ocr_engine': 'pdf_native',
              'redacted_pii': true,
              'redacted_count': 1,
              'bytes_stored_on_disk': 0,
              'processing_ms': 48.0,
              'raw_text': '# Visa Guide\nEmail [REDACTED_EMAIL]\n- Submit passport',
              'markdown': '# Visa Guide\n\nEmail [REDACTED_EMAIL]\n\n- Submit passport',
              'html': '<article><h1>Visa Guide</h1></article>',
              'csv': '',
              'tables': <dynamic>[],
              'fields': <String, dynamic>{},
              'translated_text': 'छात्र वीजा गाइड',
              'translated_markdown':
                  '# छात्र वीजा गाइड\n\nईमेल [REDACTED_EMAIL]\n\n- पासपोर्ट जमा करें',
              'translated_html': '<article><h1>छात्र वीजा गाइड</h1></article>',
              'translated_csv': '',
              'translated_tables': <dynamic>[],
              'translated_fields': <String, dynamic>{},
              'summary_for_speech': 'छात्र वीजा गाइड',
            }),
          ),
          200,
          headers: <String, String>{'content-type': 'application/json; charset=utf-8'},
        );
      }
      if (request.url.path == '/v1/documents/export') {
        return http.Response.bytes(
          <int>[0x50, 0x4B, 0x03, 0x04],
          200,
          headers: <String, String>{'content-type': 'application/octet-stream'},
        );
      }
      if (request.url.path == '/v1/documents/qa') {
        return http.Response.bytes(
          utf8.encode(
            jsonEncode(<String, dynamic>{
              'question': 'What to submit?',
              'target_lang': 'hi',
              'target_language_name': 'Hindi',
              'grounded': true,
              'answer': 'इस दस्तावेज़ के अनुसार: पासपोर्ट जमा करें',
              'answer_source': 'Submit passport',
              'quotes': <String>['Submit passport'],
            }),
          ),
          200,
          headers: <String, String>{'content-type': 'application/json; charset=utf-8'},
        );
      }
      return http.Response('Not Found', 404);
    });

    final store = AppSettingsStore(
      initialSettings: const AppSettings(
        backendWsUrl: 'https://api.vaanisetu.quantummindnetwork.com',
      ),
      useSharedPreferences: false,
    );

    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme(),
        home: DocumentAiScreen(
          targetMatch: resolver.resolve('Kanpur'),
          settingsStore: store,
          offlinePrivacyOnly: false,
          onOpenHometownPicker: () {},
          docClient: DocumentAiClient(httpClient: mockClient),
          fileBridge: spyBridge,
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(store.value.domain, SpeechDomain.general);
    await tester.ensureVisible(find.byKey(const Key('doc_translate_toggle')));
    await tester.tap(find.byKey(const Key('doc_translate_toggle')));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.byKey(const Key('doc_upload_btn')));
    await tester.tap(find.byKey(const Key('doc_upload_btn')));
    await tester.pumpAndSettle();

    // Clean / formatted view removes literal '# ' prefix & preserves [REDACTED_EMAIL]
    expect(find.text('छात्र वीजा गाइड'), findsWidgets);
    expect(find.textContaining('# छात्र वीजा गाइड'), findsNothing);
    expect(find.textContaining('[REDACTED_EMAIL]'), findsWidgets);

    // Switch to Side-by-Side desktop view
    await tester.ensureVisible(find.byKey(const Key('doc_tab_side_by_side')));
    await tester.tap(find.byKey(const Key('doc_tab_side_by_side')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('doc_side_original_pane')), findsOneWidget);
    expect(find.byKey(const Key('doc_side_translated_pane')), findsOneWidget);

    // Download .docx export via server
    await tester.ensureVisible(find.byKey(const Key('doc_download_docx_btn')));
    await tester.tap(find.byKey(const Key('doc_download_docx_btn')));
    await tester.pumpAndSettle();
    expect(spyBridge.savedFilenames.last, 'visa_guide.pdf.hi.docx');
    expect(spyBridge.savedBytes.last, <int>[0x50, 0x4B, 0x03, 0x04]);

    // Ask This Document Q&A
    await tester.ensureVisible(find.byKey(const Key('doc_qa_input')));
    await tester.enterText(find.byKey(const Key('doc_qa_input')), 'What to submit?');
    await tester.tap(find.byKey(const Key('doc_qa_ask_btn')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('doc_qa_answer_card')), findsOneWidget);
    expect(find.textContaining('पासपोर्ट जमा करें'), findsWidgets);
    expect(tester.takeException(), isNull);
  });

  testWidgets('62. DocumentAiScreen offline Ask-This-Document & Print HTML export fit 360x800 cleanly',
      (tester) async {
    tester.view.physicalSize = const Size(360, 800);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    final spyBridge = _SpyDocExportBridge();
    final store = AppSettingsStore(useSharedPreferences: false);

    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme(),
        home: DocumentAiScreen(
          targetMatch: resolver.resolve('Kanpur'),
          settingsStore: store,
          offlinePrivacyOnly: false,
          onOpenHometownPicker: () {},
          fileBridge: spyBridge,
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.ensureVisible(find.byKey(const Key('doc_sample_card_rail_circular')));
    await tester.tap(find.byKey(const Key('doc_sample_card_rail_circular')));
    await tester.pumpAndSettle();

    await tester.ensureVisible(find.byKey(const Key('doc_download_html_btn')));
    await tester.tap(find.byKey(const Key('doc_download_html_btn')));
    await tester.pumpAndSettle();
    expect(spyBridge.savedFilenames.last, endsWith('.print.html'));

    await tester.ensureVisible(find.byKey(const Key('doc_qa_input')));
    await tester.enterText(find.byKey(const Key('doc_qa_input')), 'Swarna Shatabdi platform');
    await tester.tap(find.byKey(const Key('doc_qa_ask_btn')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('doc_qa_answer_card')), findsOneWidget);
    expect(find.textContaining('12004'), findsWidgets);
    expect(tester.takeException(), isNull);
  });

  test(
      '63. AppSettingsStore.resolveRemoteRuntimeConfig resolves empty URL, auto-heals stale trycloudflare, and preserves custom/query URLs',
      () async {
    Future<String?> fakeFetcher(Uri uri) async {
      if (uri.path == '/runtime-config.json') {
        return jsonEncode(<String, Object?>{
          'backend_ws_url': 'wss://live-fresh.trycloudflare.com',
          'ephemeral_tunnel': true,
          'source': 'cloudflare_kv',
        });
      }
      return null;
    }

    // 1. Empty initial URL auto-discovers live backend when opened on canonical URL.
    final emptyStore = AppSettingsStore(
      useSharedPreferences: false,
      autoResolveRuntimeConfig: true,
      runtimeConfigFetcher: fakeFetcher,
    );
    final updatedEmpty = await emptyStore.resolveRemoteRuntimeConfig(
      overrideBaseUri: Uri.parse('https://vaanisetu.pages.dev/'),
    );
    expect(updatedEmpty, isTrue);
    expect(emptyStore.value.backendWsUrl, 'wss://live-fresh.trycloudflare.com');

    // 2. Stale *.trycloudflare.com URL auto-heals to the active KV tunnel.
    final staleStore = AppSettingsStore(
      initialSettings: const AppSettings(backendWsUrl: 'wss://old-dead.trycloudflare.com'),
      useSharedPreferences: false,
      autoResolveRuntimeConfig: true,
      runtimeConfigFetcher: fakeFetcher,
    );
    final updatedStale = await staleStore.resolveRemoteRuntimeConfig(
      overrideBaseUri: Uri.parse('https://vaanisetu.pages.dev/'),
    );
    expect(updatedStale, isTrue);
    expect(staleStore.value.backendWsUrl, 'wss://live-fresh.trycloudflare.com');

    // 3. Explicit custom permanent server URL is never overwritten.
    final customStore = AppSettingsStore(
      initialSettings: const AppSettings(backendWsUrl: 'wss://api.vaanisetu.quantummindnetwork.com'),
      useSharedPreferences: false,
      autoResolveRuntimeConfig: true,
      runtimeConfigFetcher: fakeFetcher,
    );
    final updatedCustom = await customStore.resolveRemoteRuntimeConfig(
      overrideBaseUri: Uri.parse('https://vaanisetu.pages.dev/'),
    );
    expect(updatedCustom, isFalse);
    expect(customStore.value.backendWsUrl, 'wss://api.vaanisetu.quantummindnetwork.com');

    // 4. Explicit ?backend= URL parameter wins over remote KV config.
    final queryStore = AppSettingsStore(
      initialSettings: const AppSettings(backendWsUrl: 'wss://explicit-param.trycloudflare.com'),
      useSharedPreferences: false,
      autoResolveRuntimeConfig: true,
      runtimeConfigFetcher: fakeFetcher,
    );
    final updatedQuery = await queryStore.resolveRemoteRuntimeConfig(
      overrideBaseUri:
          Uri.parse('https://vaanisetu.pages.dev/?backend=wss://explicit-param.trycloudflare.com'),
    );
    expect(updatedQuery, isFalse);
    expect(queryStore.value.backendWsUrl, 'wss://explicit-param.trycloudflare.com');

    // 5. Runtime-config-managed permanent backends (e.g. Modal <-> RTX) stay auto-switchable,
    // while explicit user Settings edits become manual and are protected.
    var kvTarget = 'wss://ankitsr--vaanisetu-s2s.modal.run';
    final managedStore = AppSettingsStore(
      useSharedPreferences: false,
      autoResolveRuntimeConfig: true,
      runtimeConfigFetcher: (uri) async => jsonEncode(<String, Object?>{
        'backend_ws_url': kvTarget,
      }),
    );
    await managedStore.resolveRemoteRuntimeConfig(
      overrideBaseUri: Uri.parse('https://vaanisetu.pages.dev/'),
    );
    expect(managedStore.value.backendWsUrl, 'wss://ankitsr--vaanisetu-s2s.modal.run');
    expect(managedStore.isBackendManagedByRuntimeConfig, isTrue);

    kvTarget = 'wss://new-pitch-demo.trycloudflare.com';
    final updatedToNewKv = await managedStore.resolveRemoteRuntimeConfig(
      overrideBaseUri: Uri.parse('https://vaanisetu.pages.dev/'),
    );
    expect(updatedToNewKv, isTrue);
    expect(managedStore.value.backendWsUrl, 'wss://new-pitch-demo.trycloudflare.com');

    await managedStore.update(
      managedStore.value.copyWith(backendWsUrl: 'wss://user-private-onprem.example.com'),
    );
    expect(managedStore.isBackendManagedByRuntimeConfig, isFalse);
    kvTarget = 'wss://should-not-overwrite.trycloudflare.com';
    final overwritten = await managedStore.resolveRemoteRuntimeConfig(
      overrideBaseUri: Uri.parse('https://vaanisetu.pages.dev/'),
    );
    expect(overwritten, isFalse);
    expect(managedStore.value.backendWsUrl, 'wss://user-private-onprem.example.com');
  });

  testWidgets('64. TranslatorScreen auto-heals expired cached trycloudflare URL via runtime-config',
      (tester) async {
    final store = AppSettingsStore(
      initialSettings: const AppSettings(backendWsUrl: 'wss://old-expired.trycloudflare.com'),
      useSharedPreferences: false,
      autoResolveRuntimeConfig: true,
      runtimeConfigFetcher: (_) async => jsonEncode(<String, Object?>{
        'backend_ws_url': 'wss://live-restarted.trycloudflare.com',
        'ephemeral_tunnel': true,
      }),
    );
    const router = HardwareRouter();
    final target = resolver.resolve('Kanpur');
    final probedUrls = <String>[];

    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme(),
        home: TranslatorScreen(
          targetMatch: target,
          routingDecision: router.selectTier(const DeviceTelemetry(
            totalRamGb: 6.0,
            freeRamGb: 2.6,
            freeStorageGb: 8.0,
            targetLang: 'hi',
          )),
          offlinePrivacyOnly: false,
          onOfflinePrivacyChanged: (_) {},
          onOpenHometownPicker: () {},
          settingsStore: store,
          warmupRetryDelays: const <Duration>[Duration(milliseconds: 5)],
          warmupProbe: (url, {apiKey}) async {
            probedUrls.add(url);
            if (url.contains('live-restarted.trycloudflare.com')) {
              return const HealthProbeResult(reachable: true, rttMs: 42, brand: 'VaaniSetu');
            }
            return const HealthProbeResult(reachable: false, error: '530 Tunnel expired');
          },
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(store.value.backendWsUrl, 'wss://live-restarted.trycloudflare.com');
    expect(probedUrls, contains('wss://old-expired.trycloudflare.com'));
    expect(probedUrls, contains('wss://live-restarted.trycloudflare.com'));
    expect(find.textContaining('Live AI Ready'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets(
      '65. DocumentAiScreen renders Page-First triage, interactive bbox overlay & Key-Value jump',
      (tester) async {
    tester.view.physicalSize = const Size(1280, 900);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    final store = AppSettingsStore(useSharedPreferences: false);
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme(),
        home: DocumentAiScreen(
          targetMatch: resolver.resolve('Kanpur'),
          settingsStore: store,
          offlinePrivacyOnly: false,
          onOpenHometownPicker: () {},
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.ensureVisible(find.byKey(const Key('doc_sample_card_opd_rx')));
    await tester.tap(find.byKey(const Key('doc_sample_card_opd_rx')));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('doc_source_grounding_panel')), findsOneWidget);
    expect(find.byKey(const Key('doc_source_preview_canvas')), findsOneWidget);
    expect(find.byKey(const Key('doc_page_triage_bar')), findsOneWidget);
    expect(find.byKey(const Key('doc_selected_bbox_detail')), findsOneWidget);

    if (find.byKey(const Key('doc_bbox_chip_1')).evaluate().isNotEmpty) {
      await tester.ensureVisible(find.byKey(const Key('doc_bbox_chip_1')));
      await tester.tap(find.byKey(const Key('doc_bbox_chip_1')));
      await tester.pumpAndSettle();
    }

    await tester.ensureVisible(find.byKey(const Key('doc_toggle_preview_btn')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('doc_toggle_preview_btn')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('doc_source_preview_canvas')), findsNothing);
    expect(find.text('Show Preview'), findsOneWidget);

    await tester.ensureVisible(find.byKey(const Key('doc_toggle_preview_btn')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('doc_toggle_preview_btn')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('doc_source_preview_canvas')), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets(
      '66. S2SWebSocketClient.translateAudioFile multipart roundtrip & TranslatorScreen Voice Note CTA',
      (tester) async {
    tester.view.physicalSize = const Size(1280, 900);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    final fakeWav = Uint8List.fromList(<int>[
      0x52, 0x49, 0x46, 0x46, 0x24, 0x00, 0x00, 0x00, 0x57, 0x41, 0x56, 0x45,
      0x66, 0x6d, 0x74, 0x20, 0x10, 0x00, 0x00, 0x00, 0x01, 0x00, 0x01, 0x00,
      0x80, 0x3e, 0x00, 0x00, 0x00, 0x7d, 0x00, 0x00, 0x02, 0x00, 0x10, 0x00,
      0x64, 0x61, 0x74, 0x61, 0x04, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    ]);
    final mockHttp = MockClient((req) async {
      expect(req.url.path, '/v1/s2s/translate-audio');
      expect(req.headers['X-API-Key'], 'unit-secret');
      return http.Response.bytes(
        utf8.encode(
          jsonEncode(<String, Object?>{
            'filename': 'whatsapp_note.ogg',
            'src_lang': 'en',
            'tgt_lang': 'ta',
            'asr_text': 'Where is the OPD counter?',
            'translated_text': 'ओपीडी काउंटर कहाँ है?',
            'audio_b64': base64Encode(fakeWav),
            'sample_rate': 24000,
            'duration_sec': 1.2,
            'total_ms': 310.0,
          }),
        ),
        200,
        headers: const <String, String>{'content-type': 'application/json; charset=utf-8'},
      );
    });
    final apiRes = await S2SWebSocketClient.translateAudioFile(
      baseUrl: 'wss://demo.vaanisetu.example',
      bytes: fakeWav,
      filename: 'whatsapp_note.ogg',
      targetLang: 'ta',
      apiKey: 'unit-secret',
      client: mockHttp,
    );
    expect(apiRes.asrText, 'Where is the OPD counter?');
    expect(apiRes.translatedText, 'ओपीडी काउंटर कहाँ है?');
    expect(apiRes.audioBytes.sublist(0, 4), <int>[0x52, 0x49, 0x46, 0x46]);

    final store = AppSettingsStore(
      useSharedPreferences: false,
      initialSettings: const AppSettings(backendWsUrl: 'wss://demo.vaanisetu.example'),
    );
    final spyShare = _SpyOsShareBridge(
      pickedAudio: PickedAudioFile(
        filename: 'whatsapp_note.ogg',
        mimeType: 'audio/ogg',
        bytes: fakeWav,
      ),
    );
    const router = HardwareRouter();
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme(),
        home: TranslatorScreen(
          targetMatch: resolver.resolve('Kanpur'),
          routingDecision: router.selectTier(const DeviceTelemetry(
            totalRamGb: 6.0,
            freeRamGb: 2.8,
            freeStorageGb: 8.0,
            targetLang: 'hi',
          )),
          offlinePrivacyOnly: false,
          onOfflinePrivacyChanged: (_) {},
          onOpenHometownPicker: () {},
          settingsStore: store,
          osShareBridge: spyShare,
          warmupProbe: (url, {apiKey}) async =>
              const HealthProbeResult(reachable: true, rttMs: 25, brand: 'VaaniSetu'),
          voiceNoteTranslator: (bytes, filename, target, {required tone, required domain}) async =>
              VoiceNoteTranslationResult(
            filename: filename,
            srcLang: 'en',
            tgtLang: target.language.code,
            asrText: 'Please take paracetamol after meals',
            translatedText: 'कृपया भोजन के बाद पैरासिटामोल लें',
            audioBytes: fakeWav,
            sampleRate: 24000,
            durationSec: 1.5,
            totalMs: 280.0,
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.ensureVisible(find.byKey(const Key('hero_translate_voice_note_button')));
    await tester.tap(find.byKey(const Key('hero_translate_voice_note_button')));
    await tester.pumpAndSettle();

    expect(find.textContaining('Please take paracetamol after meals'), findsOneWidget);
    expect(find.textContaining('कृपया भोजन के बाद पैरासिटामोल लें'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('67. HometownPickerScreen Hear Welcome Guide plays audio chime & renders greeting',
      (tester) async {
    tester.view.physicalSize = const Size(390, 844);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    final spyBridge = _SpyWebAudioBridge();
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme(),
        home: Scaffold(
          body: HometownPickerScreen(
            resolver: resolver,
            initialSelection: resolver.resolve('Madurai'),
            onTargetSelected: (_) {},
            audioBridge: spyBridge,
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.dragUntilVisible(
      find.byKey(const Key('hometown_welcome_guide_btn')),
      find.byType(CustomScrollView),
      const Offset(0, -250),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('hometown_welcome_guide_btn')));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('hometown_welcome_banner')), findsOneWidget);
    expect(spyBridge.unlockCalls, greaterThanOrEqualTo(1));
    expect(spyBridge.playCalls, greaterThanOrEqualTo(1));
    expect(spyBridge.lastPcm, isNotNull);
    expect(tester.takeException(), isNull);
  });

  testWidgets('68. VaaniSetuApp dispatches Android OS ACTION_SEND & ACTION_PROCESS_TEXT intents',
      (tester) async {
    tester.view.physicalSize = const Size(1280, 900);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(
      const MethodChannel('com.quantummindnetwork.vaanisetu/os_intents'),
      (call) async {
        if (call.method == 'consumeInitialIntent') {
          return <String, Object?>{
            'kind': 'text',
            'mimeType': 'text/plain',
            'filename': 'selected_text.txt',
            'text': 'Doctor consultation starts at 9 AM',
          };
        }
        return null;
      },
    );
    addTearDown(() {
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(
        const MethodChannel('com.quantummindnetwork.vaanisetu/os_intents'),
        null,
      );
    });

    final nativeBridge = NativeOsShareBridge();
    final store = AppSettingsStore(useSharedPreferences: false);
    await tester.pumpWidget(
      VaaniSetuApp(
        initialTabIndex: 1,
        resolver: resolver,
        settingsStore: store,
        osShareBridge: nativeBridge,
      ),
    );
    await tester.pumpAndSettle();

    expect(find.textContaining('Doctor consultation starts at 9 AM'), findsWidgets);
    expect(tester.takeException(), isNull);
  });

  testWidgets(
      '69. Desktop Dark Mode Speak AppBar actions, Guide Strip contrast & single-line Voice Note CTA render cleanly',
      (tester) async {
    tester.view.physicalSize = const Size(1440, 900);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    final store = AppSettingsStore(
      useSharedPreferences: false,
      initialSettings: const AppSettings(themeMode: ThemeMode.dark),
    );
    await tester.pumpWidget(
      VaaniSetuApp(
        initialTabIndex: 1,
        resolver: resolver,
        initialPacks: bundledPacks,
        settingsStore: store,
      ),
    );
    await tester.pumpAndSettle();

    final splitFinder = find.byKey(const Key('split_mode_toggle'));
    final settingsFinder = find.byKey(const Key('open_settings_button'));
    expect(splitFinder, findsOneWidget);
    expect(settingsFinder, findsOneWidget);
    final splitRect = tester.getRect(splitFinder);
    final settingsRect = tester.getRect(settingsFinder);
    expect(splitRect.right, lessThanOrEqualTo(1440));
    expect(settingsRect.right, lessThanOrEqualTo(1440));

    final guideContainer = tester.widget<Container>(find.byKey(const Key('s2s_guide_strip')));
    final decoration = guideContainer.decoration! as BoxDecoration;
    expect(decoration.color, const Color(0xFF431E0C));

    final voiceBtnText = tester.widget<Text>(
      find.descendant(
        of: find.byKey(const Key('hero_translate_voice_note_button')),
        matching: find.text('Translate Voice Note'),
      ),
    );
    expect(voiceBtnText.maxLines, 1);
    expect(tester.takeException(), isNull);
  });

  testWidgets(
      '70. Docs Empty Workbench & 12-Template Picker switch smoothly into Extract with Aadhaar schema',
      (tester) async {
    tester.view.physicalSize = const Size(1280, 900);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    final store = AppSettingsStore(useSharedPreferences: false);
    final match = resolver.resolve('Kanpur');
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.darkTheme(),
        home: DocumentAiScreen(
          targetMatch: match,
          settingsStore: store,
          offlinePrivacyOnly: true,
          onOpenHometownPicker: () {},
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('doc_empty_workbench')), findsOneWidget);
    expect(find.byKey(const Key('doc_templates_grid')), findsOneWidget);
    expect(find.byKey(const Key('doc_tpl_card_aadhaar_kyc')), findsOneWidget);
    expect(find.byKey(const Key('doc_tpl_card_upi_receipt')), findsOneWidget);

    await tester.ensureVisible(find.byKey(const Key('doc_tpl_card_aadhaar_kyc')));
    await tester.tap(find.byKey(const Key('doc_tpl_card_aadhaar_kyc')));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('doc_extract_config_panel')), findsOneWidget);
    expect(find.byKey(const Key('doc_schema_field_chip_aadhaar_number')), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets(
      '71. Extract Studio allows custom field addition, shows null for absent fields & exports .xlsx cleanly',
      (tester) async {
    tester.view.physicalSize = const Size(1280, 900);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    final spyBridge = _SpyDocExportBridge();
    final store = AppSettingsStore(useSharedPreferences: false);
    final match = resolver.resolve('Kanpur');
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme(),
        home: DocumentAiScreen(
          targetMatch: match,
          settingsStore: store,
          offlinePrivacyOnly: true,
          fileBridge: spyBridge,
          onOpenHometownPicker: () {},
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const Key('doc_task_extract')));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('doc_add_field_btn')), findsOneWidget);
    await tester.ensureVisible(find.byKey(const Key('doc_sample_card_gst_invoice')));
    await tester.tap(find.byKey(const Key('doc_sample_card_gst_invoice')));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('doc_extract_result_card')), findsOneWidget);
    expect(find.byKey(const Key('doc_extract_val_gstin_buyer')), findsOneWidget);

    // Offline xlsx triggers clear notice without crashing when no live backend configured
    await tester.ensureVisible(find.byKey(const Key('doc_extract_xlsx_btn')));
    await tester.tap(find.byKey(const Key('doc_extract_xlsx_btn')));
    await tester.pumpAndSettle();
    expect(find.textContaining('Connect Live AI Server'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets(
      '72. Classify & Split Studio process sample bundle & chain Segment 1 into Extract cleanly',
      (tester) async {
    tester.view.physicalSize = const Size(1280, 900);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    final store = AppSettingsStore(useSharedPreferences: false);
    final match = resolver.resolve('Kanpur');
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme(),
        home: DocumentAiScreen(
          targetMatch: match,
          settingsStore: store,
          offlinePrivacyOnly: true,
          onOpenHometownPicker: () {},
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const Key('doc_task_classify')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('doc_classify_config_panel')), findsOneWidget);
    await tester.tap(find.byKey(const Key('doc_sample_card_opd_rx')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('doc_classify_result_card')), findsOneWidget);

    await tester.ensureVisible(find.byKey(const Key('doc_task_split')));
    await tester.tap(find.byKey(const Key('doc_task_split')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('doc_split_config_panel')), findsOneWidget);

    await tester.tap(find.byKey(const Key('doc_run_sample_bundle_btn')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('doc_split_result_card')), findsOneWidget);
    expect(find.byKey(const Key('doc_split_seg_1')), findsOneWidget);
    expect(find.byKey(const Key('doc_split_extract_seg_1')), findsOneWidget);

    await tester.ensureVisible(find.byKey(const Key('doc_split_extract_seg_1')));
    await tester.tap(find.byKey(const Key('doc_split_extract_seg_1')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('doc_extract_result_card')), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets(
      '73. Batch Translate multi-language Studio & Parse inline editing work seamlessly without overflow',
      (tester) async {
    tester.view.physicalSize = const Size(1280, 900);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    final store = AppSettingsStore(useSharedPreferences: false);
    final match = resolver.resolve('Kanpur');
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme(),
        home: DocumentAiScreen(
          targetMatch: match,
          settingsStore: store,
          offlinePrivacyOnly: true,
          onOpenHometownPicker: () {},
        ),
      ),
    );
    await tester.pumpAndSettle();

    // Parse inline editor & .xlsx export button check
    await tester.tap(find.byKey(const Key('doc_sample_card_opd_rx')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('doc_download_xlsx_btn')), findsOneWidget);
    await tester.ensureVisible(find.byKey(const Key('doc_edit_mode_btn')));
    await tester.tap(find.byKey(const Key('doc_edit_mode_btn')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('doc_inline_editor')), findsOneWidget);

    // Switch to multi-language Translate task
    await tester.ensureVisible(find.byKey(const Key('doc_task_translate')));
    await tester.tap(find.byKey(const Key('doc_task_translate')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('doc_translate_batch_panel')), findsOneWidget);
    await tester.tap(find.byKey(const Key('doc_batch_lang_bn')));
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const Key('doc_sample_card_gst_invoice')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('doc_batch_translate_result_card')), findsOneWidget);
    expect(find.byKey(const Key('doc_batch_view_bn')), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets(
      '74. View API Code modal & History sheet render with 0 overflow across 360x800 & 1440x900',
      (tester) async {
    for (final size in const <Size>[Size(360, 800), Size(1440, 900)]) {
      tester.view.physicalSize = size;
      tester.view.devicePixelRatio = 1.0;

      final store = AppSettingsStore(useSharedPreferences: false);
      final match = resolver.resolve('Kanpur');
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.darkTheme(),
          home: DocumentAiScreen(
            key: ValueKey<Size>(size),
            targetMatch: match,
            settingsStore: store,
            offlinePrivacyOnly: true,
            onOpenHometownPicker: () {},
          ),
        ),
      );
      await tester.pumpAndSettle();

      await tester.ensureVisible(find.byKey(const Key('doc_view_api_code_btn')));
      await tester.tap(find.byKey(const Key('doc_view_api_code_btn')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('doc_api_code_modal')), findsOneWidget);
      await tester.tap(find.text('Close'));
      await tester.pumpAndSettle();

      await tester.ensureVisible(find.byKey(const Key('doc_history_btn')));
      await tester.tap(find.byKey(const Key('doc_history_btn')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('doc_history_sheet')), findsOneWidget);
      Navigator.of(tester.element(find.byKey(const Key('doc_history_sheet')))).pop();
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
    }
    addTearDown(tester.view.reset);
  });

  test('75. AsrOutputMode 5 modes & Visuals3dMode parse cleanly', () {
    expect(AsrOutputMode.values.length, 5);
    expect(AsrOutputMode.fromApi('verbatim'), AsrOutputMode.verbatim);
    expect(AsrOutputMode.fromApi('translit'), AsrOutputMode.translit);
    expect(AsrOutputMode.fromApi('codemix'), AsrOutputMode.codemix);
    expect(AsrOutputMode.fromApi('unknown'), AsrOutputMode.transcribe);
    expect(Visuals3dMode.fromApi('lite'), Visuals3dMode.lite);
    expect(Visuals3dMode.fromApi('on'), Visuals3dMode.on);
  });

  test('76. S2SWebSocketClient passes asr_mode in stream URI & config frames', () {
    final uri = S2SWebSocketClient.buildStreamUri(
      baseUrl: 'https://demo.vaanisetu.pages.dev',
      targetLang: 'ta',
      asrMode: 'translit',
    );
    expect(uri.queryParameters['asr_mode'], 'translit');

    final transport = MockS2STransport();
    final client = S2SWebSocketClient(transport: transport);
    client.sendConfig(targetLang: 'ta', asrMode: 'codemix');
    final sent = jsonDecode(transport.sentTextFrames.last) as Map<String, dynamic>;
    expect(sent['asr_mode'], 'codemix');
    client.dispose();
  });

  test('77. PlatformStudioClient calls own-model registry, auto-build & TRAI campaigns', () async {
    final mockHttp = MockClient((req) async {
      if (req.url.path == '/api/v1/models/registry') {
        return http.Response(
          jsonEncode(<String, dynamic>{
            'sovereign_own_models': true,
            'third_party_ai_proxies': 0,
            'model_count': 8,
            'models': const <dynamic>[],
          }),
          200,
        );
      }
      if (req.url.path == '/api/v1/agents') {
        return http.Response(
          jsonEncode(<String, dynamic>{
            'agents': <Map<String, dynamic>>[
              <String, dynamic>{'agent_id': 'agent_hospital_opd', 'name': 'Hospital OPD'},
            ],
          }),
          200,
        );
      }
      if (req.url.path == '/api/v1/agents/auto-build') {
        return http.Response(
          jsonEncode(<String, dynamic>{
            'agent': <String, dynamic>{'agent_id': 'agent_new', 'name': 'New Agent'},
          }),
          200,
        );
      }
      if (req.url.path == '/api/v1/campaigns') {
        return http.Response(
          jsonEncode(<String, dynamic>{
            'campaign': <String, dynamic>{'campaign_id': 'cmp_1', 'status': 'queued'},
          }),
          200,
        );
      }
      if (req.url.path == '/api/v1/campaigns/cmp_1/start') {
        return http.Response(
          jsonEncode(<String, dynamic>{
            'campaign': <String, dynamic>{'campaign_id': 'cmp_1', 'status': 'completed'},
          }),
          200,
        );
      }
      if (req.url.path == '/api/v1/campaigns/cmp_1/executions') {
        return http.Response(
          jsonEncode(<String, dynamic>{
            'campaign_id': 'cmp_1',
            'status': 'completed',
            'executions': const <dynamic>[],
          }),
          200,
        );
      }
      return http.Response('{}', 200);
    });

    final reg = await PlatformStudioClient.fetchModelRegistry(
      'https://backend.example.com',
      client: mockHttp,
    );
    expect(reg['third_party_ai_proxies'], 0);

    final agents = await PlatformStudioClient.listAgents(
      'https://backend.example.com',
      client: mockHttp,
    );
    expect(agents.first['agent_id'], 'agent_hospital_opd');

    final built = await PlatformStudioClient.autoBuildAgent(
      'https://backend.example.com',
      description: 'Hospital OPD Lucknow',
      client: mockHttp,
    );
    expect(built['agent_id'], 'agent_new');

    final cmp = await PlatformStudioClient.createAndStartCampaign(
      'https://backend.example.com',
      name: 'Morning Run',
      agentId: 'agent_hospital_opd',
      provider: 'browser_webrtc',
      csvContent: 'phone,name\n+919876543210,Asha\n',
      client: mockHttp,
    );
    expect(cmp['status'], 'completed');
  });

  testWidgets('78. TranslatorScreen cycles ASR output mode & 3D Orb vs Lite 2D cleanly',
      (tester) async {
    final store = AppSettingsStore(useSharedPreferences: false);
    final target = resolver.resolve('Madurai');
    await tester.pumpWidget(
      MaterialApp(
        home: TranslatorScreen(
          targetMatch: target,
          routingDecision: const RoutingDecision(
            tier: ExecutionTier.CLOUD_STREAMING,
            reason: 'Cloud GPU',
            asrBackend: 'IndicConformer',
            mtBackend: 'IndicTrans2-CT2',
            ttsBackend: 'Mithi-v1',
            vadBackend: 'Silero-VAD',
            edgeReady: false,
            failoverActive: false,
          ),
          offlinePrivacyOnly: false,
          onOfflinePrivacyChanged: (_) {},
          onOpenHometownPicker: () {},
          settingsStore: store,
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('acoustic_orb_3d_widget')), findsOneWidget);
    expect(find.textContaining('Mode: S2S Translate'), findsOneWidget);
    await tester.tap(find.byKey(const Key('asr_mode_chip')));
    await tester.pumpAndSettle();
    expect(store.value.asrMode, AsrOutputMode.verbatim);

    expect(find.text('3D Orb'), findsOneWidget);
    await tester.tap(find.byKey(const Key('visuals_3d_chip')));
    await tester.pumpAndSettle();
    expect(store.value.visuals3dMode, Visuals3dMode.lite);
    expect(find.text('Lite 2D'), findsOneWidget);
  });

  testWidgets('79. VoiceAgentStudioScreen renders 4 Indian templates & all 4 tabs cleanly',
      (tester) async {
    final store = AppSettingsStore(useSharedPreferences: false);
    final spyAudio = _SpyWebAudioBridge();
    await tester.pumpWidget(
      MaterialApp(
        home: VoiceAgentStudioScreen(
          targetMatch: resolver.resolve('Lucknow'),
          settingsStore: store,
          audioBridge: spyAudio,
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Hospital OPD & Follow-Up Desk'), findsOneWidget);
    expect(find.text('BFSI EMI Reminder (TRAI Compliant)'), findsOneWidget);
    await tester.tap(find.text('Visual Graph'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Test Call & Campaigns'));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('launch_campaign_button')), findsOneWidget);
    await tester.tap(find.text('Insights & A/B Verify'));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('ab_verify_button')), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('80. ContentStudioScreen renders Voice Personas, Translate & Own-Model Playground',
      (tester) async {
    final store = AppSettingsStore(useSharedPreferences: false);
    final spyAudio = _SpyWebAudioBridge();
    await tester.pumpWidget(
      MaterialApp(
        home: ContentStudioScreen(
          targetMatch: resolver.resolve('Madurai'),
          settingsStore: store,
          audioBridge: spyAudio,
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('studio_persona_charvi')), findsOneWidget);
    expect(find.byKey(const Key('studio_tts_preview_button')), findsOneWidget);

    await tester.tap(find.text('Translate & Translit'));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('studio_run_translate_button')), findsOneWidget);

    await tester.tap(find.text('Own-Model Playground'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Zero SaaS Proxies'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('81. AcousticOrb3D renders 22-node constellation CustomPaint cleanly in Lite mode',
      (tester) async {
    await tester.pumpWidget(
      const MaterialApp(
        home: Scaffold(
          body: Center(
            child: AcousticOrb3D(
              orbState: 'speaking',
              amplitude: 0.72,
              liteMode: true,
              size: 84,
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.byType(AcousticOrb3D), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('82. Desktop 7-destination NavigationRail switches Home, Speak, Docs, Agents, Studio, Hometown, Packs',
      (tester) async {
    tester.view.physicalSize = const Size(1280, 800);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    await tester.pumpWidget(
      VaaniSetuApp(
        initialTabIndex: 6,
        resolver: resolver,
        initialPacks: bundledPacks,
        settingsStore: AppSettingsStore(useSharedPreferences: false),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byType(HomeShowcaseScreen), findsOneWidget);
    for (final label in const <String>[
      'Speak',
      'Docs',
      'Agents',
      'Studio',
      'Hometown',
      'Packs',
      'Home',
    ]) {
      await tester.tap(find.text(label).first);
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull, reason: 'Failed tab $label');
    }
  });

  testWidgets('83. Mobile NavigationBar shows Home, Speak, Docs, Agents, More modal cleanly',
      (tester) async {
    tester.view.physicalSize = const Size(390, 844);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    await tester.pumpWidget(
      VaaniSetuApp(
        initialTabIndex: 6,
        resolver: resolver,
        initialPacks: bundledPacks,
        settingsStore: AppSettingsStore(useSharedPreferences: false),
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.text('Agents').first);
    await tester.pumpAndSettle();
    expect(find.text('Auto-Build Own-Model Voice Agent'), findsOneWidget);

    await tester.tap(find.text('More').first);
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('more_sheet_studio')), findsOneWidget);
    expect(find.byKey(const Key('more_sheet_hometown')), findsOneWidget);
    expect(find.byKey(const Key('more_sheet_packs')), findsOneWidget);
    await tester.tap(find.byKey(const Key('more_sheet_studio')));
    await tester.pumpAndSettle();
    expect(find.textContaining('Content Studio'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  test('84. AppSettingsStore syncSpeechPreferencesRemote sends PUT JSON cleanly', () async {
    final store = AppSettingsStore(useSharedPreferences: false);
    await store.update(
      store.value.copyWith(
        backendWsUrl: 'https://api.vaanisetu.example',
        asrMode: AsrOutputMode.codemix,
        voicePersona: 'satvik',
        visuals3dMode: Visuals3dMode.lite,
      ),
    );
    String? methodSeen;
    Map<String, dynamic>? bodySeen;
    final mockHttp = MockClient((req) async {
      methodSeen = req.method;
      bodySeen = jsonDecode(req.body) as Map<String, dynamic>;
      return http.Response('{"ok":true}', 200);
    });
    await store.syncSpeechPreferencesRemote(client: mockHttp);
    expect(methodSeen, 'PUT');
    expect(bodySeen?['asr_mode'], 'codemix');
    expect(bodySeen?['voice_persona'], 'satvik');
    expect(bodySeen?['visuals_3d_mode'], 'lite');
  });

  test('85. PlatformStudioClient fetchStudioVoices & previewTtsAudio work via MockClient', () async {
    final mockHttp = MockClient((req) async {
      if (req.url.path == '/api/v1/studio/voices') {
        return http.Response(
          jsonEncode(<String, dynamic>{'bytes_stored_on_disk': 0, 'personas': const []}),
          200,
        );
      }
      if (req.url.path == '/api/v1/studio/tts-preview') {
        return http.Response.bytes(Uint8List.fromList(<int>[82, 73, 70, 70, 0, 0]), 200);
      }
      return http.Response('{}', 200);
    });
    final voices = await PlatformStudioClient.fetchStudioVoices(
      'https://api.vaanisetu.example',
      client: mockHttp,
    );
    expect(voices['bytes_stored_on_disk'], 0);
    final wav = await PlatformStudioClient.previewTtsAudio(
      'https://api.vaanisetu.example',
      text: 'Hello India',
      targetLang: 'hi',
      client: mockHttp,
    );
    expect(wav.take(4).toList(), <int>[82, 73, 70, 70]);
  });

  testWidgets('86. Default VaaniSetuApp launches onto HomeShowcaseScreen with Calculator, Industry & SDK tabs',
      (tester) async {
    tester.view.physicalSize = const Size(1440, 900);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    await tester.pumpWidget(
      VaaniSetuApp(
        key: const Key('default_home_app'),
        resolver: resolver,
        initialPacks: bundledPacks,
        settingsStore: AppSettingsStore(useSharedPreferences: false),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byType(HomeShowcaseScreen), findsOneWidget);
    expect(find.textContaining('Sovereign Voice & Document AI'), findsOneWidget);
    expect(find.byKey(const Key('home_savings_slider')), findsOneWidget);

    // Switch industry & SDK tabs cleanly (scroll down into Bento viewport first)
    await tester.ensureVisible(find.text('BFSI & Collections'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('BFSI & Collections'));
    await tester.pumpAndSettle();
    expect(find.textContaining('TRAI-Guarded EMI Reminders'), findsOneWidget);

    await tester.ensureVisible(find.text('JavaScript'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('JavaScript'));
    await tester.pumpAndSettle();
    expect(find.textContaining('/v1/s2s/stream'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('87. VoiceAgentStudio AppBar status badge never clips at 360px or 1280px',
      (tester) async {
    for (final width in const <double>[360, 1280]) {
      tester.view.physicalSize = Size(width, 820);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);

      await tester.pumpWidget(
        MaterialApp(
          home: VoiceAgentStudioScreen(
            targetMatch: resolver.resolve('Lucknow'),
            settingsStore: AppSettingsStore(useSharedPreferences: false),
          ),
        ),
      );
      await tester.pumpAndSettle();

      final badgeRect = tester.getRect(find.byKey(const Key('agent_status_badge')));
      expect(badgeRect.left, greaterThanOrEqualTo(0));
      expect(badgeRect.right, lessThanOrEqualTo(width - 2),
          reason: 'Badge clipped at width $width');
      expect(tester.takeException(), isNull);
    }
  });

  testWidgets('88. VoiceAgentStudio Insights tab renders rich KPIs & Stage Waterfall bars cleanly',
      (tester) async {
    tester.view.physicalSize = const Size(1280, 860);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    await tester.pumpWidget(
      MaterialApp(
        home: VoiceAgentStudioScreen(
          targetMatch: resolver.resolve('Lucknow'),
          settingsStore: AppSettingsStore(useSharedPreferences: false),
        ),
      ),
    );
    await tester.pumpAndSettle();
    await tester.pump(const Duration(milliseconds: 20));
    await tester.pumpAndSettle();

    await tester.tap(find.text('Insights & A/B Verify'));
    await tester.pumpAndSettle();

    expect(find.text('Tracked Calls'), findsOneWidget);
    expect(find.text('Task Completion'), findsOneWidget);
    expect(find.text('Vaani-VAD™'), findsOneWidget);
    expect(find.text('Own ASR'), findsOneWidget);
    expect(find.text('Vaani-Bridge™ MT'), findsOneWidget);
    expect(find.text('Vaani-Voice™ TTFA'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('89. VoiceAgentStudio Visual Graph adds Prompt & Tool nodes and Test Call exposes Barge-In',
      (tester) async {
    tester.view.physicalSize = const Size(1280, 860);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    await tester.pumpWidget(
      MaterialApp(
        home: VoiceAgentStudioScreen(
          targetMatch: resolver.resolve('Lucknow'),
          settingsStore: AppSettingsStore(useSharedPreferences: false),
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.text('Visual Graph'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('graph_add_prompt_node')));
    await tester.pumpAndSettle();
    expect(find.textContaining('Follow-Up Prompt'), findsOneWidget);

    await tester.tap(find.text('Test Call & Campaigns'));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('agent_barge_in_button')), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('90. ContentStudio renders 4 sub-tabs including Dubbing Track Editor & DPDP Cloning',
      (tester) async {
    tester.view.physicalSize = const Size(1280, 860);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    await tester.pumpWidget(
      MaterialApp(
        home: ContentStudioScreen(
          targetMatch: resolver.resolve('Chennai'),
          settingsStore: AppSettingsStore(useSharedPreferences: false),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('studio_tts_script_input')), findsOneWidget);
    await tester.tap(find.text('Dubbing & Clone'));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('dub_regen_btn_0')), findsOneWidget);
    expect(find.byKey(const Key('studio_clone_dpdp_switch')), findsOneWidget);
    await tester.drag(find.byKey(const Key('studio_dubbing_tab')), const Offset(0, -450));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('studio_register_clone_btn')));
    await tester.pumpAndSettle();
    expect(find.textContaining('Explicit DPDP speaker consent is required'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  test('91. VaaniTypography provides Instrument Serif display and JetBrains Mono tabular styles', () {
    final display = VaaniTypography.displayStyle(fontSize: 36);
    final mono = VaaniTypography.monoStyle(fontSize: 13);
    expect(display.fontFamily, 'Instrument Serif');
    expect(display.fontSize, 36);
    expect(mono.fontFamily, 'JetBrains Mono');
    expect(mono.fontFeatures, isNotEmpty);
  });

  test('92. PlatformStudioClient.dubLine posts block regeneration JSON cleanly', () async {
    String? pathSeen;
    final mockHttp = MockClient((req) async {
      pathSeen = req.url.path;
      return http.Response.bytes(
        utf8.encode(
          jsonEncode(<String, dynamic>{
            'block_id': 'line_1',
            'translated_text': 'வணக்கம்',
            'total_ms': 412.5,
            'bytes_stored_on_disk': 0,
          }),
        ),
        200,
        headers: const <String, String>{'content-type': 'application/json; charset=utf-8'},
      );
    });
    final res = await PlatformStudioClient.dubLine(
      'https://api.vaanisetu.example',
      blockId: 'line_1',
      text: 'Hello',
      targetLang: 'ta',
      client: mockHttp,
    );
    expect(pathSeen, '/api/v1/studio/dub-line');
    expect(res['translated_text'], 'வணக்கம்');
    expect(res['bytes_stored_on_disk'], 0);
  });

  testWidgets('93. Speak screen displays AcousticOrb3D unoccluded beside hold_to_talk_orb',
      (tester) async {
    tester.view.physicalSize = const Size(1280, 900);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    await tester.pumpWidget(
      VaaniSetuApp(
        initialTabIndex: 1,
        resolver: resolver,
        initialPacks: bundledPacks,
        settingsStore: AppSettingsStore(useSharedPreferences: false),
      ),
    );
    await tester.pumpAndSettle();

    final orbRect = tester.getRect(find.byKey(const Key('acoustic_orb_3d_widget')));
    final micRect = tester.getRect(find.byKey(const Key('hold_to_talk_orb')));
    expect(orbRect.width, greaterThanOrEqualTo(64));
    expect(orbRect.overlaps(micRect), isFalse);
    expect(tester.takeException(), isNull);
  });

  testWidgets('94. Multi-viewport sweep (1440x900, 1280x720, 768x1024, 390x844) renders Home & Speak with zero overflow',
      (tester) async {
    for (final vp in const <Size>[
      Size(1440, 900),
      Size(1280, 720),
      Size(768, 1024),
      Size(390, 844),
    ]) {
      tester.view.physicalSize = vp;
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);

      await tester.pumpWidget(
        VaaniSetuApp(
          key: ValueKey<String>('vp_${vp.width}_${vp.height}'),
          initialTabIndex: 6,
          resolver: resolver,
          initialPacks: bundledPacks,
          settingsStore: AppSettingsStore(useSharedPreferences: false),
        ),
      );
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull, reason: 'Home overflow at $vp');

      await tester.tap(find.text('Speak').first);
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull, reason: 'Speak overflow at $vp');
    }
  });

  test('95. Web vendor/three.min.js is self-hosted locally and _headers keeps strict script-src self', () {
    final threeJs = File('web/vendor/three.min.js');
    expect(threeJs.existsSync(), isTrue);
    expect(threeJs.lengthSync(), greaterThan(500000));

    final headers = File('web/_headers').readAsStringSync();
    expect(headers.contains('cdn.jsdelivr.net'), isFalse);
    expect(headers.contains("script-src 'self'"), isTrue);
  });

  test('96. Web index.html loads Instrument Serif & JetBrains Mono fonts for Stitch editorial UX', () {
    final indexHtml = File('web/index.html').readAsStringSync();
    expect(indexHtml.contains('Instrument+Serif'), isTrue);
    expect(indexHtml.contains('JetBrains+Mono'), isTrue);
  });

  test('97. friendlyNetworkMessage sanitizes ClientException and tunnel URLs', () {
    final msg = AppSettingsStore.friendlyNetworkMessage(
      Exception(
        'ClientException: Failed to fetch, uri=https://filters-observed.trycloudflare.com/v1/health',
      ),
    );
    expect(msg.contains('ClientException'), isFalse);
    expect(msg.contains('trycloudflare.com'), isFalse);
    expect(msg.contains('reconnecting'), isTrue);
  });

  test('98. AppSettings defaults to S2S Translate while fromApi unknown keeps transcribe', () {
    const def = AppSettings();
    expect(def.asrMode, AsrOutputMode.translate);
    expect(AsrOutputMode.translate.label, 'S2S Translate');
    expect(AsrOutputMode.fromApi('unknown'), AsrOutputMode.transcribe);
  });

  testWidgets('99. VoiceAgentStudioScreen Insights renders full-width KPI grid & Structured Slots JSON',
      (tester) async {
    final store = AppSettingsStore(useSharedPreferences: false);
    tester.view.physicalSize = const Size(1280, 820);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(
      MaterialApp(
        home: VoiceAgentStudioScreen(
          targetMatch: resolver.resolve('Chennai'),
          settingsStore: store,
          audioBridge: _SpyWebAudioBridge(),
        ),
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('Insights & A/B Verify'));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('agents_kpi_desktop_row')), findsOneWidget);
    expect(find.byKey(const Key('agents_extracted_slots_card')), findsOneWidget);
    expect(find.text('Extracted Structured Slots JSON'), findsOneWidget);
  });

  testWidgets('100. ContentStudioScreen Voices tab renders 22+ lang dropdown, Tone pills & WAV deck',
      (tester) async {
    final store = AppSettingsStore(useSharedPreferences: false);
    tester.view.physicalSize = const Size(1280, 820);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(
      MaterialApp(
        home: ContentStudioScreen(
          targetMatch: resolver.resolve('Lucknow'),
          settingsStore: store,
          audioBridge: _SpyWebAudioBridge(),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('studio_voice_lang_dropdown')), findsOneWidget);
    expect(find.byKey(const Key('studio_tone_natural')), findsOneWidget);
    expect(find.byKey(const Key('studio_waveform_player_deck')), findsOneWidget);
    expect(find.byKey(const Key('studio_export_wav_btn')), findsOneWidget);
    expect(find.textContaining('Pitch +0%'), findsOneWidget);
  });

  test('101. Bundled OFL TTF fonts & next-gen GLSL Three.js orb verified on disk', () {
    for (final f in const <String>[
      'assets/fonts/InstrumentSerif-Regular.ttf',
      'assets/fonts/PlusJakartaSans-Regular.ttf',
      'assets/fonts/JetBrainsMono-Regular.ttf',
    ]) {
      expect(File(f).existsSync(), isTrue, reason: 'Missing $f');
    }
    final orbJs = File('web/vaanisetu_3d_orb.js').readAsStringSync();
    expect(orbJs.contains('SphereGeometry'), isTrue);
    expect(orbJs.contains('ShaderMaterial'), isTrue);
    expect(orbJs.contains('PerspectiveCamera(36'), isTrue);
  });

  testWidgets('102. DocumentAiScreen dropzone & Translate chip render cleanly without errors',
      (tester) async {
    final store = AppSettingsStore(useSharedPreferences: false);
    await tester.pumpWidget(
      MaterialApp(
        home: DocumentAiScreen(
          targetMatch: resolver.resolve('Kanpur'),
          settingsStore: store,
          offlinePrivacyOnly: false,
          onOpenHometownPicker: () {},
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('doc_empty_workbench')), findsOneWidget);
    expect(find.byKey(const Key('doc_translate_toggle')), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  test('103. AppSettingsStore schema v2 migrates legacy transcribe once and preserves user switch',
      () async {
    SharedPreferences.setMockInitialValues(<String, Object>{
      'vaanisetu.asr_mode': 'transcribe',
    });
    final store = AppSettingsStore(useSharedPreferences: true);
    await store.load();
    expect(store.value.asrMode, AsrOutputMode.translate);

    // Subsequent explicit user change to transcribe under schema v2 must be preserved
    await store.update(store.value.copyWith(asrMode: AsrOutputMode.transcribe));
    final storeReloaded = AppSettingsStore(useSharedPreferences: true);
    await storeReloaded.load();
    expect(storeReloaded.value.asrMode, AsrOutputMode.transcribe);
  });

  testWidgets('104. VoiceAgentStudio shows Template/Custom Draft & deletes custom draft cleanly',
      (tester) async {
    tester.view.physicalSize = const Size(1280, 960);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    final store = AppSettingsStore(
      useSharedPreferences: false,
      initialSettings: const AppSettings(),
    );
    await tester.pumpWidget(
      MaterialApp(
        home: VoiceAgentStudioScreen(
          targetMatch: resolver.resolve('Lucknow'),
          settingsStore: store,
          audioBridge: _SpyWebAudioBridge(),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Template'), findsNWidgets(4));
    expect(find.byKey(const Key('delete_agent_agent_hospital_opd')), findsNothing);

    final deletedUrls = <Uri>[];
    final mockClient = MockClient((req) async {
      deletedUrls.add(req.url);
      expect(req.method, 'DELETE');
      return http.Response('{"deleted": true, "agent_id": "agent_custom_1"}', 200);
    });
    await PlatformStudioClient.deleteAgent(
      'https://api.vaanisetu.example',
      'agent_custom_1',
      client: mockClient,
    );
    expect(deletedUrls.single.path, '/api/v1/agents/agent_custom_1');
  });

  testWidgets('105. TranslatorScreen hides barge_in_stop_button while idle & renders 3D Orb cleanly',
      (tester) async {
    final store = AppSettingsStore(useSharedPreferences: false);
    await tester.pumpWidget(
      VaaniSetuApp(
        initialTabIndex: 1,
        resolver: resolver,
        initialPacks: bundledPacks,
        settingsStore: store,
      ),
    );
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('barge_in_stop_button')), findsNothing);
    expect(find.byKey(const Key('acoustic_orb_3d_widget')), findsOneWidget);
    expect(find.byKey(const Key('hold_to_talk_orb')), findsOneWidget);
  });

  testWidgets('106. DocumentAiScreen replaces FilterChip on doc_translate_toggle cleanly',
      (tester) async {
    final store = AppSettingsStore(useSharedPreferences: false);
    await tester.pumpWidget(
      MaterialApp(
        home: DocumentAiScreen(
          targetMatch: resolver.resolve('Kanpur'),
          settingsStore: store,
          offlinePrivacyOnly: false,
          onOpenHometownPicker: () {},
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('doc_translate_toggle')), findsOneWidget);
    expect(find.byKey(const Key('doc_pii_toggle')), findsOneWidget);
    expect(
      find.descendant(
        of: find.byKey(const Key('doc_translate_toggle')),
        matching: find.byType(FilterChip),
      ),
      findsNothing,
    );
  });

  testWidgets('107. ContentStudioScreen scenario presets update language dropdown & script text',
      (tester) async {
    tester.view.physicalSize = const Size(1280, 960);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    final store = AppSettingsStore(useSharedPreferences: false);
    await tester.pumpWidget(
      MaterialApp(
        home: ContentStudioScreen(
          targetMatch: resolver.resolve('Lucknow'),
          settingsStore: store,
          audioBridge: _SpyWebAudioBridge(),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('OPD · हिन्दी'), findsOneWidget);
    expect(find.text('Logistics · தமிழ்'), findsOneWidget);
    await tester.ensureVisible(find.byKey(const Key('studio_sample_ta')));
    await tester.tap(find.byKey(const Key('studio_sample_ta')));
    await tester.pumpAndSettle();
    final tf = tester.widget<TextField>(find.byKey(const Key('studio_tts_script_input')));
    expect(tf.controller!.text, contains('மருத்துவமனை'));
  });

  testWidgets('108. Multi-viewport final RC audit across 4 viewports passes with 0 overflow',
      (tester) async {
    for (final vp in const <Size>[
      Size(1440, 900),
      Size(1280, 720),
      Size(768, 1024),
      Size(390, 844),
    ]) {
      tester.view.physicalSize = vp;
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);

      for (final tabIdx in const <int>[0, 1, 2, 3]) {
        await tester.pumpWidget(
          VaaniSetuApp(
            key: ValueKey<String>('rc_${vp.width}_$tabIdx'),
            initialTabIndex: tabIdx,
            resolver: resolver,
            initialPacks: bundledPacks,
            settingsStore: AppSettingsStore(useSharedPreferences: false),
          ),
        );
        await tester.pumpAndSettle();
        expect(tester.takeException(), isNull, reason: 'Overflow at $vp tab $tabIdx');
      }
    }
  });

  test('109. Mobile default Worker gateway & CGNAT/ULA SSRF parity guards', () {
    expect(kBuiltInProductionBackendUrl, 'wss://vaanisetu-api.hukum-ki-tikki.workers.dev');
    expect(AppSettingsStore.sanitizeBackendUrl(kBuiltInProductionBackendUrl), kBuiltInProductionBackendUrl);
    for (final blocked in const <String>[
      'https://100.64.0.1:8000',
      'wss://100.127.255.254',
      'https://[fd00::1]:8000',
      'https://[fc00::1]',
      'https://169.254.169.254/latest/meta-data',
      'https://192.168.1.25:8000',
      'https://10.0.0.5',
      'https://user:pass@vaanisetu.pages.dev',
      'http://public.example.com',
      'javascript:alert(1)',
    ]) {
      expect(AppSettingsStore.sanitizeBackendUrl(blocked), isEmpty, reason: blocked);
      expect(S2SWebSocketClient.normalizeHttpBaseUri(blocked), isNull, reason: blocked);
    }
  });

  test('110. PlatformStudioClient normalizes live studio voices & forwards pitch in tts-preview',
      () async {
    Map<String, dynamic>? previewPayload;
    final mockHttp = MockClient((req) async {
      if (req.url.path == '/api/v1/studio/voices') {
        return http.Response(
          jsonEncode(<String, dynamic>{
            'personas': <Map<String, dynamic>>[
              <String, dynamic>{
                'id': 'charvi',
                'name': 'Charvi',
                'gender': 'female',
                'style': 'Warm Neural Conversational',
              },
            ],
          }),
          200,
        );
      }
      if (req.url.path == '/api/v1/studio/tts-preview') {
        previewPayload = jsonDecode(req.body) as Map<String, dynamic>;
        return http.Response.bytes(Uint8List.fromList(<int>[82, 73, 70, 70, 0, 0]), 200);
      }
      return http.Response('{}', 200);
    });
    final voices = await PlatformStudioClient.fetchStudioVoices(
      'https://vaanisetu-api.hukum-ki-tikki.workers.dev',
      client: mockHttp,
    );
    final personas = (voices['personas'] as List<dynamic>).cast<Map<String, dynamic>>();
    expect(personas.first['label'], 'Charvi · Warm Neural Conversational');

    await PlatformStudioClient.previewTtsAudio(
      'https://vaanisetu-api.hukum-ki-tikki.workers.dev',
      text: 'Namaste',
      targetLang: 'hi',
      pitch: 0.25,
      client: mockHttp,
    );
    expect(previewPayload?['pitch'], 0.25);
  });

  test('111. PlatformStudioClient normalizes telephony provider_id/display_name & id/label shapes',
      () async {
    final mockHttp = MockClient((req) async {
      if (req.url.path == '/api/v1/telephony/providers') {
        return http.Response(
          jsonEncode(<String, dynamic>{
            'providers': <Map<String, dynamic>>[
              <String, dynamic>{
                'provider_id': 'browser_webrtc',
                'display_name': 'Browser Web Call (Zero-Cost WebSocket/WebRTC)',
                'mode': 'live',
              },
              <String, dynamic>{
                'id': 'exotel',
                'label': 'Exotel India PSTN Bridge',
                'mode': 'sandbox_dry_run',
              },
            ],
          }),
          200,
        );
      }
      return http.Response('{}', 200);
    });
    final providers = await PlatformStudioClient.fetchTelephonyProviders(
      'https://vaanisetu-api.hukum-ki-tikki.workers.dev',
      client: mockHttp,
    );
    expect(providers, hasLength(2));
    expect(providers[0]['id'], 'browser_webrtc');
    expect(providers[0]['display_name'], 'Browser Web Call (Zero-Cost WebSocket/WebRTC)');
    expect(providers[1]['provider_id'], 'exotel');
    expect(providers[1]['display_name'], 'Exotel India PSTN Bridge');
  });

  testWidgets('112. DocumentAiScreen re-runs loaded sample when Mask PII toggle flips',
      (tester) async {
    tester.view.physicalSize = const Size(1280, 960);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    final store = AppSettingsStore(useSharedPreferences: false);
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme(),
        home: DocumentAiScreen(
          targetMatch: resolver.resolve('Kanpur'),
          settingsStore: store,
          offlinePrivacyOnly: false,
          onOpenHometownPicker: () {},
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.ensureVisible(find.byKey(const Key('doc_sample_card_gst_invoice')));
    await tester.tap(find.byKey(const Key('doc_sample_card_gst_invoice')));
    await tester.pumpAndSettle();
    // Mask PII defaults OFF -> full PAN ABCDE1234F is visible
    expect(find.textContaining('ABCDE1234F'), findsWidgets);

    // Flipping Mask PII ON redacts ABCDE1234F cleanly
    await tester.ensureVisible(find.byKey(const Key('doc_pii_toggle')));
    await tester.tap(find.byKey(const Key('doc_pii_toggle')));
    await tester.pumpAndSettle();
    expect(find.textContaining('ABCDE1234F'), findsNothing);
    expect(find.textContaining('[REDACTED_PAN]'), findsWidgets);
  });

  testWidgets(
      '113. SmartFrameScreen renders all 3 Pillars with zero double parens & English Indic signs',
      (tester) async {
    tester.view.physicalSize = const Size(1280, 960);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    final spyAudio = _SpyWebAudioBridge();
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme(),
        home: SmartFrameScreen(
          targetMatch: resolver.resolve('English'),
          settingsStore: AppSettingsStore(useSharedPreferences: false),
          onOpenHometownPicker: () {},
          audioBridge: spyAudio,
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('sf_pillar_q_translate')), findsOneWidget);
    expect(find.byKey(const Key('sf_pillar_q_vision')), findsOneWidget);
    expect(find.byKey(const Key('sf_pillar_q_ar_nexus')), findsOneWidget);
    expect(find.byKey(const Key('sf_qtranslate_play_voice')), findsOneWidget);
    expect(find.textContaining('))'), findsNothing);

    await tester.tap(find.byKey(const Key('sf_qtranslate_play_voice')));
    await tester.pumpAndSettle();
    expect(spyAudio.playCalls, greaterThanOrEqualTo(1));

    await tester.tap(find.byKey(const Key('sf_pillar_q_vision')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('sf_qvision_insight_card')), findsOneWidget);
    expect(find.textContaining('सावधानी: 415V'), findsWidgets);
  });

  testWidgets(
      '114. SmartFrameScreen hides Pro AR_COG_SYNC_LOG by default & updates scenario dynamic chips',
      (tester) async {
    tester.view.physicalSize = const Size(1280, 960);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme(),
        home: SmartFrameScreen(
          targetMatch: resolver.resolve('English'),
          settingsStore: AppSettingsStore(useSharedPreferences: false),
          onOpenHometownPicker: () {},
          initialPillar: 2,
          audioBridge: _SpyWebAudioBridge(),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('sf_sync_log_card')), findsNothing);
    expect(find.byKey(const Key('sf_mesh_answer_card')), findsOneWidget);
    expect(find.text('GROUNDED · 0 B DISK'), findsOneWidget);
    expect(find.text('Is 4.8 BAR normal?'), findsOneWidget);

    await tester.tap(find.byKey(const Key('sf_scenario_medical_opd')));
    await tester.pumpAndSettle();
    expect(find.text('Any allergy risk?'), findsOneWidget);
    expect(find.text('Is 4.8 BAR normal?'), findsNothing);

    await tester.tap(find.byKey(const Key('smart_frame_dev_toggle')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('sf_sync_log_card')), findsOneWidget);
  });

  testWidgets('115. SmartFrameScreen renders across 360x780 & 1440x900 with zero RenderFlex overflow',
      (tester) async {
    for (final sz in const <Size>[Size(360, 780), Size(1440, 900)]) {
      for (final pillar in const <int>[0, 1, 2]) {
        tester.view.physicalSize = sz;
        tester.view.devicePixelRatio = 1.0;
        addTearDown(tester.view.reset);

        final capturedDetails = <String>[];
        final prevOnError = FlutterError.onError;
        FlutterError.onError = (details) {
          capturedDetails.add(details.toString());
          prevOnError?.call(details);
        };
        try {
          await tester.pumpWidget(
            MaterialApp(
              theme: AppTheme.darkTheme(),
              home: SmartFrameScreen(
                targetMatch: resolver.resolve('Kanpur'),
                settingsStore: AppSettingsStore(useSharedPreferences: false),
                onOpenHometownPicker: () {},
                initialPillar: pillar,
                audioBridge: _SpyWebAudioBridge(),
              ),
            ),
          );
          await tester.pumpAndSettle();
        } finally {
          FlutterError.onError = prevOnError;
        }
        final layoutErr = tester.takeException();
        expect(
          layoutErr,
          isNull,
          reason:
              'SmartFrameScreen overflow at $sz pillar=$pillar: ${capturedDetails.isNotEmpty ? capturedDetails.first : layoutErr}',
        );
      }
    }
    expect(cleanLanguageDisplayName('English', 'English'), 'English');
    expect(cleanLanguageDisplayName('हिन्दी', 'Hindi'), 'Hindi · हिन्दी');
  });

  test('116. PlatformStudioClient calls Smart Frame & Bridge Room REST endpoints via MockClient',
      () async {
    var sawAnalyze = false;
    var sawMesh = false;
    var sawCreateRoom = false;
    final mockHttp = MockClient((req) async {
      if (req.url.path == '/api/v1/smart-frame/capabilities') {
        return http.Response(jsonEncode(<String, dynamic>{'agpl_engines': 0}), 200);
      }
      if (req.url.path == '/api/v1/smart-frame/analyze-frame') {
        sawAnalyze = true;
        return http.Response(
          jsonEncode(<String, dynamic>{
            'ocr_anchors': <Map<String, dynamic>>[
              <String, dynamic>{'translated_text': 'Translated OK'},
            ],
            'bytes_stored_on_disk': 0,
          }),
          200,
        );
      }
      if (req.url.path == '/api/v1/smart-frame/agent-mesh') {
        sawMesh = true;
        return http.Response(
          jsonEncode(<String, dynamic>{'action_badge': 'SAFETY_SOP', 'answer': 'Safe after 30s'}),
          200,
        );
      }
      if (req.url.path == '/api/v1/rooms' && req.method == 'POST') {
        sawCreateRoom = true;
        return http.Response(
          jsonEncode(<String, dynamic>{'room_code': 'VS-A1B2', 'title': 'OPD Room'}),
          200,
        );
      }
      if (req.url.path == '/api/v1/rooms/VS-A1B2') {
        return http.Response(
          jsonEncode(<String, dynamic>{'room_code': 'VS-A1B2', 'seat_count': 1, 'participants': []}),
          200,
        );
      }
      return http.Response('{}', 200);
    });

    const base = 'https://vaanisetu-api.hukum-ki-tikki.workers.dev';
    final cap = await PlatformStudioClient.fetchSmartFrameCapabilities(base, client: mockHttp);
    expect(cap['agpl_engines'], 0);
    final scan = await PlatformStudioClient.analyzeSmartFrame(
      base,
      imageBytes: Uint8List.fromList(<int>[1, 2, 3]),
      targetLang: 'hi',
      client: mockHttp,
    );
    expect(scan['bytes_stored_on_disk'], 0);
    final mesh = await PlatformStudioClient.askSmartFrameMesh(
      base,
      question: 'Safe?',
      targetLang: 'hi',
      sceneSummary: 'Breaker',
      detectedTexts: const <String>['415V'],
      objects: const <String>['panel'],
      client: mockHttp,
    );
    expect(mesh['answer'], 'Safe after 30s');
    final room = await PlatformStudioClient.createBridgeRoom(base, hostLang: 'hi', client: mockHttp);
    expect(room['room_code'], 'VS-A1B2');
    final gotRoom = await PlatformStudioClient.getBridgeRoom(base, 'VS-A1B2', client: mockHttp);
    expect(gotRoom['seat_count'], 1);
    expect(sawAnalyze && sawMesh && sawCreateRoom, isTrue);
  });

  testWidgets(
      '117. BridgeRoomSheet creates VS-XXXX room, joins over MockS2STransport & renders room_turn',
      (tester) async {
    tester.view.physicalSize = const Size(520, 860);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    final store = AppSettingsStore(useSharedPreferences: false);
    await store.update(store.value.copyWith(backendWsUrl: 'https://api.vaanisetu.example'));
    final transport = MockS2STransport();
    final mockHttp = MockClient((req) async {
      if (req.url.path == '/api/v1/rooms' && req.method == 'POST') {
        return http.Response(
          jsonEncode(<String, dynamic>{'room_code': 'VS-9XYZ', 'title': 'OPD Bridge'}),
          200,
        );
      }
      return http.Response(
        jsonEncode(<String, dynamic>{'room_code': 'VS-9XYZ', 'title': 'OPD Bridge', 'seat_count': 2}),
        200,
      );
    });

    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: BridgeRoomSheet(
            targetMatch: resolver.resolve('Kanpur'),
            settingsStore: store,
            httpClient: mockHttp,
            wsTransportFactory: (_) => transport,
            audioBridge: _SpyWebAudioBridge(),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const Key('bridge_create_room_btn')));
    await tester.pumpAndSettle();
    expect(find.textContaining('Room: VS-9XYZ'), findsOneWidget);

    transport.emitServerJson(<String, dynamic>{
      'type': 'room_turn',
      'speaker_name': 'Dr. Priya',
      'src_text': 'Take two tablets',
      'translated_text': 'दो गोलियाँ लें',
    });
    await tester.pumpAndSettle();
    expect(find.textContaining('दो गोलियाँ लें'), findsOneWidget);
  });

  testWidgets('118. TranslatorScreen Group Room pill opens BridgeRoomSheet cleanly at 360x800',
      (tester) async {
    tester.view.physicalSize = const Size(360, 800);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    await tester.pumpWidget(
      MaterialApp(
        home: TranslatorScreen(
          targetMatch: resolver.resolve('Kanpur'),
          routingDecision: const HardwareRouter().selectTier(
            const DeviceTelemetry(totalRamGb: 6.0, freeRamGb: 2.6, freeStorageGb: 8.0),
          ),
          offlinePrivacyOnly: false,
          onOfflinePrivacyChanged: (_) {},
          onOpenHometownPicker: () {},
          settingsStore: AppSettingsStore(useSharedPreferences: false),
          audioBridge: _SpyWebAudioBridge(),
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.ensureVisible(find.byKey(const Key('translator_bridge_room_button')));
    await tester.tap(find.byKey(const Key('translator_bridge_room_button')));
    await tester.pumpAndSettle();
    expect(find.text('Group Bridge Room (QR)'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('119. HomeShowcaseScreen 4-Task Quick Launcher & More sheet open SmartFrameScreen',
      (tester) async {
    tester.view.physicalSize = const Size(1280, 900);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    await tester.pumpWidget(
      VaaniSetuApp(
        initialTabIndex: 6,
        resolver: resolver,
        initialPacks: bundledPacks,
        settingsStore: AppSettingsStore(useSharedPreferences: false),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('home_quick_launcher')), findsOneWidget);
    expect(find.text('What Would You Like To Do?'), findsOneWidget);
    await tester.ensureVisible(find.byKey(const Key('home_quick_task_7')));
    await tester.tap(find.byKey(const Key('home_quick_task_7')));
    await tester.pumpAndSettle();
    expect(find.byType(SmartFrameScreen), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  test(
      '120. DocumentAiClient fetches dynamic categories & parses clean_plain_text, missing_details & cropped_preview_b64',
      () async {
    const kTinyPngB64 =
        'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=';
    final mockClient = MockClient((req) async {
      if (req.url.path == '/v1/documents/categories') {
        return http.Response(
          jsonEncode(<String, dynamic>{
            'categories': <Map<String, dynamic>>[
              <String, dynamic>{
                'slug': 'opd_prescription',
                'label': 'OPD Prescription',
                'is_builtin': true,
                'usage_count': 2,
              },
              <String, dynamic>{
                'slug': 'driving_license',
                'label': 'Driving License',
                'is_builtin': false,
                'usage_count': 1,
                'is_newly_created': true,
              },
            ],
          }),
          200,
        );
      }
      return http.Response('{}', 404);
    });

    final client = DocumentAiClient(httpClient: mockClient);
    final cats = await client.fetchDocumentCategories(backendUrl: 'https://api.vaanisetu.example');
    expect(cats.length, 2);
    expect(cats[1].label, 'Driving License');
    expect(cats[1].isBuiltin, isFalse);

    final offlineCats = await client.fetchDocumentCategories(
      backendUrl: '',
      forceOfflineLocal: true,
    );
    expect(offlineCats.length, 12);

    final res = DocumentAiResult.fromJson(<String, dynamic>{
      'filename': 'dl.png',
      'document_type': 'driving_license',
      'clean_plain_text': 'Holder Name: Ankit Verma\nDL Number: UP78-2026-00192',
      'extracted_data': <String, dynamic>{
        'holder_name': 'Ankit Verma',
        'dl_number': 'UP78-2026-00192',
      },
      'missing_fields': <String>['validity_date'],
      'missing_details': <Map<String, dynamic>>[
        <String, dynamic>{
          'field': 'validity_date',
          'label': 'Validity Date',
          'reason': 'Low 15-DPI text crop near card footer.',
        },
      ],
      'resolved_category': <String, dynamic>{
        'slug': 'driving_license',
        'label': 'Driving License',
        'is_builtin': false,
        'is_newly_created': true,
      },
      'cropped_preview_b64': kTinyPngB64,
    });
    expect(res.cleanPlainText, contains('Holder Name: Ankit Verma'));
    expect(res.missingFields, <String>['validity_date']);
    expect(res.missingDetails.first.reason, contains('Low 15-DPI'));
    expect(res.resolvedCategory['label'], 'Driving License');
    expect(res.croppedPreviewBytes, isNotEmpty);
  });

  testWidgets(
      '121. DocumentAiScreen defaults Clean Text + unredacted + untranslated, renders offline banner, dynamic categories & Auto-Crop retry',
      (tester) async {
    tester.view.physicalSize = const Size(1280, 960);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    const kTinyPngB64 =
        'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=';
    var processCalls = 0;
    final seenAutoCrop = <String>[];
    final spyBridge = _SpyDocExportBridge();
    final mockClient = MockClient((req) async {
      if (req.url.path == '/health') {
        return http.Response('{"status":"offline"}', 503);
      }
      if (req.url.path == '/v1/documents/categories') {
        return http.Response(
          jsonEncode(<String, dynamic>{
            'categories': <Map<String, dynamic>>[
              <String, dynamic>{
                'slug': 'opd_prescription',
                'label': 'OPD Prescription',
                'is_builtin': true,
                'usage_count': 1,
              },
              <String, dynamic>{
                'slug': 'indian_passport',
                'label': 'Indian Passport',
                'is_builtin': false,
                'usage_count': 1,
              },
            ],
          }),
          200,
        );
      }
      if (req.url.path == '/v1/documents/process') {
        processCalls += 1;
        seenAutoCrop.add(req.body.contains('name="force_auto_crop"') ? 'yes' : 'no');
        return http.Response(
          jsonEncode(<String, dynamic>{
            'filename': 'passport.jpg',
            'detected_format': 'image',
            'page_count': 1,
            'document_type': 'indian_passport',
            'doc_category': 'ID_CARD',
            'ocr_engine': 'vaani-vision-pro',
            'redacted_pii': false,
            'redacted_count': 0,
            'bytes_stored_on_disk': 0,
            'processing_ms': 410.0,
            'raw_text': '# Passport\nName: Riya Sen\n---',
            'markdown': '# Passport\nName: Riya Sen\n---',
            'clean_plain_text': 'Name: Riya Sen\nPassport No: Z4412098',
            'extracted_data': <String, dynamic>{
              'name': 'Riya Sen',
              'passport_no': 'Z4412098',
            },
            'fields': <String, String>{'name': 'Riya Sen', 'passport_no': 'Z4412098'},
            'missing_fields': <String>['date_of_expiry'],
            'missing_details': <Map<String, dynamic>>[
              <String, dynamic>{
                'field': 'date_of_expiry',
                'label': 'Date of Expiry',
                'reason': 'Specular glare obscured expiry field; try Auto-Crop & Retry.',
              },
            ],
            'resolved_category': <String, dynamic>{
              'slug': 'indian_passport',
              'label': 'Indian Passport',
              'is_builtin': false,
              'is_newly_created': true,
            },
            'cropped_preview_b64': kTinyPngB64,
          }),
          200,
          headers: const <String, String>{'content-type': 'application/json; charset=utf-8'},
        );
      }
      return http.Response('{}', 404);
    });

    final store = AppSettingsStore(useSharedPreferences: false);
    await store.update(store.value.copyWith(backendWsUrl: 'https://api.vaanisetu.example'));

    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme(),
        home: DocumentAiScreen(
          targetMatch: resolver.resolve('Kanpur'),
          settingsStore: store,
          offlinePrivacyOnly: false,
          onOpenHometownPicker: () {},
          docClient: DocumentAiClient(httpClient: mockClient),
          fileBridge: spyBridge,
        ),
      ),
    );
    await tester.pumpAndSettle();
    await tester.pump(const Duration(milliseconds: 20));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('doc_gpu_offline_banner')), findsOneWidget);
    expect(find.byKey(const Key('doc_gpu_retry_btn')), findsOneWidget);
    await tester.ensureVisible(find.byKey(const Key('doc_category_selector')));
    expect(find.byKey(const Key('doc_category_selector')), findsOneWidget);
    final catFinder = find.textContaining('Indian Passport');
    await tester.ensureVisible(catFinder);
    expect(catFinder, findsOneWidget);

    await tester.ensureVisible(find.byKey(const Key('doc_upload_btn')));
    await tester.tap(find.byKey(const Key('doc_upload_btn')));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('doc_tab_clean_text')), findsOneWidget);
    expect(find.byKey(const Key('doc_clean_plain_text')), findsOneWidget);
    final plainWidget = tester.widget<SelectableText>(find.byKey(const Key('doc_clean_plain_text')));
    expect(plainWidget.data, contains('Passport No: Z4412098'));
    expect(plainWidget.data, isNot(contains('#')));
    expect(plainWidget.data, isNot(contains('---')));
    expect(find.byKey(const Key('doc_cropped_preview_image')), findsOneWidget);
    expect(find.byKey(const Key('doc_missing_fields_panel')), findsOneWidget);
    expect(find.textContaining('Date of Expiry'), findsWidgets);

    await tester.ensureVisible(find.byKey(const Key('doc_auto_crop_retry_btn')));
    await tester.tap(find.byKey(const Key('doc_auto_crop_retry_btn')));
    await tester.pumpAndSettle();
    expect(processCalls, 2);
    expect(seenAutoCrop.every((e) => e == 'yes'), isTrue);
  });

  testWidgets(
      '122. DocumentAiScreen 1-tap Key-Value, JSON, Copy Text & Copy JSON controls work cleanly',
      (tester) async {
    tester.view.physicalSize = const Size(1280, 960);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    final store = AppSettingsStore(useSharedPreferences: false);
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme(),
        home: DocumentAiScreen(
          targetMatch: resolver.resolve('Kanpur'),
          settingsStore: store,
          offlinePrivacyOnly: true,
          onOpenHometownPicker: () {},
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.ensureVisible(find.byKey(const Key('doc_sample_card_gst_invoice')));
    await tester.tap(find.byKey(const Key('doc_sample_card_gst_invoice')));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('doc_copy_text_btn')), findsOneWidget);
    expect(find.byKey(const Key('doc_copy_json_btn')), findsOneWidget);

    await tester.ensureVisible(find.byKey(const Key('doc_tab_tables')));
    await tester.tap(find.byKey(const Key('doc_tab_tables')));
    await tester.pumpAndSettle();
    expect(find.text('Extracted Key-Value Fields'), findsOneWidget);

    await tester.ensureVisible(find.byKey(const Key('doc_tab_json')));
    await tester.tap(find.byKey(const Key('doc_tab_json')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('doc_download_json_btn')), findsOneWidget);
  });

  testWidgets(
      '123. SmartFrameScreen Q-Vision defaults Translate ON + Mask PII OFF, toggles Translate OFF & renders preview/grounding',
      (tester) async {
    tester.view.physicalSize = const Size(1280, 960);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    const kTinyPngB64 =
        'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=';
    final seenTranslateFlags = <bool>[];
    final mockClient = MockClient((req) async {
      if (req.url.path == '/api/v1/smart-frame/capabilities') {
        return http.Response(jsonEncode(<String, dynamic>{'status': 'ok'}), 200);
      }
      if (req.url.path == '/api/v1/smart-frame/analyze-frame') {
        seenTranslateFlags.add(!req.body.contains('translate_enabled\r\n\r\nfalse') &&
            !req.body.contains('"translate_enabled"\r\n\r\nfalse'));
        return http.Response(
          jsonEncode(<String, dynamic>{
            'status': 'ok',
            'scene_type': 'Railway Sign',
            'ocr_anchors': <Map<String, dynamic>>[
              <String, dynamic>{
                'source_text': 'सावधानी: 415V',
                'translated_text': 'Caution: 415V High Voltage',
              },
            ],
            'extracted_data': <String, dynamic>{
              'warning': '415V High Voltage',
              'zone': 'Substation Bay 2',
            },
            'clean_plain_text': 'Warning: 415V High Voltage\nZone: Substation Bay 2',
            'missing_fields': <String>['bay_lead_phone'],
            'missing_details': <Map<String, dynamic>>[
              <String, dynamic>{
                'field': 'bay_lead_phone',
                'label': 'Bay Lead Phone',
                'reason': 'Label corner outside frame crop.',
              },
            ],
            'contextual_grounding': 'Isolate feeder before touching Bay 2 panel.',
            'cropped_preview_b64': kTinyPngB64,
          }),
          200,
          headers: const <String, String>{'content-type': 'application/json; charset=utf-8'},
        );
      }
      return http.Response('{}', 404);
    });

    final store = AppSettingsStore(useSharedPreferences: false);
    await store.update(store.value.copyWith(backendWsUrl: 'https://api.vaanisetu.example'));

    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.lightTheme(),
        home: SmartFrameScreen(
          targetMatch: resolver.resolve('English'),
          settingsStore: store,
          onOpenHometownPicker: () {},
          initialPillar: 1,
          httpClient: mockClient,
          audioBridge: _SpyWebAudioBridge(),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('sf_qvision_translate_toggle')), findsOneWidget);
    expect(find.textContaining('Translate: ON'), findsOneWidget);

    await tester.tap(find.byKey(const Key('sf_qvision_scan_btn')));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('sf_qvision_cropped_preview')), findsOneWidget);
    expect(find.byKey(const Key('sf_qvision_missing_info')), findsOneWidget);
    expect(find.textContaining('Isolate feeder before touching Bay 2 panel.'), findsOneWidget);

    await tester.tap(find.byKey(const Key('sf_qvision_translate_toggle')));
    await tester.pumpAndSettle();
    expect(find.textContaining('Translate: OFF'), findsOneWidget);

    await tester.tap(find.byKey(const Key('sf_qvision_scan_btn')));
    await tester.pumpAndSettle();
    expect(seenTranslateFlags.last, isFalse);
  });

  test(
      '124. PlatformStudioClient wires short-reply ASR, monitoring issues & approve-fix cleanly',
      () async {
    final mockClient = MockClient((req) async {
      if (req.url.path == '/api/v1/voice/short-reply' && req.method == 'POST') {
        final body = jsonDecode(req.body) as Map<String, dynamic>;
        expect(body['text'], 'Haan ji');
        return http.Response(
          jsonEncode(<String, dynamic>{
            'intent': 'affirmative_confirm',
            'confidence': 0.99,
            'latency_ms': 0.01,
          }),
          200,
        );
      }
      if (req.url.path == '/api/v1/monitoring/issues' && req.method == 'GET') {
        return http.Response(
          jsonEncode(<String, dynamic>{
            'count': 1,
            'open_count': 1,
            'issues': <Map<String, dynamic>>[
              <String, dynamic>{
                'issue_id': 'mon_001',
                'title': 'Code-mixed Tamil confirmation latency spike',
                'status': 'open',
                'severity': 'medium',
              },
            ],
          }),
          200,
        );
      }
      if (req.url.path == '/api/v1/monitoring/issues/mon_001/approve-fix' &&
          req.method == 'POST') {
        return http.Response(
          jsonEncode(<String, dynamic>{
            'status': 'applied',
            'issue': <String, dynamic>{
              'issue_id': 'mon_001',
              'status': 'resolved',
            },
          }),
          200,
        );
      }
      return http.Response('{}', 404);
    });

    const base = 'https://api.vaanisetu.example';
    final reply = await PlatformStudioClient.classifyShortReply(
      base,
      text: 'Haan ji',
      language: 'hi',
      client: mockClient,
    );
    expect(reply['intent'], 'affirmative_confirm');

    final mon = await PlatformStudioClient.fetchMonitoringIssues(base, client: mockClient);
    expect(mon['open_count'], 1);

    final approved =
        await PlatformStudioClient.approveMonitoringFix(base, 'mon_001', client: mockClient);
    expect(approved['status'], 'applied');
  });

  testWidgets(
      '125. VoiceAgentStudioScreen Insights exposes Live AI Monitoring Approve Fix & Vaani-Pulse Short-Reply tester',
      (tester) async {
    tester.view.physicalSize = const Size(1280, 900);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    final mockClient = MockClient((req) async {
      if (req.url.path == '/api/v1/monitoring/issues' && req.method == 'GET') {
        return http.Response(
          jsonEncode(<String, dynamic>{
            'count': 1,
            'open_count': 1,
            'issues': <Map<String, dynamic>>[
              <String, dynamic>{
                'issue_id': 'iss_trai_01',
                'title': 'Missing Hindi TRAI DND opening disclosure',
                'status': 'open',
                'severity': 'high',
                'suggested_prompt_patch': 'Add 09:00-21:00 IST DPDP consent opener.',
              },
            ],
          }),
          200,
        );
      }
      if (req.url.path == '/api/v1/monitoring/issues/iss_trai_01/approve-fix' &&
          req.method == 'POST') {
        return http.Response(
          jsonEncode(<String, dynamic>{
            'status': 'applied',
            'issue': <String, dynamic>{
              'issue_id': 'iss_trai_01',
              'title': 'Missing Hindi TRAI DND opening disclosure',
              'status': 'resolved',
            },
          }),
          200,
        );
      }
      if (req.url.path == '/api/v1/voice/short-reply' && req.method == 'POST') {
        return http.Response(
          jsonEncode(<String, dynamic>{
            'intent': 'affirmative_confirm',
            'confidence': 0.99,
            'fast_path_ms': 0.01,
          }),
          200,
        );
      }
      return http.Response('{"agents":[],"executions":[]}', 200);
    });

    final store = AppSettingsStore(useSharedPreferences: false);
    await store.update(store.value.copyWith(backendWsUrl: 'https://api.vaanisetu.example'));

    await tester.pumpWidget(
      MaterialApp(
        home: VoiceAgentStudioScreen(
          targetMatch: resolver.resolve('Lucknow'),
          settingsStore: store,
          httpClient: mockClient,
        ),
      ),
    );
    await tester.pumpAndSettle();
    await tester.pump(const Duration(milliseconds: 20));
    await tester.pumpAndSettle();

    await tester.tap(find.text('Insights & A/B Verify'));
    await tester.pumpAndSettle();

    final insightsScroll = find.descendant(
      of: find.byKey(const Key('agents_insights_tab')),
      matching: find.byType(Scrollable),
    );
    await tester.scrollUntilVisible(
      find.byKey(const Key('voice_approve_fix_iss_trai_01')),
      250,
      scrollable: insightsScroll.first,
    );
    await tester.drag(find.byKey(const Key('agents_insights_tab')), const Offset(0, -180));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('voice_monitoring_card')), findsOneWidget);

    await tester.tap(find.byKey(const Key('voice_approve_fix_iss_trai_01')));
    await tester.pumpAndSettle();
    expect(find.textContaining('resolved'), findsWidgets);

    await tester.scrollUntilVisible(
      find.byKey(const Key('voice_short_reply_btn')),
      250,
      scrollable: insightsScroll.first,
    );
    await tester.drag(find.byKey(const Key('agents_insights_tab')), const Offset(0, -160));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('voice_short_reply_card')), findsOneWidget);
    await tester.tap(find.byKey(const Key('voice_short_reply_btn')));
    await tester.pumpAndSettle();
    expect(find.textContaining('affirmative_confirm'), findsWidgets);
  });

  testWidgets(
      '126. Strict Public IP Stealth & No English Duplicate across Flutter UI screens',
      (tester) async {
    tester.view.physicalSize = const Size(1280, 960);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    final forbidden = RegExp(
      r'glm[-_ ]?ocr|rapidocr|indicconformer|indictrans2|rtx\s*4060|ollama|pymupdf|silero|mithi|english\s*·\s*english',
      caseSensitive: false,
    );

    final widgets = <Widget>[
      HomeShowcaseScreen(
        targetMatch: resolver.resolve('Kanpur'),
        onNavigateTab: (_) {},
        settingsStore: AppSettingsStore(useSharedPreferences: false),
      ),
      ContentStudioScreen(
        targetMatch: resolver.resolve('Lucknow'),
        settingsStore: AppSettingsStore(useSharedPreferences: false),
        audioBridge: _SpyWebAudioBridge(),
      ),
      VoiceAgentStudioScreen(
        targetMatch: resolver.resolve('Lucknow'),
        settingsStore: AppSettingsStore(useSharedPreferences: false),
      ),
      SmartFrameScreen(
        targetMatch: resolver.resolve('English'),
        settingsStore: AppSettingsStore(useSharedPreferences: false),
        onOpenHometownPicker: () {},
        audioBridge: _SpyWebAudioBridge(),
      ),
    ];

    for (final w in widgets) {
      await tester.pumpWidget(MaterialApp(home: w));
      await tester.pumpAndSettle();
      for (final elem in find.byType(Text).evaluate()) {
        final txt = (elem.widget as Text).data ?? '';
        expect(forbidden.hasMatch(txt), isFalse, reason: 'Leaked UI string: "$txt"');
      }
    }

    await tester.pumpWidget(
      MaterialApp(
        home: Builder(
          builder: (ctx) => TextButton(
            onPressed: () => showVaaniLegalDialog(ctx),
            child: const Text('OpenLegal'),
          ),
        ),
      ),
    );
    await tester.tap(find.text('OpenLegal'));
    await tester.pumpAndSettle();
    for (final elem in find.byType(Text).evaluate()) {
      final txt = (elem.widget as Text).data ?? '';
      expect(forbidden.hasMatch(txt), isFalse, reason: 'Leaked legal dialog text: "$txt"');
    }
  });

  testWidgets(
      '127. Narrow 360x780 mobile responsive audit passes with zero overflow across upgraded v2.2.0 screens',
      (tester) async {
    tester.view.physicalSize = const Size(360, 780);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    FlutterErrorDetails? overflowErr;
    final prevHandler = FlutterError.onError;
    FlutterError.onError = (details) {
      if (details.exceptionAsString().contains('RenderFlex overflowed')) {
        overflowErr = details;
      }
      prevHandler?.call(details);
    };
    addTearDown(() => FlutterError.onError = prevHandler);

    await tester.pumpWidget(
      MaterialApp(
        home: DocumentAiScreen(
          targetMatch: resolver.resolve('Kanpur'),
          settingsStore: AppSettingsStore(useSharedPreferences: false),
          offlinePrivacyOnly: true,
          onOpenHometownPicker: () {},
        ),
      ),
    );
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.byKey(const Key('doc_sample_card_gst_invoice')));
    await tester.tap(find.byKey(const Key('doc_sample_card_gst_invoice')));
    await tester.pumpAndSettle();

    await tester.pumpWidget(
      MaterialApp(
        home: SmartFrameScreen(
          targetMatch: resolver.resolve('English'),
          settingsStore: AppSettingsStore(useSharedPreferences: false),
          onOpenHometownPicker: () {},
          initialPillar: 1,
          audioBridge: _SpyWebAudioBridge(),
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.pumpWidget(
      MaterialApp(
        home: VoiceAgentStudioScreen(
          targetMatch: resolver.resolve('Lucknow'),
          settingsStore: AppSettingsStore(useSharedPreferences: false),
        ),
      ),
    );
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('Insights & A/B Verify'));
    await tester.tap(find.text('Insights & A/B Verify'));
    await tester.pumpAndSettle();

    expect(overflowErr, isNull, reason: 'Overflowed at 360x780: $overflowErr');
  });

  testWidgets('128. HomeShowcaseScreen displays v2.2.0 unified release badge cleanly',
      (tester) async {
    tester.view.physicalSize = const Size(1280, 900);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    await tester.pumpWidget(
      MaterialApp(
        home: HomeShowcaseScreen(
          targetMatch: resolver.resolve('Kanpur'),
          onNavigateTab: (_) {},
          settingsStore: AppSettingsStore(useSharedPreferences: false),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.textContaining('v2.2.0'), findsWidgets);
    expect(find.textContaining('v2.1.0'), findsNothing);
  });
}

class _SpyOsShareBridge implements OsShareBridge {
  _SpyOsShareBridge({this.pickedAudio});

  final PickedAudioFile? pickedAudio;
  final StreamController<OsSharedIntent> _ctrl =
      StreamController<OsSharedIntent>.broadcast();

  @override
  Future<OsSharedIntent?> consumeInitialIntent() async => null;

  @override
  Stream<OsSharedIntent> get onSharedIntent => _ctrl.stream;

  @override
  Future<PickedAudioFile?> pickAudioFile() async => pickedAudio;

  @override
  void dispose() {
    unawaited(_ctrl.close());
  }
}

class _SpyDocExportBridge implements DocFileBridge {
  final List<String> savedFilenames = <String>[];
  final List<Uint8List> savedBytes = <Uint8List>[];

  @override
  bool get isFilePickerSupported => true;

  @override
  bool get isCameraCaptureSupported => true;

  @override
  Future<PickedDocumentFile?> pickFile({bool captureCamera = false}) async =>
      PickedDocumentFile(
        filename: 'visa_guide.pdf',
        bytes: Uint8List.fromList(utf8.encode('%PDF-1.4 sample')),
        mimeType: 'application/pdf',
      );

  @override
  Future<bool> saveExportFile({
    required Uint8List bytes,
    required String filename,
    required String mimeType,
  }) async {
    savedFilenames.add(filename);
    savedBytes.add(bytes);
    return true;
  }
}
