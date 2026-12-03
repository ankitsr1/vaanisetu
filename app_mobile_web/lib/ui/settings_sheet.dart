import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../models/s2s_models.dart';
import '../network/pwa_install.dart';
import '../network/s2s_ws_client.dart';
import '../storage/app_settings.dart';
import 'widgets/vaanisetu_brand_logo.dart';

Future<void> showVaaniSettingsSheet(
  BuildContext context, {
  required AppSettingsStore settingsStore,
  Future<HealthProbeResult> Function(String url, {String? apiKey})? onProbeHealth,
}) {
  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    useSafeArea: true,
    backgroundColor: Colors.transparent,
    builder: (ctx) => _SettingsSheetContent(
      settingsStore: settingsStore,
      onProbeHealth: onProbeHealth ?? S2SWebSocketClient.probeServerHealth,
    ),
  );
}

void showVaaniLegalDialog(BuildContext context) {
  showDialog<void>(
    context: context,
    builder: (ctx) => AlertDialog(
      title: const Text('About VaaniSetu, Privacy & Credits'),
      content: const SingleChildScrollView(
        child: SizedBox(
          width: 440,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            mainAxisSize: MainAxisSize.min,
            children: <Widget>[
              Center(
                child: Padding(
                  padding: EdgeInsets.only(bottom: 12),
                  child: VaaniSetuBrandLogo.lockup(height: 76),
                ),
              ),
              Text(
                kAppTitleFull,
                style: TextStyle(fontWeight: FontWeight.w700, fontSize: 15),
              ),
              SizedBox(height: 4),
              Text(
                '$kCopyrightNotice\n'
                'Organization: $kAppCompanyName ($kCompanyWebsiteUrl)\n'
                'Principal Architect: $kArchitectName ($kArchitectEmail)\n'
                'Official Website: $kCanonicalWebUrl',
                style: TextStyle(fontSize: 12.5, height: 1.4),
              ),
              SizedBox(height: 12),
              Text(
                'DPDP Act 2023 Privacy Notice: Raw spoken audio is processed ephemerally in RAM and is never saved to permanent servers or shared with third parties. When Feedback is enabled, only anonymous corrected text phrases you explicitly submit are stored to improve phrasing accuracy.',
                style: TextStyle(fontSize: 12.5, height: 1.4),
              ),
              SizedBox(height: 12),
              Text(
                'Model & Speech Credits:',
                style: TextStyle(fontWeight: FontWeight.w700, fontSize: 13),
              ),
              SizedBox(height: 4),
              Text(
                '• Built with Indic-Transcribe-core and Indic-Speak from Bodhan AI / AI4Bharat (Indic Open Model License v1.0)\n'
                '• AI4Bharat IndicTrans2, IndicConformer & Cadence-Fast (MIT)\n'
                '• AI4Bharat IndicVoices, indicvoices_r & IN22-Conv Datasets (CC-BY-4.0)\n'
                '• Oomni Mithi v1 Flash Voices — Charvi & Satvik (Apache-2.0)\n'
                '• Silero VAD v5 (MIT) · Commercial CC-BY-NC checkpoints blocked.',
                style: TextStyle(fontSize: 12, height: 1.4),
              ),
            ],
          ),
        ),
      ),
      actions: <Widget>[
        FilledButton(
          onPressed: () => Navigator.of(ctx).pop(),
          child: const Text('Close'),
        ),
      ],
    ),
  );
}

class _SettingsSheetContent extends StatefulWidget {
  const _SettingsSheetContent({
    required this.settingsStore,
    required this.onProbeHealth,
  });

  final AppSettingsStore settingsStore;
  final Future<HealthProbeResult> Function(String url, {String? apiKey}) onProbeHealth;

  @override
  State<_SettingsSheetContent> createState() => _SettingsSheetContentState();
}

class _SettingsSheetContentState extends State<_SettingsSheetContent> {
  late final TextEditingController _urlCtrl =
      TextEditingController(text: widget.settingsStore.value.backendWsUrl);
  late final TextEditingController _apiKeyCtrl =
      TextEditingController(text: widget.settingsStore.value.apiKey);

  bool _probing = false;
  HealthProbeResult? _probeResult;

  @override
  void dispose() {
    _urlCtrl.dispose();
    _apiKeyCtrl.dispose();
    super.dispose();
  }

  Future<void> _saveServerFields() async {
    final cleaned = AppSettingsStore.sanitizeBackendUrl(_urlCtrl.text);
    final rawNonEmpty = _urlCtrl.text.trim().isNotEmpty;
    if (rawNonEmpty && cleaned.isEmpty) {
      ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(
        const SnackBar(content: Text('Enter a valid wss://, ws://, https://, or http:// URL.')),
      );
      return;
    }
    await widget.settingsStore.update(
      widget.settingsStore.value.copyWith(
        backendWsUrl: cleaned,
        apiKey: _apiKeyCtrl.text.trim(),
      ),
    );
    if (!mounted) return;
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(
      SnackBar(
        content: Text(
          cleaned.isEmpty
              ? 'Server URL cleared — running in Demo & Offline mode.'
              : 'Saved translation server: $cleaned',
        ),
      ),
    );
  }

  Future<void> _testConnection() async {
    setState(() {
      _probing = true;
      _probeResult = null;
    });
    final res = await widget.onProbeHealth(
      _urlCtrl.text.trim(),
      apiKey: _apiKeyCtrl.text.trim(),
    );
    if (!mounted) return;
    setState(() {
      _probing = false;
      _probeResult = res;
    });
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final current = widget.settingsStore.value;
    final viewInsets = MediaQuery.of(context).viewInsets;

    return Center(
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 680),
        child: Padding(
          padding: EdgeInsets.only(bottom: viewInsets.bottom),
          child: Material(
            color: scheme.surface,
            borderRadius: const BorderRadius.vertical(top: Radius.circular(24)),
            clipBehavior: Clip.antiAlias,
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                Padding(
                  padding: const EdgeInsets.fromLTRB(20, 12, 12, 8),
                  child: Column(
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
                      const SizedBox(height: 10),
                      Row(
                        children: <Widget>[
                          const VaaniSetuBrandLogo.mark(size: 32),
                          const SizedBox(width: 10),
                          const Expanded(
                            child: Text(
                              '$kAppBrandName Settings',
                              style: TextStyle(fontSize: 19, fontWeight: FontWeight.w700),
                            ),
                          ),
                          IconButton(
                            onPressed: () => Navigator.of(context).pop(),
                            icon: const Icon(Icons.close),
                            tooltip: 'Close Settings',
                          ),
                        ],
                      ),
                    ],
                  ),
                ),
                const Divider(height: 1),
                Flexible(
                  child: SingleChildScrollView(
                    padding: const EdgeInsets.fromLTRB(20, 14, 20, 28),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      mainAxisSize: MainAxisSize.min,
                      children: <Widget>[
                        const Text(
                          'Speaking Tone',
                          style: TextStyle(fontWeight: FontWeight.w700, fontSize: 14),
                        ),
                const SizedBox(height: 6),
                SegmentedButton<SpeechTone>(
                  key: const Key('tone_segmented_control'),
                  segments: SpeechTone.values
                      .map((t) => ButtonSegment<SpeechTone>(value: t, label: Text(t.label)))
                      .toList(growable: false),
                  selected: <SpeechTone>{current.tone},
                  onSelectionChanged: (sel) {
                    if (sel.isNotEmpty) {
                      widget.settingsStore.update(current.copyWith(tone: sel.first));
                      setState(() {});
                    }
                  },
                ),
                const SizedBox(height: 6),
                Text(
                  current.tone.description,
                  style: TextStyle(fontSize: 12, color: scheme.onSurface.withValues(alpha: 0.72)),
                ),
                const SizedBox(height: 16),
                const Text(
                  'Domain Glossary Mode',
                  style: TextStyle(fontWeight: FontWeight.w700, fontSize: 14),
                ),
                const SizedBox(height: 6),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: SpeechDomain.values.map((domain) {
                    final selected = current.domain == domain;
                    return ChoiceChip(
                      key: Key('domain_chip_${domain.apiValue}'),
                      label: Text(domain.label),
                      selected: selected,
                      onSelected: (_) {
                        widget.settingsStore.update(current.copyWith(domain: domain));
                        setState(() {});
                      },
                    );
                  }).toList(growable: false),
                ),
                const SizedBox(height: 6),
                Text(
                  current.domain.description,
                  style: TextStyle(fontSize: 12, color: scheme.onSurface.withValues(alpha: 0.72)),
                ),
                const SizedBox(height: 16),
                const Text(
                  'Voice Input Style & Theme',
                  style: TextStyle(fontWeight: FontWeight.w700, fontSize: 14),
                ),
                const SizedBox(height: 8),
                SegmentedButton<MicInputMode>(
                  key: const Key('mic_mode_segmented'),
                  segments: MicInputMode.values
                      .map((m) => ButtonSegment<MicInputMode>(value: m, label: Text(m.label)))
                      .toList(growable: false),
                  selected: <MicInputMode>{current.micInputMode},
                  onSelectionChanged: (sel) {
                    if (sel.isNotEmpty) {
                      widget.settingsStore.update(current.copyWith(micInputMode: sel.first));
                      setState(() {});
                    }
                  },
                ),
                const SizedBox(height: 10),
                SegmentedButton<ThemeMode>(
                  key: const Key('theme_mode_segmented'),
                  segments: const <ButtonSegment<ThemeMode>>[
                    ButtonSegment<ThemeMode>(value: ThemeMode.system, label: Text('System')),
                    ButtonSegment<ThemeMode>(value: ThemeMode.light, label: Text('Light')),
                    ButtonSegment<ThemeMode>(value: ThemeMode.dark, label: Text('Dark')),
                  ],
                  selected: <ThemeMode>{current.themeMode},
                  onSelectionChanged: (sel) {
                    if (sel.isNotEmpty) {
                      widget.settingsStore.update(current.copyWith(themeMode: sel.first));
                      setState(() {});
                    }
                  },
                ),
                const Divider(height: 26),
                Container(
                  padding: const EdgeInsets.all(12),
                  decoration: BoxDecoration(
                    color: scheme.surfaceContainer,
                    borderRadius: BorderRadius.circular(14),
                    border: Border.all(color: scheme.outline),
                  ),
                  child: Row(
                    children: <Widget>[
                      Icon(
                        current.hasConfiguredBackend
                            ? Icons.cloud_done_outlined
                            : Icons.auto_awesome_outlined,
                        size: 20,
                        color: current.hasConfiguredBackend ? scheme.tertiary : scheme.primary,
                      ),
                      const SizedBox(width: 10),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: <Widget>[
                            Text(
                              current.hasConfiguredBackend
                                  ? 'VaaniSetu Cloud L4 (Scale-to-Zero) · Active'
                                  : 'Instant Demo & Offline Mode Ready',
                              style: const TextStyle(fontSize: 13.5, fontWeight: FontWeight.w700),
                            ),
                            Text(
                              current.hasConfiguredBackend
                                  ? 'Auto-scales cleanly with zero setup needed.'
                                  : 'Tap any Quick Start sample or configure a GPU server below.',
                              style: TextStyle(
                                fontSize: 11.5,
                                color: scheme.onSurface.withValues(alpha: 0.72),
                              ),
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: 8),
                ExpansionTile(
                  key: const Key('advanced_server_tile'),
                  tilePadding: EdgeInsets.zero,
                  childrenPadding: const EdgeInsets.only(top: 8, bottom: 8),
                  title: const Text(
                    'Advanced · Custom Server',
                    style: TextStyle(fontWeight: FontWeight.w700, fontSize: 14),
                  ),
                  subtitle: Text(
                    current.hasConfiguredBackend
                        ? current.backendWsUrl
                        : 'Optional Modal, Cloud Run, or Cloudflare Tunnel URL',
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontSize: 12, color: scheme.onSurface.withValues(alpha: 0.7)),
                  ),
                  children: <Widget>[
                    TextField(
                      key: const Key('server_url_field'),
                      controller: _urlCtrl,
                      decoration: const InputDecoration(
                        labelText: 'Server WebSocket or HTTPS URL',
                        hintText: 'wss://your-app--vaanisetu-s2s.modal.run',
                        helperText: 'Leave empty for built-in default or append ?backend=...',
                        prefixIcon: Icon(Icons.cloud_outlined),
                      ),
                      keyboardType: TextInputType.url,
                    ),
                    const SizedBox(height: 10),
                    TextField(
                      key: const Key('server_api_key_field'),
                      controller: _apiKeyCtrl,
                      obscureText: true,
                      decoration: const InputDecoration(
                        labelText: 'Optional Access Key (if server requires S2S_API_KEY)',
                        prefixIcon: Icon(Icons.key_outlined),
                      ),
                    ),
                    const SizedBox(height: 10),
                    Wrap(
                      spacing: 10,
                      runSpacing: 8,
                      children: <Widget>[
                        FilledButton.icon(
                          key: const Key('save_server_button'),
                          onPressed: _saveServerFields,
                          icon: const Icon(Icons.check_rounded, size: 18),
                          label: const Text('Save Server'),
                        ),
                        OutlinedButton.icon(
                          key: const Key('test_connection_button'),
                          onPressed: _probing ? null : _testConnection,
                          icon: _probing
                              ? const SizedBox(
                                  width: 14,
                                  height: 14,
                                  child: CircularProgressIndicator(strokeWidth: 2),
                                )
                              : const Icon(Icons.network_check_rounded, size: 18),
                          label: Text(_probing ? 'Testing...' : 'Test Connection'),
                        ),
                        TextButton.icon(
                          key: const Key('reset_server_button'),
                          onPressed: () async {
                            _urlCtrl.text = kDefaultBackendWsUrl;
                            _apiKeyCtrl.clear();
                            setState(() => _probeResult = null);
                            await widget.settingsStore.resetBackendToDefault();
                            if (!context.mounted) return;
                            ScaffoldMessenger.of(context)
                              ..hideCurrentSnackBar()
                              ..showSnackBar(
                                const SnackBar(content: Text('Reset to built-in Demo Mode.')),
                              );
                          },
                          icon: const Icon(Icons.restart_alt_rounded, size: 17),
                          label: const Text('Reset to Demo'),
                        ),
                      ],
                    ),
                    if (_probeResult != null) ...<Widget>[
                      const SizedBox(height: 10),
                      Container(
                        padding: const EdgeInsets.all(10),
                        decoration: BoxDecoration(
                          color: _probeResult!.reachable
                              ? scheme.tertiary.withValues(alpha: 0.12)
                              : scheme.error.withValues(alpha: 0.12),
                          borderRadius: BorderRadius.circular(12),
                          border: Border.all(
                            color: _probeResult!.reachable ? scheme.tertiary : scheme.error,
                          ),
                        ),
                        child: Text(
                          _probeResult!.reachable
                              ? 'Connected (${_probeResult!.brand ?? kAppBrandName}) · ${_probeResult!.rttMs ?? 0} ms response'
                              : 'Unreachable: ${_probeResult!.error ?? "Check server URL"}',
                          style: const TextStyle(fontSize: 12.5, fontWeight: FontWeight.w600),
                        ),
                      ),
                    ],
                  ],
                ),
                const SizedBox(height: 6),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: <Widget>[
                    OutlinedButton.icon(
                      key: const Key('settings_android_apk_button'),
                      onPressed: () async {
                        final opened = await openExternalUrl(kAndroidApkReleaseUrl);
                        if (!opened) {
                          await Clipboard.setData(
                            const ClipboardData(text: kAndroidApkReleaseUrl),
                          );
                        }
                        if (!context.mounted) return;
                        ScaffoldMessenger.of(context)
                          ..hideCurrentSnackBar()
                          ..showSnackBar(
                            SnackBar(
                              content: Text(
                                opened
                                    ? 'Opening Android APK Releases ($kAndroidApkReleaseUrl)'
                                    : 'Copied Android APK URL: $kAndroidApkReleaseUrl',
                              ),
                            ),
                          );
                      },
                      icon: const Icon(Icons.android_rounded, size: 17),
                      label: const Text('Get Offline Android App (APK)'),
                    ),
                    if (kEnablePublicHfSandbox)
                      OutlinedButton.icon(
                        key: const Key('open_gpu_sandbox_button'),
                        onPressed: () async {
                          final opened = await openExternalUrl(kHfZeroGpuSpaceUrl);
                          if (!opened) {
                            await Clipboard.setData(
                              const ClipboardData(text: kHfZeroGpuSpaceUrl),
                            );
                          }
                          if (!context.mounted) return;
                          ScaffoldMessenger.of(context)
                            ..hideCurrentSnackBar()
                            ..showSnackBar(
                              SnackBar(
                                content: Text(
                                  opened
                                      ? 'Opening 24/7 GPU Sandbox ($kHfZeroGpuSpaceUrl)'
                                      : 'Copied 24/7 GPU Sandbox link: $kHfZeroGpuSpaceUrl',
                                ),
                              ),
                            );
                        },
                        icon: const Icon(Icons.open_in_new_rounded, size: 17),
                        label: const Text('Open 24/7 Free GPU Sandbox'),
                      ),
                  ],
                ),
                const Divider(height: 22),
                SwitchListTile.adaptive(
                  key: const Key('telemetry_hud_switch'),
                  contentPadding: EdgeInsets.zero,
                  value: current.showTelemetryHud,
                  title: const Text(
                    'Show Live Telemetry HUD',
                    style: TextStyle(fontSize: 13.5, fontWeight: FontWeight.w600),
                  ),
                  subtitle: const Text(
                    'Display live ASR / MT / TTS latency & zero-byte DPDP status during demos.',
                    style: TextStyle(fontSize: 12),
                  ),
                  onChanged: (val) {
                    widget.settingsStore.update(current.copyWith(showTelemetryHud: val));
                    setState(() {});
                  },
                ),
                SwitchListTile.adaptive(
                  contentPadding: EdgeInsets.zero,
                  value: current.telemetryOptIn,
                  title: const Text(
                    'Help improve translations (text feedback only)',
                    style: TextStyle(fontSize: 13.5, fontWeight: FontWeight.w600),
                  ),
                  subtitle: const Text(
                    'India DPDP Act compliant: audio is never stored. Sends only anonymous thumbs/text fixes when you tap Feedback.',
                    style: TextStyle(fontSize: 12),
                  ),
                  onChanged: (val) {
                    widget.settingsStore.update(current.copyWith(telemetryOptIn: val));
                    setState(() {});
                  },
                ),
                const SizedBox(height: 8),
                Wrap(
                  spacing: 10,
                  runSpacing: 6,
                  children: <Widget>[
                    TextButton.icon(
                      onPressed: () => showVaaniLegalDialog(context),
                      icon: const Icon(Icons.verified_user_outlined, size: 18),
                      label: const Text('View DPDP Privacy & Open-Source Credits'),
                    ),
                    if (kIsWeb && canPromptPwaInstall())
                      FilledButton.tonalIcon(
                        onPressed: () async {
                          await promptPwaInstall();
                        },
                        icon: const Icon(Icons.install_mobile_rounded, size: 18),
                        label: const Text('Install VaaniSetu App'),
                      ),
                  ],
                ),
              ],
            ),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
