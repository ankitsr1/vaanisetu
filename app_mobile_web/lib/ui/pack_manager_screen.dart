import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../edge/edge_engine.dart';
import '../models/s2s_models.dart';
import '../network/pwa_install.dart';
import '../storage/pack_manager.dart';
import 'settings_sheet.dart';
import 'widgets/vaanisetu_brand_logo.dart';

class PackManagerScreen extends StatefulWidget {
  const PackManagerScreen({
    super.key,
    required this.packs,
    required this.packManager,
    this.isOnWifi = true,
    this.backendBaseUrl = '',
    this.deviceRamGb = 6.0,
    this.onPacksChanged,
    this.edgeEngine,
  });

  final List<EdgePack> packs;
  final PackManagerService packManager;
  final bool isOnWifi;
  final String backendBaseUrl;
  final double deviceRamGb;
  final VoidCallback? onPacksChanged;
  final EdgeS2SEngine? edgeEngine;

  @override
  State<PackManagerScreen> createState() => _PackManagerScreenState();
}

class _PackManagerScreenState extends State<PackManagerScreen> {
  String? _statusMessage;
  PackCategory _selectedCategory = PackCategory.all;
  bool _refreshing = false;
  bool _runningSelfTest = false;
  OfflineSelfTestReport? _selfTestReport;
  late List<EdgePack> _catalog = widget.packs;

  Future<void> _runOfflineSelfTest() async {
    setState(() => _runningSelfTest = true);
    final engine = widget.edgeEngine ?? Tier2SherpaMithiEngine();
    try {
      final report = await engine.runSelfTest(
        installedPackIds: widget.packManager.installedPackIds.toList(growable: false),
      );
      if (!mounted) return;
      setState(() {
        _runningSelfTest = false;
        _selfTestReport = report;
      });
    } finally {
      if (widget.edgeEngine == null) {
        await engine.dispose();
      }
    }
  }

  @override
  void didUpdateWidget(covariant PackManagerScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.packs != oldWidget.packs && widget.packs.isNotEmpty) {
      _catalog = widget.packs;
    }
  }

  Future<void> _refreshCatalog() async {
    setState(() {
      _refreshing = true;
      _statusMessage = 'Checking Hugging Face Hub catalog...';
    });
    final fresh = await PackManagerService.fetchRemoteCatalog(
      backendBaseUrl: widget.backendBaseUrl,
    );
    if (!mounted) return;
    setState(() {
      _refreshing = false;
      if (fresh != null && fresh.isNotEmpty) {
        _catalog = fresh;
        _statusMessage = 'Synced ${fresh.length} verified offline packs from CDN.';
      } else {
        _statusMessage = 'Using bundled offline pack manifest (${_catalog.length} packs).';
      }
    });
  }

  Future<void> _installPack(EdgePack pack) async {
    setState(() => _statusMessage = 'Downloading & verifying SHA-256 for ${pack.friendlyName}...');
    try {
      await widget.packManager.downloadAndVerifyPack(
        pack,
        isOnWifi: widget.isOnWifi,
        onProgress: (_) {
          if (mounted) setState(() {});
        },
      );
      widget.onPacksChanged?.call();
      if (!mounted) return;
      setState(() => _statusMessage = '${pack.friendlyName} verified cleanly (SHA-256 OK).');
    } catch (err) {
      if (!mounted) return;
      setState(() => _statusMessage = err.toString());
    }
  }

  Future<void> _removePack(EdgePack pack) async {
    await widget.packManager.deletePack(pack.packId);
    widget.onPacksChanged?.call();
    if (!mounted) return;
    setState(() => _statusMessage = 'Removed ${pack.friendlyName} from local storage.');
  }

  Future<void> _copyCdnUrl(EdgePack pack) async {
    await Clipboard.setData(ClipboardData(text: pack.downloadUrl));
    if (!mounted) return;
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(
        SnackBar(content: Text('Copied Hugging Face CDN link for ${pack.packId}')),
      );
  }

  void _showPackDetailsSheet(EdgePack pack) {
    final scheme = Theme.of(context).colorScheme;
    final installed = widget.packManager.installedPackIds.contains(pack.packId);
    final tierLabel = pack.tier == 'FLAGSHIP_EDGE'
        ? 'Tier 1 Flagship (>= 8 GB RAM)'
        : 'Tier 2 Mid-Range (>= 4 GB RAM)';

    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      backgroundColor: Colors.transparent,
      builder: (ctx) => Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 660),
          child: Material(
            color: scheme.surface,
            borderRadius: const BorderRadius.vertical(top: Radius.circular(24)),
            clipBehavior: Clip.antiAlias,
            child: SingleChildScrollView(
              padding: const EdgeInsets.fromLTRB(20, 14, 20, 28),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                mainAxisSize: MainAxisSize.min,
                children: <Widget>[
                  Center(
                    child: Container(
                      width: 40,
                      height: 4,
                      decoration: BoxDecoration(
                        color: scheme.outline,
                        borderRadius: BorderRadius.circular(2),
                      ),
                    ),
                  ),
                  const SizedBox(height: 14),
                  Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: <Widget>[
                            Text(
                              pack.friendlyName,
                              style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700),
                            ),
                            const SizedBox(height: 2),
                            Text(
                              '${pack.packId} · $tierLabel',
                              style: TextStyle(
                                fontSize: 12.5,
                                color: scheme.onSurface.withValues(alpha: 0.7),
                              ),
                            ),
                          ],
                        ),
                      ),
                      IconButton(
                        onPressed: () => Navigator.of(ctx).pop(),
                        icon: const Icon(Icons.close),
                      ),
                    ],
                  ),
                  const SizedBox(height: 12),
                  Wrap(
                    spacing: 8,
                    runSpacing: 6,
                    children: <Widget>[
                      _MetaBadge(label: pack.formattedSize, icon: Icons.storage_rounded),
                      _MetaBadge(
                        label: '${pack.minRamGb.toStringAsFixed(1)} GB min RAM',
                        icon: Icons.memory_rounded,
                      ),
                      _MetaBadge(label: pack.license, icon: Icons.gavel_rounded),
                    ],
                  ),
                  const SizedBox(height: 12),
                  Text(
                    'Supported Languages (${pack.languages.length})',
                    style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 13),
                  ),
                  const SizedBox(height: 4),
                  Text(
                    pack.languages.map((c) => c.toUpperCase()).join(', '),
                    style: TextStyle(fontSize: 12.5, color: scheme.onSurface.withValues(alpha: 0.78)),
                  ),
                  const SizedBox(height: 12),
                  const Text(
                    'Attribution & License',
                    style: TextStyle(fontWeight: FontWeight.w700, fontSize: 13),
                  ),
                  const SizedBox(height: 4),
                  Text(pack.attribution, style: const TextStyle(fontSize: 12.5)),
                  const SizedBox(height: 12),
                  const Text(
                    'Full SHA-256 Digest',
                    style: TextStyle(fontWeight: FontWeight.w700, fontSize: 13),
                  ),
                  const SizedBox(height: 4),
                  SelectableText(
                    pack.sha256,
                    style: TextStyle(
                      fontFamily: 'monospace',
                      fontSize: 11.5,
                      color: scheme.primary,
                    ),
                  ),
                  const SizedBox(height: 12),
                  const Text(
                    'Hugging Face Hub CDN URL',
                    style: TextStyle(fontWeight: FontWeight.w700, fontSize: 13),
                  ),
                  const SizedBox(height: 4),
                  SelectableText(
                    pack.downloadUrl,
                    style: const TextStyle(fontSize: 12),
                  ),
                  const SizedBox(height: 16),
                  Wrap(
                    spacing: 10,
                    runSpacing: 8,
                    children: <Widget>[
                      FilledButton.icon(
                        key: Key('copy_pack_url_${pack.packId}'),
                        onPressed: () => _copyCdnUrl(pack),
                        icon: const Icon(Icons.copy_rounded, size: 17),
                        label: const Text('Copy Hugging Face URL'),
                      ),
                      if (!kIsWeb)
                        installed
                            ? FilledButton.tonalIcon(
                                onPressed: () {
                                  Navigator.of(ctx).pop();
                                  _removePack(pack);
                                },
                                icon: const Icon(Icons.delete_outline, size: 17),
                                label: const Text('Remove Pack'),
                              )
                            : OutlinedButton.icon(
                                onPressed: () {
                                  Navigator.of(ctx).pop();
                                  _installPack(pack);
                                },
                                icon: const Icon(Icons.download_rounded, size: 17),
                                label: const Text('Download & Verify SHA-256'),
                              ),
                    ],
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  Widget _buildPackTile(EdgePack pack, ColorScheme scheme) {
    final installed = widget.packManager.installedPackIds.contains(pack.packId);
    final progress = widget.packManager.downloadProgress[pack.packId];
    final compat = PackManagerService.compatibilityLabel(
      pack,
      deviceRamGb: widget.deviceRamGb,
      isWebPlatform: kIsWeb,
    );
    final shortSha = pack.sha256.length >= 12 ? pack.sha256.substring(0, 12) : pack.sha256;

    return Card(
      key: Key('pack_card_${pack.packId}'),
      margin: const EdgeInsets.only(bottom: 10),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: () => _showPackDetailsSheet(pack),
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        Text(
                          pack.friendlyName,
                          style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 14.5),
                        ),
                        const SizedBox(height: 2),
                        Text(
                          pack.packId,
                          style: TextStyle(
                            fontSize: 11.5,
                            color: scheme.onSurface.withValues(alpha: 0.6),
                          ),
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(width: 8),
                  if (kIsWeb)
                    FilledButton.tonalIcon(
                      key: Key('inspect_pack_${pack.packId}'),
                      onPressed: () => _showPackDetailsSheet(pack),
                      icon: const Icon(Icons.info_outline_rounded, size: 17),
                      label: const Text('Details & CDN'),
                    )
                  else if (installed)
                    FilledButton.tonalIcon(
                      key: Key('delete_pack_${pack.packId}'),
                      onPressed: () => _removePack(pack),
                      icon: const Icon(Icons.delete_outline, size: 17),
                      label: const Text('Remove'),
                    )
                  else
                    FilledButton.icon(
                      key: Key('install_pack_${pack.packId}'),
                      onPressed: () => _installPack(pack),
                      icon: const Icon(Icons.download_rounded, size: 17),
                      label: const Text('Download'),
                    ),
                ],
              ),
              const SizedBox(height: 8),
              Text(
                pack.attribution,
                style: TextStyle(fontSize: 12.5, color: scheme.onSurface.withValues(alpha: 0.78)),
              ),
              const SizedBox(height: 10),
              Wrap(
                spacing: 8,
                runSpacing: 6,
                children: <Widget>[
                  _MetaBadge(label: pack.formattedSize, icon: Icons.storage_rounded),
                  _MetaBadge(
                    label: '${pack.languages.length} ${pack.languages.length == 1 ? "language" : "languages"}',
                    icon: Icons.language_rounded,
                  ),
                  _MetaBadge(label: pack.license, icon: Icons.gavel_rounded),
                  _MetaBadge(
                    label: compat,
                    icon: Icons.memory_rounded,
                    highlight: widget.deviceRamGb >= pack.minRamGb ? scheme.tertiary : scheme.secondary,
                  ),
                  _MetaBadge(label: 'SHA256 $shortSha...', icon: Icons.fingerprint_rounded),
                ],
              ),
              if (progress != null && progress > 0 && progress < 1.0) ...<Widget>[
                const SizedBox(height: 10),
                LinearProgressIndicator(value: progress),
              ],
            ],
          ),
        ),
      ),
    );
  }

  String _chipText(PackCategory cat, Map<PackCategory, List<EdgePack>> grouped) {
    if (cat == PackCategory.all) {
      return '${cat.chipLabel} (${_catalog.length})';
    }
    final count = (grouped[cat] ?? const <EdgePack>[]).length;
    return '${cat.chipLabel} ($count)';
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final usedMb = (widget.packManager.installedTotalBytes / (1024 * 1024)).toStringAsFixed(1);
    final grouped = PackManagerService.groupPacksByCategory(_catalog);
    final visibleCategories = _selectedCategory == PackCategory.all
        ? const <PackCategory>[
            PackCategory.translation,
            PackCategory.asr,
            PackCategory.voice,
          ]
        : <PackCategory>[_selectedCategory];

    return Scaffold(
      appBar: AppBar(
        title: const Text('Offline Packs & Licenses'),
        actions: <Widget>[
          IconButton(
            key: const Key('refresh_catalog_button'),
            onPressed: _refreshing ? null : _refreshCatalog,
            tooltip: 'Refresh Catalog',
            icon: _refreshing
                ? const SizedBox(
                    width: 18,
                    height: 18,
                    child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white),
                  )
                : const Icon(Icons.refresh_rounded),
          ),
        ],
      ),
      body: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 920),
          child: ListView(
            padding: const EdgeInsets.all(16),
            children: <Widget>[
              if (kIsWeb)
                Card(
                  margin: const EdgeInsets.only(bottom: 12),
                  color: scheme.secondary.withValues(alpha: 0.08),
                  child: ListTile(
                    leading: const Icon(Icons.public_rounded),
                    title: Text(
                      '${_catalog.length} Offline Packs Ready via Hugging Face CDN',
                      style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 13.5),
                    ),
                    subtitle: const Text(
                      'Tap any pack to inspect SHA-256 verification hashes & copy Hugging Face URLs. On-device offline execution runs in VaaniSetu Android & iOS apps.',
                      style: TextStyle(fontSize: 12),
                    ),
                    trailing: canPromptPwaInstall()
                        ? FilledButton.tonal(
                            onPressed: () async {
                              await promptPwaInstall();
                            },
                            child: const Text('Install App'),
                          )
                        : TextButton(
                            onPressed: _refreshing ? null : _refreshCatalog,
                            child: const Text('Sync CDN'),
                          ),
                  ),
                ),
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Row(
                        children: <Widget>[
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: <Widget>[
                                const Text(
                                  'Wi-Fi Only Downloads',
                                  style: TextStyle(fontWeight: FontWeight.w700, fontSize: 15),
                                ),
                                Text(
                                  '${_catalog.length} verified packs · Installed: $usedMb MB · HF Hub CDN',
                                  style: TextStyle(
                                    fontSize: 12,
                                    color: scheme.onSurface.withValues(alpha: 0.7),
                                  ),
                                ),
                              ],
                            ),
                          ),
                          Switch.adaptive(
                            key: const Key('wifi_only_switch'),
                            value: widget.packManager.wifiOnly,
                            activeThumbColor: scheme.secondary,
                            onChanged: (val) => setState(() => widget.packManager.wifiOnly = val),
                          ),
                        ],
                      ),
                      if (_statusMessage != null) ...<Widget>[
                        const Divider(height: 16),
                        Text(
                          _statusMessage!,
                          style: TextStyle(fontSize: 12.5, color: scheme.primary),
                        ),
                      ],
                      const Divider(height: 16),
                      SizedBox(
                        key: const Key('offline_selftest_card'),
                        width: double.infinity,
                        child: Wrap(
                          spacing: 10,
                          runSpacing: 8,
                          alignment: WrapAlignment.spaceBetween,
                          crossAxisAlignment: WrapCrossAlignment.center,
                          children: <Widget>[
                            Text(
                              'Offline Readiness · sherpa_onnx & SHA-256 Check',
                              style: TextStyle(
                                fontSize: 12,
                                fontWeight: FontWeight.w600,
                                color: scheme.onSurface.withValues(alpha: 0.78),
                              ),
                            ),
                            FilledButton.tonalIcon(
                              key: const Key('run_offline_selftest_button'),
                              onPressed: _runningSelfTest ? null : _runOfflineSelfTest,
                              icon: _runningSelfTest
                                  ? const SizedBox(
                                      width: 14,
                                      height: 14,
                                      child: CircularProgressIndicator(strokeWidth: 2),
                                    )
                                  : const Icon(Icons.verified_outlined, size: 16),
                              label: Text(_runningSelfTest ? 'Testing...' : 'Run Offline Self-Test'),
                            ),
                          ],
                        ),
                      ),
                      if (_selfTestReport != null) ...<Widget>[
                        const SizedBox(height: 8),
                        Text(
                          _selfTestReport!.summary,
                          key: const Key('offline_selftest_result'),
                          style: TextStyle(
                            fontSize: 12,
                            fontWeight: FontWeight.w700,
                            color: _selfTestReport!.airplaneModeReady
                                ? scheme.tertiary
                                : scheme.primary,
                          ),
                        ),
                      ],
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 12),
              Wrap(
                key: const Key('pack_category_wrap'),
                spacing: 8,
                runSpacing: 8,
                children: PackCategory.values.map((cat) {
                  final selected = _selectedCategory == cat;
                  return FilterChip(
                    key: Key('pack_filter_${cat.id}'),
                    selected: selected,
                    label: Text(_chipText(cat, grouped)),
                    onSelected: (_) => setState(() => _selectedCategory = cat),
                  );
                }).toList(growable: false),
              ),
              const SizedBox(height: 12),
              if (_catalog.isEmpty)
                const Card(
                  child: Padding(
                    padding: EdgeInsets.all(16),
                    child: Text(
                      'No packs currently loaded. Tap Refresh to sync the Hugging Face catalog.',
                    ),
                  ),
                )
              else
                ...visibleCategories.map((cat) {
                  final items = grouped[cat] ?? const <EdgePack>[];
                  if (items.isEmpty) return const SizedBox.shrink();
                  return ExpansionTile(
                    initiallyExpanded: true,
                    tilePadding: const EdgeInsets.symmetric(horizontal: 6),
                    title: Text(
                      '${cat.sectionTitle} · ${items.length} Packs',
                      style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 15),
                    ),
                    children: items
                        .map((pack) => _buildPackTile(pack, scheme))
                        .toList(growable: false),
                  );
                }),
              const SizedBox(height: 12),
              Card(
                color: scheme.primary.withValues(alpha: 0.05),
                child: Padding(
                  padding: const EdgeInsets.all(16),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      const Center(
                        child: Padding(
                          padding: EdgeInsets.only(bottom: 12),
                          child: VaaniSetuBrandLogo.lockup(height: 84),
                        ),
                      ),
                      Row(
                        children: <Widget>[
                          const Expanded(
                            child: Text(
                              'About VaaniSetu · $kAppCompanyName',
                              style: TextStyle(fontWeight: FontWeight.w700, fontSize: 14),
                            ),
                          ),
                          TextButton(
                            onPressed: () => showVaaniLegalDialog(context),
                            child: const Text('Privacy & Terms'),
                          ),
                        ],
                      ),
                      const SizedBox(height: 4),
                      const Text(
                        '$kAppTitleFull\n'
                        '$kCopyrightNotice\n'
                        'Organization: $kAppCompanyName ($kCompanyWebsiteUrl)\n'
                        'Principal Architect: $kArchitectName ($kArchitectEmail)\n'
                        'Website: $kCanonicalWebUrl',
                        style: TextStyle(fontSize: 12.5, height: 1.45),
                      ),
                      const SizedBox(height: 8),
                      const Text(
                        'Built with Indic-Transcribe-core and Indic-Speak from Bodhan AI / AI4Bharat (Indic Open Model License v1.0). '
                        'Includes AI4Bharat IndicTrans2 & IndicConformer (MIT), Oomni Mithi v1 Flash (Apache-2.0), Silero VAD (MIT), and CC-BY-4.0 datasets (zero CC-BY-NC-4.0 checkpoints). '
                        'DPDP Act 2023 compliant: audio is never retained on server.',
                        style: TextStyle(fontSize: 12, height: 1.45),
                      ),
                    ],
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _MetaBadge extends StatelessWidget {
  const _MetaBadge({
    required this.label,
    required this.icon,
    this.highlight,
  });

  final String label;
  final IconData icon;
  final Color? highlight;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final tint = highlight ?? scheme.onSurface.withValues(alpha: 0.72);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
      decoration: BoxDecoration(
        color: scheme.surfaceContainer,
        borderRadius: BorderRadius.circular(10),
        border: Border.all(color: scheme.outline.withValues(alpha: 0.65)),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          Icon(icon, size: 13, color: tint),
          const SizedBox(width: 4),
          Text(
            label,
            style: TextStyle(fontSize: 11, fontWeight: FontWeight.w600, color: tint),
          ),
        ],
      ),
    );
  }
}
