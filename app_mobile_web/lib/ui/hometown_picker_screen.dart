import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../audio/audio_pipeline.dart';
import '../audio/web_audio_bridge.dart';
import '../core/hometown_resolver.dart';
import '../models/s2s_models.dart';

enum _LangTierFilter {
  all('all'),
  production('production'),
  beta('beta');

  const _LangTierFilter(this.id);
  final String id;
}

class HometownPickerScreen extends StatefulWidget {
  const HometownPickerScreen({
    super.key,
    required this.resolver,
    this.initialSelection,
    required this.onTargetSelected,
    this.audioBridge,
  });

  final HometownResolver resolver;
  final HometownMatch? initialSelection;
  final ValueChanged<HometownMatch> onTargetSelected;
  final WebAudioBridge? audioBridge;

  @override
  State<HometownPickerScreen> createState() => _HometownPickerScreenState();
}

class _HometownPickerScreenState extends State<HometownPickerScreen> {
  static const List<String> _popularCities = <String>[
    'Kanpur',
    'Madurai',
    'Hyderabad',
    'Bengaluru',
    'Mumbai',
    'Kolkata',
    'Imphal',
    'Srinagar',
    'Guwahati',
  ];

  final TextEditingController _searchCtrl = TextEditingController();
  late List<HometownMatch> _matches;
  late HometownMatch _selected;
  String _query = '';
  _LangTierFilter _tierFilter = _LangTierFilter.all;

  @override
  void initState() {
    super.initState();
    _matches = widget.resolver.search('', limit: 15);
    _selected = widget.initialSelection ?? widget.resolver.resolve('ta');
  }

  @override
  void didUpdateWidget(covariant HometownPickerScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.initialSelection != null &&
        widget.initialSelection!.language.code != _selected.language.code) {
      _selected = widget.initialSelection!;
    }
  }

  late final WebAudioBridge _audioBridge = widget.audioBridge ?? createWebAudioBridge();
  late final ProgressiveAudioPlayer _welcomePlayer =
      ProgressiveAudioPlayer(bridge: _audioBridge);
  bool _welcomeGuideActive = false;

  @override
  void dispose() {
    _welcomePlayer.stopAndFlush();
    if (widget.audioBridge == null) {
      unawaited(_audioBridge.dispose());
    }
    _searchCtrl.dispose();
    super.dispose();
  }

  void _playWelcomeGuide() {
    _welcomePlayer.stopAndFlush();
    _welcomePlayer.unlock();
    final chime = buildWarmChimePcm16();
    _welcomePlayer.enqueuePcm16(chime, sampleRateHz: 24000);
    setState(() {
      _welcomeGuideActive = true;
    });
  }

  void _onQueryChanged(String value) {
    setState(() {
      _query = value.trim();
      _matches = widget.resolver.search(value, limit: 15);
    });
  }

  void _selectMatch(HometownMatch match) {
    setState(() => _selected = match);
    widget.onTargetSelected(match);
  }

  Widget _buildTierBadge(LanguageInfo lang, ColorScheme scheme) {
    final isProd = lang.isProduction;
    final badgeColor = isProd ? scheme.tertiary : scheme.secondary;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
      decoration: BoxDecoration(
        color: badgeColor.withValues(alpha: 0.12),
        borderRadius: BorderRadius.circular(20),
        border: Border.all(color: badgeColor.withValues(alpha: 0.55)),
      ),
      child: Text(
        isProd ? 'HD' : 'Beta',
        style: TextStyle(
          fontSize: 11,
          fontWeight: FontWeight.w700,
          color: badgeColor,
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final allLanguages = widget.resolver.listLanguages();
    final prodCount = allLanguages.where((l) => l.isProduction).length;
    final betaCount = allLanguages.length - prodCount;

    final filteredLanguages = switch (_tierFilter) {
      _LangTierFilter.all => allLanguages,
      _LangTierFilter.production =>
        allLanguages.where((l) => l.isProduction).toList(growable: false),
      _LangTierFilter.beta =>
        allLanguages.where((l) => !l.isProduction).toList(growable: false),
    };

    return Directionality(
      textDirection: _selected.language.textDirection,
      child: Scaffold(
        appBar: AppBar(
          title: const Text('Choose Output Language or Hometown'),
        ),
        body: SafeArea(
          child: Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 920),
              child: CustomScrollView(
                slivers: <Widget>[
                  SliverPadding(
                    padding: const EdgeInsets.fromLTRB(16, 16, 16, 8),
                    sliver: SliverToBoxAdapter(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: <Widget>[
                          Card(
                            child: Padding(
                              padding: const EdgeInsets.all(14),
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: <Widget>[
                                  Text(
                                    'Pick your hometown, PIN code, or desired output language — VaaniSetu auto-detects what the speaker says.',
                                    style: TextStyle(
                                      fontSize: 13.5,
                                      color: scheme.onSurface.withValues(alpha: 0.8),
                                    ),
                                  ),
                                  const SizedBox(height: 10),
                                  TextField(
                                    key: const Key('hometown_search_field'),
                                    controller: _searchCtrl,
                                    onChanged: _onQueryChanged,
                                    decoration: InputDecoration(
                                      hintText:
                                          'Search city, 6-digit PIN (625001), or language...',
                                      prefixIcon: const Icon(Icons.search),
                                      suffixIcon: _query.isNotEmpty
                                          ? IconButton(
                                              onPressed: () {
                                                _searchCtrl.clear();
                                                _onQueryChanged('');
                                              },
                                              icon: const Icon(Icons.clear),
                                            )
                                          : null,
                                    ),
                                  ),
                                  const SizedBox(height: 10),
                                  Container(
                                    padding: const EdgeInsets.symmetric(
                                        horizontal: 12, vertical: 8),
                                    decoration: BoxDecoration(
                                      color: scheme.primary.withValues(alpha: 0.08),
                                      borderRadius: BorderRadius.circular(12),
                                    ),
                                    child: Row(
                                      children: <Widget>[
                                        Icon(Icons.translate_rounded,
                                            size: 18, color: scheme.primary),
                                        const SizedBox(width: 8),
                                        Expanded(
                                          child: Text(
                                            'Current output: ${_selected.displayLabel}',
                                            style: const TextStyle(
                                              fontSize: 13,
                                              fontWeight: FontWeight.w600,
                                            ),
                                          ),
                                        ),
                                        _buildTierBadge(_selected.language, scheme),
                                      ],
                                    ),
                                  ),
                                ],
                              ),
                            ),
                          ),
                          const SizedBox(height: 12),
                          Text(
                            'Popular Cities',
                            style: TextStyle(
                              fontSize: 13,
                              fontWeight: FontWeight.w700,
                              color: scheme.onSurface.withValues(alpha: 0.78),
                            ),
                          ),
                          const SizedBox(height: 8),
                          Wrap(
                            key: const Key('popular_cities_wrap'),
                            spacing: 8,
                            runSpacing: 8,
                            children: _popularCities.map((city) {
                              final match = widget.resolver.resolve(city);
                              final isCurrent = _selected.hometown?.city == city;
                              return ActionChip(
                                key: Key('popular_city_$city'),
                                avatar: Icon(
                                  Icons.location_on_outlined,
                                  size: 16,
                                  color: isCurrent ? scheme.onSecondary : scheme.secondary,
                                ),
                                backgroundColor: isCurrent
                                    ? scheme.secondary.withValues(alpha: 0.16)
                                    : null,
                                label: Text('$city · ${match.language.nativeName}'),
                                onPressed: () => _selectMatch(match),
                              );
                            }).toList(growable: false),
                          ),
                          const SizedBox(height: 12),
                          Wrap(
                            spacing: 8,
                            runSpacing: 8,
                            crossAxisAlignment: WrapCrossAlignment.center,
                            children: <Widget>[
                              OutlinedButton.icon(
                                key: const Key('hometown_welcome_guide_btn'),
                                onPressed: _playWelcomeGuide,
                                icon: const Icon(Icons.volume_up_rounded, size: 18),
                                label: ConstrainedBox(
                                  constraints: const BoxConstraints(maxWidth: 225),
                                  child: Text(
                                    'Hear Welcome Guide (${_selected.language.nativeName})',
                                    maxLines: 2,
                                    softWrap: true,
                                    overflow: TextOverflow.ellipsis,
                                  ),
                                ),
                              ),
                            ],
                          ),
                          if (_welcomeGuideActive) ...<Widget>[
                            const SizedBox(height: 8),
                            Container(
                              key: const Key('hometown_welcome_banner'),
                              width: double.infinity,
                              padding: const EdgeInsets.symmetric(
                                horizontal: 12,
                                vertical: 9,
                              ),
                              decoration: BoxDecoration(
                                color: scheme.secondary.withValues(alpha: 0.10),
                                borderRadius: BorderRadius.circular(12),
                                border: Border.all(
                                  color: scheme.secondary.withValues(alpha: 0.35),
                                ),
                              ),
                              child: Text(
                                'Namaste! ${_selected.displayLabel} selected — '
                                '${_selected.language.nativeName} (${_selected.language.name}) '
                                'voice assistant is ready for speech & documents.',
                                style: const TextStyle(fontSize: 12.5, height: 1.35),
                              ),
                            ),
                          ],
                        ],
                      ),
                    ),
                  ),
                  if (_query.isNotEmpty)
                    SliverPadding(
                      padding: const EdgeInsets.fromLTRB(16, 6, 16, 12),
                      sliver: _matches.isEmpty
                          ? SliverToBoxAdapter(
                              child: Card(
                                child: Padding(
                                  padding: const EdgeInsets.all(16),
                                  child: Text(
                                    'No matching city or PIN found for "$_query". Try another Indian city, PIN prefix, or pick from all 23 languages below.',
                                    style: TextStyle(
                                        color: scheme.onSurface.withValues(alpha: 0.72)),
                                  ),
                                ),
                              ),
                            )
                          : SliverList(
                              delegate: SliverChildBuilderDelegate(
                                (context, index) {
                                  final m = _matches[index];
                                  return Card(
                                    margin: const EdgeInsets.only(bottom: 8),
                                    child: ListTile(
                                      leading: CircleAvatar(
                                        backgroundColor:
                                            scheme.secondary.withValues(alpha: 0.14),
                                        child: Text(
                                          m.language.code.toUpperCase(),
                                          style: TextStyle(
                                            fontSize: 11,
                                            fontWeight: FontWeight.w700,
                                            color: scheme.secondary,
                                          ),
                                        ),
                                      ),
                                      title: Text(
                                        m.displayLabel,
                                        style: const TextStyle(fontWeight: FontWeight.w600),
                                      ),
                                      subtitle: Text(
                                        '${m.language.script} script · Voice: ${m.language.femaleVoice}',
                                        style: const TextStyle(fontSize: 12),
                                      ),
                                      trailing: _buildTierBadge(m.language, scheme),
                                      onTap: () => _selectMatch(m),
                                    ),
                                  );
                                },
                                childCount: _matches.length,
                              ),
                            ),
                    ),
                  SliverPadding(
                    padding: const EdgeInsets.fromLTRB(16, 10, 16, 8),
                    sliver: SliverToBoxAdapter(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: <Widget>[
                          Text(
                            'Supported Languages (22 Scheduled + English)',
                            style: TextStyle(
                              fontSize: 13.5,
                              fontWeight: FontWeight.w700,
                              color: scheme.onSurface.withValues(alpha: 0.85),
                            ),
                          ),
                          const SizedBox(height: 8),
                          Wrap(
                            spacing: 8,
                            runSpacing: 8,
                            children: <Widget>[
                              FilterChip(
                                key: const Key('lang_tier_all'),
                                selected: _tierFilter == _LangTierFilter.all,
                                label: Text('All (${allLanguages.length})'),
                                onSelected: (_) =>
                                    setState(() => _tierFilter = _LangTierFilter.all),
                              ),
                              FilterChip(
                                key: const Key('lang_tier_prod'),
                                selected: _tierFilter == _LangTierFilter.production,
                                label: Text('HD Production ($prodCount)'),
                                onSelected: (_) =>
                                    setState(() => _tierFilter = _LangTierFilter.production),
                              ),
                              FilterChip(
                                key: const Key('lang_tier_beta'),
                                selected: _tierFilter == _LangTierFilter.beta,
                                label: Text('Beta ($betaCount)'),
                                onSelected: (_) =>
                                    setState(() => _tierFilter = _LangTierFilter.beta),
                              ),
                            ],
                          ),
                        ],
                      ),
                    ),
                  ),
                  SliverPadding(
                    padding: const EdgeInsets.fromLTRB(16, 4, 16, 24),
                    sliver: SliverGrid(
                      gridDelegate: const SliverGridDelegateWithMaxCrossAxisExtent(
                        maxCrossAxisExtent: 290,
                        mainAxisExtent: 92,
                        crossAxisSpacing: 10,
                        mainAxisSpacing: 10,
                      ),
                      delegate: SliverChildBuilderDelegate(
                        (context, index) {
                          final lang = filteredLanguages[index];
                          final active = _selected.language.code == lang.code;
                          return InkWell(
                            key: Key('lang_tile_${lang.code}'),
                            borderRadius: BorderRadius.circular(14),
                            onTap: () => _selectMatch(widget.resolver.resolve(lang.code)),
                            child: Container(
                              padding: const EdgeInsets.symmetric(
                                  horizontal: 12, vertical: 10),
                              decoration: BoxDecoration(
                                color: active
                                    ? scheme.primary.withValues(alpha: 0.1)
                                    : scheme.surfaceContainerLowest,
                                borderRadius: BorderRadius.circular(14),
                                border: Border.all(
                                  color: active ? scheme.primary : scheme.outline,
                                  width: active ? 1.8 : 1,
                                ),
                              ),
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                                children: <Widget>[
                                  Row(
                                    children: <Widget>[
                                      Expanded(
                                        child: Text(
                                          lang.nativeName,
                                          maxLines: 1,
                                          overflow: TextOverflow.ellipsis,
                                          style: const TextStyle(
                                            fontWeight: FontWeight.w700,
                                            fontSize: 15,
                                          ),
                                        ),
                                      ),
                                      _buildTierBadge(lang, scheme),
                                    ],
                                  ),
                                  Row(
                                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                                    children: <Widget>[
                                      Expanded(
                                        child: Text(
                                          '${lang.name} (${lang.code.toUpperCase()})',
                                          maxLines: 1,
                                          overflow: TextOverflow.ellipsis,
                                          style: TextStyle(
                                            fontSize: 12,
                                            color: scheme.onSurface.withValues(alpha: 0.7),
                                          ),
                                        ),
                                      ),
                                      if (lang.rtl)
                                        Text(
                                          'RTL',
                                          style: TextStyle(
                                            fontSize: 10,
                                            fontWeight: FontWeight.w700,
                                            color: scheme.secondary,
                                          ),
                                        ),
                                    ],
                                  ),
                                ],
                              ),
                            ),
                          );
                        },
                        childCount: filteredLanguages.length,
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
