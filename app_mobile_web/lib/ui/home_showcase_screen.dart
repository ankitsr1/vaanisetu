import 'dart:async';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../models/s2s_models.dart';
import '../storage/app_settings.dart';
import '../theme/app_theme.dart';
import 'widgets/acoustic_orb_3d.dart';
import 'widgets/vaanisetu_brand_logo.dart';

class _ProductCardSpec {
  const _ProductCardSpec({
    required this.title,
    required this.tag,
    required this.subtitle,
    required this.icon,
    required this.tabIndex,
  });

  final String title;
  final String tag;
  final String subtitle;
  final IconData icon;
  final int tabIndex;
}

const List<_ProductCardSpec> _kProductSuite = <_ProductCardSpec>[
  _ProductCardSpec(
    title: 'Real-Time Speech-to-Speech',
    tag: '22+ Indian Langs',
    subtitle: 'Vaani-VAD™ barge-in, 5 ASR modes, Vaani-Bridge™ MT & 24 kHz Vaani-Voice™ HD in RAM.',
    icon: Icons.mic_rounded,
    tabIndex: 1,
  ),
  _ProductCardSpec(
    title: 'Document AI Studio',
    tag: '5 Pillars + BBox',
    subtitle: 'Parse, Extract, Classify, Split & Batch-Translate PDFs/scans with DPDP masking.',
    icon: Icons.document_scanner_rounded,
    tabIndex: 2,
  ),
  _ProductCardSpec(
    title: 'Smart AI Frame™ (AR)',
    tag: '3 Pillars · 0 AGPL',
    subtitle: 'Q-Translate AI™ live speech, Q-Vision AI™ camera OCR & Q-AR Nexus™ wearable assistant.',
    icon: Icons.view_in_ar_rounded,
    tabIndex: 7,
  ),
  _ProductCardSpec(
    title: 'Voice Agent Studio',
    tag: 'Graph + TRAI DND',
    subtitle: 'Visual node-edge builder, Turnkey SIP/CSV campaigns & 1-click A/B Prompt Verify.',
    icon: Icons.support_agent_rounded,
    tabIndex: 4,
  ),
  _ProductCardSpec(
    title: 'Content & Dubbing Studio',
    tag: 'Dub · Clone · Voices',
    subtitle: 'Neural voices across 22 scripts, per-line dubbing editor & DPDP-consented cloning.',
    icon: Icons.graphic_eq_rounded,
    tabIndex: 5,
  ),
  _ProductCardSpec(
    title: 'Offline Edge Packs',
    tag: '₹0 Cloud COGS · 11-Tool MCP',
    subtitle: 'Run INT8 ONNX/CT2 offline in clinical zones & connect 11-tool vaanisetu-mcp agents.',
    icon: Icons.download_for_offline_rounded,
    tabIndex: 3,
  ),
];

class _QuickTaskSpec {
  const _QuickTaskSpec({
    required this.title,
    required this.subtitle,
    required this.icon,
    required this.tabIndex,
  });

  final String title;
  final String subtitle;
  final IconData icon;
  final int tabIndex;
}

const List<_QuickTaskSpec> _kQuickTasks = <_QuickTaskSpec>[
  _QuickTaskSpec(
    title: 'Translate Live Speech',
    subtitle: 'Auto-LID across 22 Indian langs + EN',
    icon: Icons.mic_rounded,
    tabIndex: 1,
  ),
  _QuickTaskSpec(
    title: 'Scan & Read a Document',
    subtitle: 'Camera / PDF OCR + 24 kHz audio',
    icon: Icons.document_scanner_rounded,
    tabIndex: 2,
  ),
  _QuickTaskSpec(
    title: 'Smart AI Frame™ (AR)',
    subtitle: 'Q-Translate · Q-Vision · Q-AR Nexus',
    icon: Icons.view_in_ar_rounded,
    tabIndex: 7,
  ),
  _QuickTaskSpec(
    title: 'Build a Voice Agent',
    subtitle: 'TRAI-safe calling & live test',
    icon: Icons.support_agent_rounded,
    tabIndex: 4,
  ),
];

class _IndustrySpec {
  const _IndustrySpec({
    required this.key,
    required this.label,
    required this.headline,
    required this.workflow,
    required this.metric,
    required this.targetTab,
  });

  final String key;
  final String label;
  final String headline;
  final String workflow;
  final String metric;
  final int targetTab;
}

const List<_IndustrySpec> _kIndustries = <_IndustrySpec>[
  _IndustrySpec(
    key: 'healthcare',
    label: 'Healthcare OPDs',
    headline: 'Multilingual OPD Triage & Prescription Voice Read-Aloud',
    workflow: 'Auto-detects patient dialect -> books OPD slot via Graph Tool -> masks Aadhaar/Phone -> reads Rx dosage aloud.',
    metric: '< 900 ms Turn · 100% DPDP Masked',
    targetTab: 4,
  ),
  _IndustrySpec(
    key: 'bfsi',
    label: 'BFSI & Collections',
    headline: 'TRAI-Guarded EMI Reminders & KYC Document Verification',
    workflow: 'Blocks NDNC numbers & enforces 09:00–21:00 IST windows; extracts PAN/Statement JSON with zero hallucinations.',
    metric: '0 Policy Violations · Audit CSV Ready',
    targetTab: 4,
  ),
  _IndustrySpec(
    key: 'logistics',
    label: 'Inter-State Logistics',
    headline: 'COD Confirmation, Driver Bilty OCR & Delivery POD Calls',
    workflow: 'Converts Hindi/Tamil driver voice notes in RAM & verifies AWB OTP over WebRTC / Exotel / Twilio.',
    metric: '85% Lower Cost vs SaaS Per-Min',
    targetTab: 1,
  ),
  _IndustrySpec(
    key: 'railways',
    label: 'Railways & Tourism',
    headline: 'Pan-India Station Kiosk Translation Across 22 Scripts',
    workflow: 'Resolves any pincode or district locally (Kanpur, Madurai, Guwahati) with Face-to-Face split display.',
    metric: '22 Scheduled Langs + English',
    targetTab: 0,
  ),
  _IndustrySpec(
    key: 'govt',
    label: 'State Govt & Civic',
    headline: 'Bhashini-Aligned Citizen Helplines & Gazette Digitization',
    workflow: 'Self-hosted GPU / offline edge deployment keeps sensitive citizen documents inside sovereign infrastructure.',
    metric: '0 B Audio Stored · Commercial Clean',
    targetTab: 2,
  ),
];

const Map<String, String> _kSdkSnippets = <String, String>{
  'Python':
      'import requests\nresp = requests.post(\n  "https://vaanisetu-api.hukum-ki-tikki.workers.dev/api/v1/studio/translate-text",\n  json={"text": "OPD slot confirmed", "src_lang": "en", "target_lang": "hi"}\n)\nprint(resp.json()["output_text"])',
  'JavaScript':
      'const ws = new WebSocket("wss://vaanisetu-api.hukum-ki-tikki.workers.dev/v1/s2s/stream?target_lang=ta&asr_mode=transcribe");\nws.onmessage = (e) => console.log(typeof e.data === "string" ? JSON.parse(e.data) : `PCM \${e.data.byteLength}B`);',
  'cURL':
      'curl -X POST https://vaanisetu-api.hukum-ki-tikki.workers.dev/api/v1/agents/auto-build \\\n  -H "Content-Type: application/json" \\\n  -d \'{"description":"Lucknow Hospital OPD desk","language":"hi"}\'',
  'MCP':
      'npx vaanisetu-mcp --list-tools\n# Exposes 11 tools: translate_audio, process_document, reconcile_roll_batch, list_agents, auto_build_agent...',
  'Flutter':
      'final agents = await PlatformStudioClient.listAgents(backendUrl);\nawait PlatformStudioClient.previewTtsAudio(backendUrl, text: "Vanakkam", targetLang: "ta");',
};

/// Flagship Editorial + Conversion Home Showcase (`Home` tab) powered 100% by Own Models.
class HomeShowcaseScreen extends StatefulWidget {
  const HomeShowcaseScreen({
    super.key,
    required this.targetMatch,
    required this.settingsStore,
    required this.onNavigateTab,
  });

  final HometownMatch targetMatch;
  final AppSettingsStore settingsStore;
  final void Function(int tabIndex) onNavigateTab;

  @override
  State<HomeShowcaseScreen> createState() => _HomeShowcaseScreenState();
}

class _HomeShowcaseScreenState extends State<HomeShowcaseScreen> {
  String _selectedIndustry = 'healthcare';
  String _selectedSdk = 'Python';
  double _monthlyMinutes = 25000;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final width = MediaQuery.sizeOf(context).width;
    final isCompact = width < 700;
    final settings = widget.settingsStore.value;
    final liteOrb = settings.visuals3dMode == Visuals3dMode.lite;

    final sarvamCost = (_monthlyMinutes * 3.50).round();
    final bolnaCost = (_monthlyMinutes * 4.67).round();
    final vaaniCloudCost = (_monthlyMinutes * 0.55).round();
    final savingsMonthly = bolnaCost - vaaniCloudCost;

    final activeIndustry = _kIndustries.firstWhere(
      (i) => i.key == _selectedIndustry,
      orElse: () => _kIndustries.first,
    );

    return Scaffold(
      appBar: AppBar(
        automaticallyImplyLeading: false,
        titleSpacing: isCompact ? 12 : 20,
        title: Row(
          children: <Widget>[
            Container(
              padding: const EdgeInsets.all(4),
              decoration: BoxDecoration(
                color: const Color(0xFFFDF8F2),
                borderRadius: BorderRadius.circular(10),
                border: Border.all(color: Colors.white54),
              ),
              child: const VaaniSetuBrandLogo.mark(
                size: 28,
                onDarkSurface: false,
                borderRadius: 6,
              ),
            ),
            const SizedBox(width: 10),
            Flexible(
              child: Text(
                isCompact ? 'VaaniSetu (वाणीसेतु)' : 'VaaniSetu (वाणीसेतु) · Sovereign AI Platform',
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700, color: Colors.white),
              ),
            ),
          ],
        ),
        actions: <Widget>[
          Padding(
            padding: const EdgeInsets.only(right: 12),
            child: FilledButton.icon(
              key: const Key('home_nav_speak_cta'),
              style: FilledButton.styleFrom(
                backgroundColor: scheme.secondary,
                foregroundColor: Colors.white,
                visualDensity: VisualDensity.compact,
              ),
              onPressed: () => widget.onNavigateTab(1),
              icon: const Icon(Icons.mic_rounded, size: 17),
              label: Text(isCompact ? 'Talk Live' : 'Talk to VaaniSetu'),
            ),
          ),
        ],
      ),
      body: SingleChildScrollView(
        padding: EdgeInsets.symmetric(horizontal: isCompact ? 14 : 24, vertical: 20),
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 1200),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                // 1. Sovereign Hero Stage + Centered Self-Hosted 3D WebGL Orb
                Container(
                  padding: EdgeInsets.all(isCompact ? 20 : 32),
                  decoration: BoxDecoration(
                    borderRadius: BorderRadius.circular(24),
                    border: Border.all(color: scheme.outline),
                    gradient: LinearGradient(
                      begin: Alignment.topLeft,
                      end: Alignment.bottomRight,
                      colors: isDark
                          ? <Color>[
                              const Color(0xFF172244),
                              const Color(0xFF0E162E),
                              const Color(0xFF1B1528),
                            ]
                          : <Color>[
                              const Color(0xFFFFF7F0),
                              const Color(0xFFFFFFFF),
                              const Color(0xFFF1F5FF),
                            ],
                    ),
                  ),
                  child: isCompact
                      ? Column(
                          crossAxisAlignment: CrossAxisAlignment.center,
                          children: <Widget>[
                            _buildHeroOrbCard(context, liteOrb),
                            const SizedBox(height: 20),
                            _buildHeroCopy(context, centered: true),
                          ],
                        )
                      : Row(
                          children: <Widget>[
                            Expanded(
                              flex: 6,
                              child: _buildHeroCopy(context, centered: false),
                            ),
                            const SizedBox(width: 28),
                            Expanded(
                              flex: 4,
                              child: _buildHeroOrbCard(context, liteOrb),
                            ),
                          ],
                        ),
                ),

                const SizedBox(height: 18),
                // Enterprise Trust Strip
                const Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  alignment: WrapAlignment.center,
                  children: <Widget>[
                    _TrustPill(icon: Icons.verified_user_rounded, text: '100% Own Models'),
                    _TrustPill(icon: Icons.memory_rounded, text: 'DPDP · 0 B Disk'),
                    _TrustPill(icon: Icons.translate_rounded, text: '22 Indian Langs + EN'),
                    _TrustPill(icon: Icons.gavel_rounded, text: 'MIT / Apache-2.0'),
                    _TrustPill(icon: Icons.phone_locked_rounded, text: 'TRAI DND Guard'),
                  ],
                ),

                const SizedBox(height: 24),
                Text(
                  'What Would You Like To Do?',
                  style: VaaniTypography.displayStyle(
                    fontSize: isCompact ? 24 : 28,
                    color: scheme.onSurface,
                  ),
                ),
                const SizedBox(height: 10),
                LayoutBuilder(
                  key: const Key('home_quick_launcher'),
                  builder: (context, constraints) {
                    final cols = constraints.maxWidth >= 900
                        ? 4
                        : (constraints.maxWidth >= 560 ? 2 : 1);
                    const spacing = 10.0;
                    final cardW = (constraints.maxWidth - (spacing * (cols - 1))) / cols;
                    return Wrap(
                      spacing: spacing,
                      runSpacing: spacing,
                      children: _kQuickTasks.map((task) {
                        return SizedBox(
                          width: cardW,
                          child: Card(
                            child: InkWell(
                              key: Key('home_quick_task_${task.tabIndex}'),
                              borderRadius: BorderRadius.circular(14),
                              onTap: () => widget.onNavigateTab(task.tabIndex),
                              child: Padding(
                                padding: const EdgeInsets.all(14),
                                child: Row(
                                  children: <Widget>[
                                    CircleAvatar(
                                      radius: 17,
                                      backgroundColor: scheme.secondary.withValues(alpha: 0.14),
                                      child: Icon(task.icon, size: 18, color: scheme.secondary),
                                    ),
                                    const SizedBox(width: 10),
                                    Expanded(
                                      child: Column(
                                        crossAxisAlignment: CrossAxisAlignment.start,
                                        children: <Widget>[
                                          Text(
                                            task.title,
                                            style: const TextStyle(
                                              fontSize: 13.5,
                                              fontWeight: FontWeight.w700,
                                            ),
                                          ),
                                          Text(
                                            task.subtitle,
                                            style: Theme.of(context).textTheme.bodySmall,
                                          ),
                                        ],
                                      ),
                                    ),
                                  ],
                                ),
                              ),
                            ),
                          ),
                        );
                      }).toList(growable: false),
                    );
                  },
                ),

                const SizedBox(height: 28),
                Text(
                  'Complete Sovereign AI Suite',
                  style: VaaniTypography.displayStyle(
                    fontSize: isCompact ? 28 : 34,
                    color: scheme.onSurface,
                  ),
                ),
                const SizedBox(height: 6),
                Text(
                  'Every module executes natively on VaaniSetu GPU or On-Device Edge packs.',
                  style: Theme.of(context).textTheme.bodyMedium,
                ),
                const SizedBox(height: 14),

                // 2. 6-Card Product Suite Bento Grid
                LayoutBuilder(
                  builder: (context, constraints) {
                    final cols = constraints.maxWidth >= 960
                        ? 3
                        : (constraints.maxWidth >= 600 ? 2 : 1);
                    const spacing = 14.0;
                    final cardW = (constraints.maxWidth - (spacing * (cols - 1))) / cols;
                    return Wrap(
                      spacing: spacing,
                      runSpacing: spacing,
                      children: _kProductSuite.map((spec) {
                        return SizedBox(
                          width: cardW,
                          child: Card(
                            child: InkWell(
                              key: Key('home_bento_${spec.tabIndex}_${spec.tag}'),
                              borderRadius: BorderRadius.circular(16),
                              onTap: () => widget.onNavigateTab(spec.tabIndex),
                              child: Padding(
                                padding: const EdgeInsets.all(18),
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: <Widget>[
                                    Row(
                                      children: <Widget>[
                                        CircleAvatar(
                                          radius: 18,
                                          backgroundColor: scheme.secondary.withValues(alpha: 0.14),
                                          child: Icon(spec.icon, size: 19, color: scheme.secondary),
                                        ),
                                        const SizedBox(width: 10),
                                        Expanded(
                                          child: Text(
                                            spec.tag,
                                            style: VaaniTypography.monoStyle(
                                              fontSize: 11,
                                              color: scheme.tertiary,
                                            ),
                                          ),
                                        ),
                                        Icon(Icons.arrow_forward_rounded,
                                            size: 16, color: scheme.onSurface.withValues(alpha: 0.55)),
                                      ],
                                    ),
                                    const SizedBox(height: 12),
                                    Text(
                                      spec.title,
                                      style: const TextStyle(fontSize: 15.5, fontWeight: FontWeight.w700),
                                    ),
                                    const SizedBox(height: 6),
                                    Text(spec.subtitle, style: Theme.of(context).textTheme.bodyMedium),
                                  ],
                                ),
                              ),
                            ),
                          ),
                        );
                      }).toList(),
                    );
                  },
                ),

                const SizedBox(height: 28),
                // 3. Industry Use-Cases & Interactive Volume Cost-Savings Calculator (2-Column Desktop Bento)
                LayoutBuilder(
                  builder: (context, constraints) {
                    final wide = constraints.maxWidth >= 860;
                    final useCaseCard = Card(
                      child: Padding(
                        padding: const EdgeInsets.all(20),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: <Widget>[
                            Text(
                              'Built for High-Trust Indian Industries',
                              style: VaaniTypography.displayStyle(fontSize: 26, color: scheme.onSurface),
                            ),
                            const SizedBox(height: 10),
                            Wrap(
                              spacing: 6,
                              runSpacing: 6,
                              children: _kIndustries.map((ind) {
                                final selected = ind.key == _selectedIndustry;
                                return ChoiceChip(
                                  key: Key('home_industry_${ind.key}'),
                                  label: Text(ind.label),
                                  selected: selected,
                                  onSelected: (_) => setState(() => _selectedIndustry = ind.key),
                                );
                              }).toList(),
                            ),
                            const SizedBox(height: 14),
                            Container(
                              padding: const EdgeInsets.all(14),
                              decoration: BoxDecoration(
                                color: scheme.surfaceContainerLow,
                                borderRadius: BorderRadius.circular(14),
                                border: Border.all(color: scheme.outline),
                              ),
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: <Widget>[
                                  Text(
                                    activeIndustry.headline,
                                    style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w700),
                                  ),
                                  const SizedBox(height: 6),
                                  Text(activeIndustry.workflow),
                                  const SizedBox(height: 10),
                                  Row(
                                    children: <Widget>[
                                      Expanded(
                                        child: Text(
                                          activeIndustry.metric,
                                          style: VaaniTypography.monoStyle(
                                            fontSize: 11.5,
                                            color: scheme.tertiary,
                                          ),
                                        ),
                                      ),
                                      FilledButton(
                                        onPressed: () => widget.onNavigateTab(activeIndustry.targetTab),
                                        child: const Text('Try Live Flow'),
                                      ),
                                    ],
                                  ),
                                ],
                              ),
                            ),
                          ],
                        ),
                      ),
                    );

                    final calcCard = Card(
                      child: Padding(
                        padding: const EdgeInsets.all(20),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: <Widget>[
                            Text(
                              'Interactive Monthly Savings Calculator',
                              style: VaaniTypography.displayStyle(fontSize: 26, color: scheme.onSurface),
                            ),
                            const SizedBox(height: 6),
                            Text(
                              'Monthly Voice / Document Volume: ${_monthlyMinutes.round()} mins',
                              style: VaaniTypography.monoStyle(fontSize: 13, color: scheme.primary),
                            ),
                            Slider(
                              key: const Key('home_savings_slider'),
                              value: _monthlyMinutes,
                              min: 1000,
                              max: 100000,
                              divisions: 99,
                              onChanged: (v) => setState(() => _monthlyMinutes = v),
                            ),
                            const SizedBox(height: 6),
                            const _CostRow(
                              label: 'VaaniSetu On-Device Edge (Offline)',
                              value: '₹0 / mo (₹0.00/min)',
                              highlight: true,
                            ),
                            _CostRow(
                              label: 'VaaniSetu Sovereign Cloud GPU',
                              value: '₹$vaaniCloudCost / mo (₹0.55/min)',
                              highlight: true,
                            ),
                            _CostRow(
                              label: 'Typical Sovereign API (₹3.50/min)',
                              value: '₹$sarvamCost / mo',
                              highlight: false,
                            ),
                            _CostRow(
                              label: 'Voice Agent SaaS Avg (₹4.67/min)',
                              value: '₹$bolnaCost / mo',
                              highlight: false,
                            ),
                            const Divider(height: 18),
                            Text(
                              'Estimated Net Savings: ₹$savingsMonthly / month',
                              key: const Key('home_savings_total'),
                              style: VaaniTypography.monoStyle(
                                fontSize: 14,
                                fontWeight: FontWeight.w700,
                                color: scheme.tertiary,
                              ),
                            ),
                          ],
                        ),
                      ),
                    );

                    if (wide) {
                      return Row(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: <Widget>[
                          Expanded(child: useCaseCard),
                          const SizedBox(width: 16),
                          Expanded(child: calcCard),
                        ],
                      );
                    }
                    return Column(
                      children: <Widget>[
                        useCaseCard,
                        const SizedBox(height: 14),
                        calcCard,
                      ],
                    );
                  },
                ),

                const SizedBox(height: 24),
                // 4. Developer Multi-SDK Bar
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(20),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        Row(
                          children: <Widget>[
                            Expanded(
                              child: Text(
                                'Built for Developers — Self-Hosted SDK & MCP',
                                style: VaaniTypography.displayStyle(
                                  fontSize: 25,
                                  color: scheme.onSurface,
                                ),
                              ),
                            ),
                            OutlinedButton.icon(
                              onPressed: () {
                                unawaited(
                                  Clipboard.setData(
                                    ClipboardData(text: _kSdkSnippets[_selectedSdk] ?? ''),
                                  ),
                                );
                                ScaffoldMessenger.of(context).showSnackBar(
                                  SnackBar(content: Text('Copied $_selectedSdk snippet')),
                                );
                              },
                              icon: const Icon(Icons.copy_rounded, size: 16),
                              label: const Text('Copy Code'),
                            ),
                          ],
                        ),
                        const SizedBox(height: 10),
                        Wrap(
                          spacing: 6,
                          runSpacing: 6,
                          children: _kSdkSnippets.keys.map((sdk) {
                            return ChoiceChip(
                              key: Key('home_sdk_$sdk'),
                              label: Text(sdk),
                              selected: sdk == _selectedSdk,
                              onSelected: (_) => setState(() => _selectedSdk = sdk),
                            );
                          }).toList(),
                        ),
                        const SizedBox(height: 12),
                        Container(
                          width: double.infinity,
                          padding: const EdgeInsets.all(14),
                          decoration: BoxDecoration(
                            color: isDark ? const Color(0xFF0A1020) : const Color(0xFF0F172A),
                            borderRadius: BorderRadius.circular(12),
                          ),
                          child: SelectableText(
                            _kSdkSnippets[_selectedSdk] ?? '',
                            style: VaaniTypography.monoStyle(
                              fontSize: 12.5,
                              fontWeight: FontWeight.w400,
                              color: const Color(0xFFE2E8F0),
                            ),
                          ),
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

  Widget _buildHeroCopy(BuildContext context, {required bool centered}) {
    final scheme = Theme.of(context).colorScheme;
    return Column(
      crossAxisAlignment: centered ? CrossAxisAlignment.center : CrossAxisAlignment.start,
      children: <Widget>[
        Chip(
          avatar: Icon(Icons.bolt_rounded, size: 16, color: scheme.secondary),
          label: const Text('v2.2.0 · 100% Own Models · DPDP Safe'),
        ),
        const SizedBox(height: 14),
        Text(
          'India’s Sovereign Voice & Document AI — Live Across 22 Languages.',
          textAlign: centered ? TextAlign.center : TextAlign.start,
          style: VaaniTypography.displayStyle(
            fontSize: centered ? 34 : 46,
            color: scheme.onSurface,
            height: 1.12,
          ),
        ),
        const SizedBox(height: 12),
        Text(
          'Real-time speech-to-speech, 5-pillar Document AI with interactive bounding boxes, TRAI-guarded Voice Agents, and Voice Cloning — running purely in RAM with 0 bytes persisted.',
          textAlign: centered ? TextAlign.center : TextAlign.start,
          style: Theme.of(context).textTheme.bodyLarge,
        ),
        const SizedBox(height: 18),
        Wrap(
          spacing: 10,
          runSpacing: 10,
          alignment: centered ? WrapAlignment.center : WrapAlignment.start,
          children: <Widget>[
            FilledButton.icon(
              key: const Key('home_hero_talk_btn'),
              style: FilledButton.styleFrom(
                backgroundColor: scheme.secondary,
                foregroundColor: Colors.white,
                padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 14),
              ),
              onPressed: () => widget.onNavigateTab(1),
              icon: const Icon(Icons.mic_rounded),
              label: const Text('Talk to VaaniSetu — Say Anything'),
            ),
            OutlinedButton.icon(
              key: const Key('home_hero_studio_btn'),
              style: OutlinedButton.styleFrom(
                padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 14),
              ),
              onPressed: () => widget.onNavigateTab(5),
              icon: const Icon(Icons.terminal_rounded),
              label: const Text('Open Developer Playground'),
            ),
          ],
        ),
      ],
    );
  }

  Widget _buildHeroOrbCard(BuildContext context, bool liteOrb) {
    final scheme = Theme.of(context).colorScheme;
    return Container(
      padding: const EdgeInsets.all(18),
      decoration: BoxDecoration(
        color: scheme.surfaceContainerLowest.withValues(alpha: 0.9),
        borderRadius: BorderRadius.circular(20),
        border: Border.all(color: scheme.outline),
      ),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          RepaintBoundary(
            child: AcousticOrb3D(
              key: const Key('home_hero_3d_orb'),
              orbState: 'idle',
              amplitude: 0.24,
              liteMode: liteOrb,
              size: 204,
            ),
          ),
          const SizedBox(height: 10),
          Text(
            'Hometown Active: ${widget.targetMatch.shortLocationLabel}',
            style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w700),
          ),
          const SizedBox(height: 4),
          Text(
            liteOrb ? 'Mode: Lite 2D Acoustic Ring' : 'Self-Hosted 3D WebGL · 22 Scripts',
            style: VaaniTypography.monoStyle(fontSize: 11, color: scheme.tertiary),
          ),
        ],
      ),
    );
  }
}

class _TrustPill extends StatelessWidget {
  const _TrustPill({required this.icon, required this.text});

  final IconData icon;
  final String text;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
      decoration: BoxDecoration(
        color: scheme.surfaceContainerLowest,
        borderRadius: BorderRadius.circular(24),
        border: Border.all(color: scheme.outline),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          Icon(icon, size: 15, color: scheme.tertiary),
          const SizedBox(width: 6),
          Flexible(
            child: Text(
              text,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w600),
            ),
          ),
        ],
      ),
    );
  }
}

class _CostRow extends StatelessWidget {
  const _CostRow({required this.label, required this.value, required this.highlight});

  final String label;
  final String value;
  final bool highlight;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 3),
      child: Row(
        children: <Widget>[
          Expanded(
            child: Text(
              label,
              style: TextStyle(
                fontSize: 12.5,
                fontWeight: highlight ? FontWeight.w700 : FontWeight.w400,
              ),
            ),
          ),
          Text(
            value,
            style: VaaniTypography.monoStyle(
              fontSize: 12.5,
              color: highlight ? scheme.tertiary : scheme.onSurface.withValues(alpha: 0.72),
            ),
          ),
        ],
      ),
    );
  }
}
