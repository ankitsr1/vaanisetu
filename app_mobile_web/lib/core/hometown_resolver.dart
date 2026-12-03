import 'dart:convert';
import 'dart:math' as math;

import '../models/s2s_models.dart';

class HometownResolver {
  HometownResolver._({
    required Map<String, LanguageInfo> languages,
    required Map<String, LanguageInfo> langLookup,
    required Map<String, String> pin2,
    required Map<String, String> pin3,
    required List<HometownEntry> hometowns,
  })  : _languages = languages,
        _langLookup = langLookup,
        _pin2 = pin2,
        _pin3 = pin3,
        _hometowns = hometowns;

  final Map<String, LanguageInfo> _languages;
  final Map<String, LanguageInfo> _langLookup;
  final Map<String, String> _pin2;
  final Map<String, String> _pin3;
  final List<HometownEntry> _hometowns;

  static final RegExp _pinRegex = RegExp(r'^\d{2,6}$');
  static final RegExp _multiSpace = RegExp(r'\s+');

  static String _norm(String value) => value.trim().toLowerCase().replaceAll(_multiSpace, ' ');

  factory HometownResolver.fromJsonString(String rawJson) {
    final decoded = jsonDecode(rawJson) as Map<String, dynamic>;
    final languages = <String, LanguageInfo>{};
    final langLookup = <String, LanguageInfo>{};

    for (final row in (decoded['languages'] as List<dynamic>)) {
      final info = LanguageInfo.fromJson(row as Map<String, dynamic>);
      languages[info.code.toLowerCase()] = info;
      for (final key in <String>[
        info.code,
        info.name,
        info.nativeName,
        info.indicVoicesConfig,
        info.floresCode,
      ]) {
        langLookup[_norm(key)] = info;
      }
    }
    if (languages.containsKey('en')) {
      langLookup['english'] = languages['en']!;
    }
    if (languages.containsKey('kok')) {
      langLookup['gom'] = languages['kok']!;
    }

    final pin2 = <String, String>{};
    for (final e in ((decoded['pin_prefixes'] as Map<String, dynamic>?) ?? const <String, dynamic>{})
        .entries) {
      pin2[e.key] = e.value.toString();
    }
    final pin3 = <String, String>{};
    for (final e
        in ((decoded['pin3_overrides'] as Map<String, dynamic>?) ?? const <String, dynamic>{})
            .entries) {
      pin3[e.key] = e.value.toString();
    }

    final hometowns = ((decoded['hometowns'] as List<dynamic>?) ?? const <dynamic>[])
        .map((item) => HometownEntry.fromJson(item as Map<String, dynamic>))
        .toList(growable: false);

    return HometownResolver._(
      languages: languages,
      langLookup: langLookup,
      pin2: pin2,
      pin3: pin3,
      hometowns: hometowns,
    );
  }

  List<LanguageInfo> listLanguages() => _languages.values.toList(growable: false);

  LanguageInfo getLanguage(String codeOrName) {
    final info = _langLookup[_norm(codeOrName)];
    if (info == null) {
      throw ArgumentError('Unsupported language: $codeOrName');
    }
    return info;
  }

  HometownMatch resolvePin(String pinQuery) {
    final digits = pinQuery.trim();
    if (!_pinRegex.hasMatch(digits)) {
      throw ArgumentError('Invalid Indian PIN query: $pinQuery');
    }

    String? langCode;
    String? prefixUsed;
    if (digits.length >= 3 && _pin3.containsKey(digits.substring(0, 3))) {
      prefixUsed = digits.substring(0, 3);
      langCode = _pin3[prefixUsed];
    } else if (_pin2.containsKey(digits.substring(0, 2))) {
      prefixUsed = digits.substring(0, 2);
      langCode = _pin2[prefixUsed];
    }

    if (langCode == null || !_languages.containsKey(langCode)) {
      throw ArgumentError('No region language mapped for PIN $pinQuery');
    }

    HometownEntry? matched;
    if (digits.length >= 3) {
      final p3 = digits.substring(0, 3);
      for (final h in _hometowns) {
        if (h.pinPrefixes.contains(p3) && h.lang == langCode) {
          matched = h;
          break;
        }
      }
    }
    if (matched == null && prefixUsed != null) {
      for (final h in _hometowns) {
        if (h.pinPrefixes.any((p) => p.startsWith(prefixUsed!))) {
          matched = h;
          break;
        }
      }
    }

    return HometownMatch(
      language: _languages[langCode]!,
      matchedBy: 'pin',
      score: 1.0,
      hometown: matched,
      pinPrefix: prefixUsed,
    );
  }

  List<HometownMatch> search(String query, {int limit = 10}) {
    final cleaned = _norm(query);
    if (cleaned.isEmpty) {
      return _hometowns
          .take(limit)
          .map(
            (h) => HometownMatch(
              language: _languages[h.lang]!,
              matchedBy: 'hometown',
              score: 1.0,
              hometown: h,
            ),
          )
          .toList(growable: false);
    }

    if (_pinRegex.hasMatch(cleaned)) {
      try {
        return <HometownMatch>[resolvePin(cleaned)];
      } catch (_) {
        return const <HometownMatch>[];
      }
    }

    final scored = <HometownMatch>[];
    for (final h in _hometowns) {
      final candidates = <String>[h.city, h.district, h.state, ...h.aliases];
      var best = 0.0;
      for (final cand in candidates) {
        final nc = _norm(cand);
        if (nc == cleaned) {
          best = 1.0;
          break;
        }
        if (nc.startsWith(cleaned)) {
          best = math.max(best, 0.94);
        } else if (nc.contains(cleaned)) {
          best = math.max(best, 0.88);
        } else {
          final ratio = _similarity(cleaned, nc);
          if (ratio >= 0.65) {
            best = math.max(best, ratio * 0.85);
          }
        }
      }
      if (best > 0) {
        scored.add(
          HometownMatch(
            language: _languages[h.lang]!,
            matchedBy: best >= 0.88 ? 'hometown' : 'fuzzy_hometown',
            score: best,
            hometown: h,
          ),
        );
      }
    }

    if (_langLookup.containsKey(cleaned)) {
      scored.add(
        HometownMatch(
          language: _langLookup[cleaned]!,
          matchedBy: 'language',
          score: 0.99,
        ),
      );
    }

    scored.sort((a, b) => b.score.compareTo(a.score));
    return scored.take(limit).toList(growable: false);
  }

  HometownMatch resolve(String query) {
    final matches = search(query, limit: 1);
    if (matches.isEmpty) {
      throw ArgumentError('Could not resolve Indian hometown, PIN, or language: $query');
    }
    return matches.first;
  }

  static double _similarity(String a, String b) {
    if (a == b) return 1.0;
    if (a.isEmpty || b.isEmpty) return 0.0;
    final rows = a.length + 1;
    final cols = b.length + 1;
    final dp = List<int>.generate(cols, (j) => j);
    for (var i = 1; i < rows; i++) {
      var prev = dp[0];
      dp[0] = i;
      for (var j = 1; j < cols; j++) {
        final temp = dp[j];
        final cost = a.codeUnitAt(i - 1) == b.codeUnitAt(j - 1) ? 0 : 1;
        dp[j] = math.min(math.min(dp[j] + 1, dp[j - 1] + 1), prev + cost);
        prev = temp;
      }
    }
    final dist = dp[b.length];
    return 1.0 - (dist / math.max(a.length, b.length));
  }
}
