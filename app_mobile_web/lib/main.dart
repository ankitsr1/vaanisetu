import 'dart:async';

import 'package:flutter/services.dart' show rootBundle;
import 'package:material_ui/material_ui.dart';

import 'core/hometown_resolver.dart';
import 'edge/edge_engine.dart';
import 'edge/hardware_router.dart';
import 'models/s2s_models.dart';
import 'network/os_share_bridge.dart';
import 'network/s2s_ws_client.dart';
import 'storage/app_settings.dart';
import 'storage/pack_manager.dart';
import 'storage/pack_storage_io.dart';
import 'theme/app_theme.dart';
import 'ui/content_studio_screen.dart';
import 'ui/document_ai_screen.dart';
import 'ui/home_showcase_screen.dart';
import 'ui/hometown_picker_screen.dart';
import 'ui/pack_manager_screen.dart';
import 'ui/smart_frame_screen.dart';
import 'ui/translator_screen.dart';
import 'ui/voice_agent_studio_screen.dart';
import 'ui/widgets/vaanisetu_brand_logo.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();

  final rawHometownJson = await rootBundle.loadString('assets/hometown_to_lang_india.json');
  final resolver = HometownResolver.fromJsonString(rawHometownJson);

  var bundledPacks = const <EdgePack>[];
  try {
    final rawManifest = await rootBundle.loadString('assets/phase3_pack_manifest.json');
    bundledPacks = PackManagerService.parseManifestJson(rawManifest);
  } catch (_) {
    bundledPacks = const <EdgePack>[];
  }

  final settingsStore = AppSettingsStore(autoResolveRuntimeConfig: true);
  await settingsStore.load();
  try {
    await settingsStore.resolveRemoteRuntimeConfig().timeout(const Duration(milliseconds: 1800));
  } catch (_) {
    // Preserve fast offline startup if /runtime-config.json is unreachable within 1800ms.
  }

  runApp(
    VaaniSetuApp(
      resolver: resolver,
      initialPacks: bundledPacks,
      settingsStore: settingsStore,
    ),
  );
}

class VaaniSetuApp extends StatefulWidget {
  const VaaniSetuApp({
    super.key,
    required this.resolver,
    this.packManager,
    this.edgeEngine,
    this.initialPacks = const <EdgePack>[],
    this.settingsStore,
    this.wsClient,
    this.osShareBridge,
    this.initialTabIndex = 6,
  });

  final HometownResolver resolver;
  final PackManagerService? packManager;
  final EdgeS2SEngine? edgeEngine;
  final List<EdgePack> initialPacks;
  final AppSettingsStore? settingsStore;
  final S2SWebSocketClient? wsClient;
  final OsShareBridge? osShareBridge;
  final int initialTabIndex;

  @override
  State<VaaniSetuApp> createState() => _VaaniSetuAppState();
}

class _VaaniSetuAppState extends State<VaaniSetuApp> {
  final HardwareRouter _router = const HardwareRouter();
  late final PackManagerService _packManager =
      widget.packManager ?? PackManagerService(storageIo: createPlatformPackStorageIo());
  late final AppSettingsStore _settingsStore =
      widget.settingsStore ?? AppSettingsStore(useSharedPreferences: false);
  late final OsShareBridge _osShareBridge =
      widget.osShareBridge ?? createOsShareBridge();
  final ValueNotifier<OsSharedIntent?> _incomingAudioTrigger =
      ValueNotifier<OsSharedIntent?>(null);
  final ValueNotifier<String?> _incomingTextTrigger =
      ValueNotifier<String?>(null);
  final ValueNotifier<OsSharedIntent?> _incomingDocTrigger =
      ValueNotifier<OsSharedIntent?>(null);
  StreamSubscription<OsSharedIntent>? _osShareSub;

  late HometownMatch _selectedTarget;
  late List<EdgePack> _packs;
  late int _tabIndex;
  static const List<int> _desktopRailOrder = <int>[6, 1, 2, 7, 4, 5, 0, 3];

  int _initialTabFromUrl() {
    final rawTab = Uri.base.queryParameters['tab']?.trim().toLowerCase() ?? '';
    switch (rawTab) {
      case 'home':
        return 6;
      case 'hometown':
        return 0;
      case 'speak':
        return 1;
      case 'docs':
        return 2;
      case 'packs':
        return 3;
      case 'agents':
        return 4;
      case 'studio':
        return 5;
      case 'smart-frame':
      case 'ar':
        return 7;
      default:
        return widget.initialTabIndex;
    }
  }

  Future<void> _openMobileMoreSheet(BuildContext sheetContext) async {
    final chosen = await showModalBottomSheet<int>(
      context: sheetContext,
      isScrollControlled: true,
      builder: (ctx) => SafeArea(
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: <Widget>[
              ListTile(
                dense: true,
                key: const Key('more_sheet_smart_frame'),
                leading: const Icon(Icons.view_in_ar_rounded),
                title: const Text('Smart AI Frame™ (AR)'),
                subtitle: const Text('Q-Translate AI™ · Q-Vision AI™ · Q-AR Nexus™'),
                onTap: () => Navigator.of(ctx).pop(7),
              ),
              ListTile(
                dense: true,
                key: const Key('more_sheet_studio'),
                leading: const Icon(Icons.graphic_eq_rounded),
                title: const Text('Content Studio & Playground'),
                subtitle: const Text('Own voices, transliteration & live model registry'),
                onTap: () => Navigator.of(ctx).pop(5),
              ),
              ListTile(
                dense: true,
                key: const Key('more_sheet_hometown'),
                leading: const Icon(Icons.location_on_outlined),
                title: const Text('Hometown & Script Picker'),
                subtitle: const Text('Choose any district across 22 scheduled Indian languages'),
                onTap: () => Navigator.of(ctx).pop(0),
              ),
              ListTile(
                dense: true,
                key: const Key('more_sheet_packs'),
                leading: const Icon(Icons.download_for_offline_outlined),
                title: const Text('Offline Language Packs'),
                subtitle: const Text('Manage airplane-mode on-device packs'),
                onTap: () => Navigator.of(ctx).pop(3),
              ),
            ],
          ),
        ),
      ),
    );
    if (chosen != null && mounted) {
      setState(() => _tabIndex = chosen);
    }
  }

  @override
  void initState() {
    super.initState();
    _tabIndex = _initialTabFromUrl();
    _packs = widget.initialPacks;
    _selectedTarget = widget.resolver.resolve(_settingsStore.value.selectedTargetQuery);
    _settingsStore.addListener(_onSettingsUpdated);
    _osShareSub = _osShareBridge.onSharedIntent.listen(_handleIncomingOsIntent);
    unawaited(_consumeInitialOsIntent());
    if (_settingsStore.autoResolveRuntimeConfig) {
      unawaited(_settingsStore.resolveRemoteRuntimeConfig());
    }
    if (_packs.isNotEmpty) {
      unawaited(_restoreLocalPacks());
      unawaited(_syncRemotePacksInBackground());
    }
  }

  Future<void> _restoreLocalPacks() async {
    await _packManager.restoreInstalledPacks(_packs);
    if (mounted) setState(() {});
  }

  @override
  void dispose() {
    _settingsStore.removeListener(_onSettingsUpdated);
    unawaited(_osShareSub?.cancel());
    _incomingAudioTrigger.dispose();
    _incomingTextTrigger.dispose();
    _incomingDocTrigger.dispose();
    if (widget.osShareBridge == null) {
      _osShareBridge.dispose();
    }
    super.dispose();
  }

  Future<void> _consumeInitialOsIntent() async {
    final intent = await _osShareBridge.consumeInitialIntent();
    if (!mounted || intent == null) return;
    _handleIncomingOsIntent(intent);
  }

  void _handleIncomingOsIntent(OsSharedIntent intent) {
    if (!mounted) return;
    if (intent.kind == 'audio' && intent.bytes != null && intent.bytes!.isNotEmpty) {
      _incomingAudioTrigger.value = intent;
      setState(() => _tabIndex = 1);
    } else if (intent.kind == 'document' && intent.bytes != null && intent.bytes!.isNotEmpty) {
      _incomingDocTrigger.value = intent;
      setState(() => _tabIndex = 2);
    } else if (intent.kind == 'text' && (intent.text?.trim().isNotEmpty ?? false)) {
      _incomingTextTrigger.value = intent.text!.trim();
      setState(() => _tabIndex = 1);
    }
  }

  void _onSettingsUpdated() {
    if (mounted) {
      setState(() {});
    }
  }

  Future<void> _syncRemotePacksInBackground() async {
    final refreshed = await PackManagerService.fetchRemoteCatalog(
      backendBaseUrl: _settingsStore.value.backendWsUrl,
    );
    if (refreshed != null && refreshed.isNotEmpty && mounted) {
      setState(() => _packs = refreshed);
    }
  }

  RoutingDecision _computeDecision() {
    return _router.selectTier(
      DeviceTelemetry(
        totalRamGb: 6.0,
        freeRamGb: 2.6,
        freeStorageGb: 8.0,
        downloadedPacks: _packManager.installedPackIds.toList(growable: false),
        targetLang: _selectedTarget.language.code,
        offlinePrivacyOnly: _settingsStore.value.offlinePrivacyOnly,
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final decision = _computeDecision();
    final settings = _settingsStore.value;

    final pages = <Widget>[
      HometownPickerScreen(
        resolver: widget.resolver,
        initialSelection: _selectedTarget,
        onTargetSelected: (match) {
          setState(() {
            _selectedTarget = match;
            _tabIndex = 1;
          });
          unawaited(
            _settingsStore.update(
              settings.copyWith(selectedTargetQuery: match.hometown?.city ?? match.language.code),
            ),
          );
        },
      ),
      TranslatorScreen(
        targetMatch: _selectedTarget,
        routingDecision: decision,
        offlinePrivacyOnly: settings.offlinePrivacyOnly,
        onOfflinePrivacyChanged: (val) {
          unawaited(_settingsStore.update(settings.copyWith(offlinePrivacyOnly: val)));
          setState(() {});
        },
        onOpenHometownPicker: () => setState(() => _tabIndex = 0),
        onOpenPacksTab: () => setState(() => _tabIndex = 3),
        onQuickSwitchTargetQuery: (query) {
          final next = widget.resolver.resolve(query);
          setState(() => _selectedTarget = next);
          unawaited(
            _settingsStore.update(
              settings.copyWith(
                selectedTargetQuery: next.hometown?.city ?? next.language.code,
              ),
            ),
          );
        },
        settingsStore: _settingsStore,
        edgeEngine: widget.edgeEngine ?? Tier2SherpaMithiEngine(),
        wsClient: widget.wsClient,
        osShareBridge: _osShareBridge,
        incomingAudioTrigger: _incomingAudioTrigger,
        incomingTextTrigger: _incomingTextTrigger,
      ),
      DocumentAiScreen(
        targetMatch: _selectedTarget,
        settingsStore: _settingsStore,
        offlinePrivacyOnly: settings.offlinePrivacyOnly,
        onOpenHometownPicker: () => setState(() => _tabIndex = 0),
        incomingDocumentTrigger: _incomingDocTrigger,
      ),
      PackManagerScreen(
        packs: _packs,
        packManager: _packManager,
        backendBaseUrl: settings.backendWsUrl,
        onPacksChanged: () => setState(() {}),
        edgeEngine: widget.edgeEngine,
      ),
      VoiceAgentStudioScreen(
        targetMatch: _selectedTarget,
        settingsStore: _settingsStore,
      ),
      ContentStudioScreen(
        targetMatch: _selectedTarget,
        settingsStore: _settingsStore,
      ),
      HomeShowcaseScreen(
        targetMatch: _selectedTarget,
        settingsStore: _settingsStore,
        onNavigateTab: (idx) => setState(() => _tabIndex = idx),
      ),
      SmartFrameScreen(
        targetMatch: _selectedTarget,
        settingsStore: _settingsStore,
        onOpenHometownPicker: () => setState(() => _tabIndex = 0),
      ),
    ];

    return MaterialApp(
      title: kAppBrandName,
      debugShowCheckedModeBanner: false,
      theme: AppTheme.lightTheme(),
      darkTheme: AppTheme.darkTheme(),
      themeMode: settings.themeMode,
      home: LayoutBuilder(
        builder: (context, constraints) {
          final isWide = constraints.maxWidth >= 768;
          if (isWide) {
            return Scaffold(
              body: Row(
                children: <Widget>[
                  NavigationRail(
                    key: const Key('desktop_navigation_rail'),
                    selectedIndex: _desktopRailOrder.indexOf(_tabIndex).clamp(0, 7),
                    labelType: NavigationRailLabelType.all,
                    leading: const Padding(
                      padding: EdgeInsets.symmetric(vertical: 8),
                      child: Column(
                        children: <Widget>[
                          VaaniSetuBrandLogo.mark(size: 32),
                          SizedBox(height: 4),
                          Text(
                            kAppBrandName,
                            style: TextStyle(fontSize: 10.5, fontWeight: FontWeight.w700),
                          ),
                          Text(
                            'वाणीसेतु',
                            style: TextStyle(fontSize: 9.5, fontWeight: FontWeight.w600),
                          ),
                        ],
                      ),
                    ),
                    onDestinationSelected: (idx) => setState(() => _tabIndex = _desktopRailOrder[idx]),
                    destinations: const <NavigationRailDestination>[
                      NavigationRailDestination(
                        icon: Icon(Icons.auto_awesome_outlined),
                        selectedIcon: Icon(Icons.auto_awesome_rounded),
                        label: Text('Home'),
                      ),
                      NavigationRailDestination(
                        icon: Icon(Icons.mic_none_rounded),
                        selectedIcon: Icon(Icons.mic_rounded),
                        label: Text('Speak'),
                      ),
                      NavigationRailDestination(
                        icon: Icon(Icons.document_scanner_outlined),
                        selectedIcon: Icon(Icons.document_scanner_rounded),
                        label: Text('Docs'),
                      ),
                      NavigationRailDestination(
                        icon: Icon(Icons.view_in_ar_outlined),
                        selectedIcon: Icon(Icons.view_in_ar_rounded),
                        label: Text('AR Frame'),
                      ),
                      NavigationRailDestination(
                        icon: Icon(Icons.support_agent_outlined),
                        selectedIcon: Icon(Icons.support_agent_rounded),
                        label: Text('Agents'),
                      ),
                      NavigationRailDestination(
                        icon: Icon(Icons.graphic_eq_outlined),
                        selectedIcon: Icon(Icons.graphic_eq_rounded),
                        label: Text('Studio'),
                      ),
                      NavigationRailDestination(
                        icon: Icon(Icons.location_on_outlined),
                        selectedIcon: Icon(Icons.location_on),
                        label: Text('Hometown'),
                      ),
                      NavigationRailDestination(
                        icon: Icon(Icons.download_for_offline_outlined),
                        selectedIcon: Icon(Icons.download_for_offline),
                        label: Text('Packs'),
                      ),
                    ],
                    trailing: Expanded(
                      child: Align(
                        alignment: Alignment.bottomCenter,
                        child: Padding(
                          padding: const EdgeInsets.only(bottom: 14),
                          child: IconButton(
                            key: const Key('rail_theme_toggle'),
                            tooltip: settings.themeMode == ThemeMode.dark
                                ? 'Switch to Light Mode'
                                : 'Switch to Dark Mode',
                            icon: Icon(
                              settings.themeMode == ThemeMode.dark
                                  ? Icons.light_mode_rounded
                                  : Icons.dark_mode_rounded,
                            ),
                            onPressed: () {
                              final nextMode = settings.themeMode == ThemeMode.dark
                                  ? ThemeMode.light
                                  : ThemeMode.dark;
                              unawaited(
                                _settingsStore.update(settings.copyWith(themeMode: nextMode)),
                              );
                            },
                          ),
                        ),
                      ),
                    ),
                  ),
                  const VerticalDivider(width: 1, thickness: 1),
                  Expanded(
                    child: IndexedStack(index: _tabIndex, children: pages),
                  ),
                ],
              ),
            );
          }

          return Scaffold(
            body: IndexedStack(index: _tabIndex, children: pages),
            bottomNavigationBar: NavigationBar(
              key: const Key('mobile_navigation_bar'),
              selectedIndex: _tabIndex == 6
                  ? 0
                  : (_tabIndex == 1
                      ? 1
                      : (_tabIndex == 2 ? 2 : (_tabIndex == 4 ? 3 : 4))),
              onDestinationSelected: (idx) {
                if (idx == 0) {
                  setState(() => _tabIndex = 6);
                } else if (idx == 1) {
                  setState(() => _tabIndex = 1);
                } else if (idx == 2) {
                  setState(() => _tabIndex = 2);
                } else if (idx == 3) {
                  setState(() => _tabIndex = 4);
                } else {
                  unawaited(_openMobileMoreSheet(context));
                }
              },
              destinations: const <NavigationDestination>[
                NavigationDestination(
                  icon: Icon(Icons.auto_awesome_outlined),
                  selectedIcon: Icon(Icons.auto_awesome_rounded),
                  label: 'Home',
                ),
                NavigationDestination(
                  icon: Icon(Icons.mic_none_rounded),
                  selectedIcon: Icon(Icons.mic_rounded),
                  label: 'Speak',
                ),
                NavigationDestination(
                  icon: Icon(Icons.document_scanner_outlined),
                  selectedIcon: Icon(Icons.document_scanner_rounded),
                  label: 'Docs',
                ),
                NavigationDestination(
                  icon: Icon(Icons.support_agent_outlined),
                  selectedIcon: Icon(Icons.support_agent_rounded),
                  label: 'Agents',
                ),
                NavigationDestination(
                  icon: Icon(Icons.apps_rounded),
                  selectedIcon: Icon(Icons.apps_rounded),
                  label: 'More',
                ),
              ],
            ),
          );
        },
      ),
    );
  }
}
