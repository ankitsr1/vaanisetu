import 'dart:typed_data';

import 'package:material_ui/material_ui.dart';

const String kAppBrandName = 'VaaniSetu';
const String kAppTitleFull = 'VaaniSetu (वाणीसेतु · वाणीसेतुः)';
const String kAppTagline = 'Speak Any Indian Language. Hear Your Own.';
const String kCanonicalWebUrl = 'https://vaanisetu.pages.dev';
const String kAppCompanyName = 'Quantum Mind Network';
const String kCompanyWebsiteUrl = 'https://www.quantummindnetwork.com';
const String kArchitectName = 'Ankit Srivastava';
const String kArchitectEmail = 'ankit.srivastava@quantummindnetwork.com';
const String kCopyrightNotice =
    '© 2026 Quantum Mind Network. Architected & Authored by Ankit Srivastava.';
const String kHfEdgePacksManifestUrl = String.fromEnvironment(
  'VAANISETU_PACK_MANIFEST_URL',
  defaultValue:
      'https://huggingface.co/ankitsrhbtu/vaanisetu-edge-packs/resolve/main/phase3_pack_manifest.json',
);
const String kLegacyHfEdgePacksManifestUrl =
    'https://huggingface.co/ankitsrhbtu/bhashasetu-edge-packs/resolve/main/phase3_pack_manifest.json';
const String kHfZeroGpuSpaceUrl = String.fromEnvironment(
  'VAANISETU_SPACE_URL',
  defaultValue: 'https://huggingface.co/spaces/ankitsrhbtu/vaanisetu-live',
);
const bool kEnablePublicHfSandbox = bool.fromEnvironment(
  'VAANISETU_ENABLE_HF_SANDBOX',
  defaultValue: false,
);
const String kAndroidApkReleaseUrl =
    'https://github.com/ankitsr1/vaanisetu/releases/latest';

const String kBuiltInProductionBackendUrl = 'wss://vaanisetu-api.hukum-ki-tikki.workers.dev';
const String _kPrimaryBackendWsUrl = String.fromEnvironment(
  'VAANISETU_BACKEND_URL',
  defaultValue: '',
);
const String _kLegacyBackendWsUrl = String.fromEnvironment(
  'BHASHASETU_BACKEND_URL',
  defaultValue: '',
);
const String kDefaultBackendWsUrl = _kPrimaryBackendWsUrl != ''
    ? _kPrimaryBackendWsUrl
    : (_kLegacyBackendWsUrl != '' ? _kLegacyBackendWsUrl : kBuiltInProductionBackendUrl);

const List<String> kIndicFontFallbacks = <String>[
  'Plus Jakarta Sans',
  'Noto Sans',
  'Noto Sans Devanagari',
  'Noto Sans Tamil',
  'Noto Sans Telugu',
  'Noto Sans Bengali',
  'Noto Sans Gujarati',
  'Noto Sans Gurmukhi',
  'Noto Sans Kannada',
  'Noto Sans Malayalam',
  'Noto Sans Oriya',
  'Noto Sans Ol Chiki',
  'Noto Nastaliq Urdu',
  'sans-serif',
];

enum SpeechTone {
  natural('natural', 'Natural', 'Balanced everyday phrasing'),
  polite('polite', 'Polite', 'Respectful forms (आप / మీరు / நீங்க)'),
  casual('casual', 'Casual', 'Friendly everyday conversation');

  const SpeechTone(this.apiValue, this.label, this.description);
  final String apiValue;
  final String label;
  final String description;

  static SpeechTone fromApi(String? raw) {
    final norm = (raw ?? '').trim().toLowerCase();
    for (final value in SpeechTone.values) {
      if (value.apiValue == norm) return value;
    }
    return SpeechTone.natural;
  }
}

enum SpeechDomain {
  general('general', 'General', 'Everyday Pan-India conversation'),
  medical('medical', 'Medical OPD', 'OPD, ICU, BP, ECG, SpO2 & prescriptions'),
  travel('travel', 'Travel', 'Stations, PNR, gates, platforms & autos'),
  banking('banking', 'Banking/KYC', 'UPI, KYC, IFSC, Aadhaar, OTP & fees');

  const SpeechDomain(this.apiValue, this.label, this.description);
  final String apiValue;
  final String label;
  final String description;

  static SpeechDomain fromApi(String? raw) {
    final norm = (raw ?? '').trim().toLowerCase();
    for (final value in SpeechDomain.values) {
      if (value.apiValue == norm) return value;
    }
    return SpeechDomain.general;
  }
}

enum MicInputMode {
  tapToSpeak('tap', 'Tap to Speak'),
  holdToSpeak('hold', 'Hold to Speak');

  const MicInputMode(this.storageValue, this.label);
  final String storageValue;
  final String label;

  static MicInputMode fromStorage(String? raw) {
    final norm = (raw ?? '').trim().toLowerCase();
    for (final value in MicInputMode.values) {
      if (value.storageValue == norm) return value;
    }
    return MicInputMode.tapToSpeak;
  }
}

class LanguageInfo {
  const LanguageInfo({
    required this.code,
    required this.name,
    required this.nativeName,
    required this.indicVoicesConfig,
    required this.floresCode,
    required this.script,
    required this.rtl,
    required this.tier,
    required this.femaleVoice,
    required this.maleVoice,
  });

  final String code;
  final String name;
  final String nativeName;
  final String indicVoicesConfig;
  final String floresCode;
  final String script;
  final bool rtl;
  final String tier;
  final String femaleVoice;
  final String maleVoice;

  bool get isProduction => tier.toLowerCase() == 'production';
  TextDirection get textDirection => rtl ? TextDirection.rtl : TextDirection.ltr;

  factory LanguageInfo.fromJson(Map<String, dynamic> json) {
    final voices = (json['voices'] as Map<String, dynamic>?) ?? const <String, dynamic>{};
    return LanguageInfo(
      code: (json['code'] as String).trim(),
      name: (json['name'] as String).trim(),
      nativeName: (json['native_name'] as String).trim(),
      indicVoicesConfig: (json['indicvoices_config'] as String).trim(),
      floresCode: (json['flores_code'] as String).trim(),
      script: (json['script'] as String).trim(),
      rtl: json['rtl'] == true,
      tier: (json['tier'] as String? ?? 'preview').trim(),
      femaleVoice: (voices['female'] as String? ?? '').trim(),
      maleVoice: (voices['male'] as String? ?? '').trim(),
    );
  }
}

class HometownEntry {
  const HometownEntry({
    required this.city,
    required this.district,
    required this.state,
    required this.pinPrefixes,
    required this.lang,
    this.aliases = const <String>[],
  });

  final String city;
  final String district;
  final String state;
  final List<String> pinPrefixes;
  final String lang;
  final List<String> aliases;

  factory HometownEntry.fromJson(Map<String, dynamic> json) {
    return HometownEntry(
      city: (json['city'] as String).trim(),
      district: (json['district'] as String).trim(),
      state: (json['state'] as String).trim(),
      pinPrefixes: ((json['pin_prefixes'] as List<dynamic>?) ?? const <dynamic>[])
          .map((e) => e.toString())
          .toList(growable: false),
      lang: (json['lang'] as String).trim(),
      aliases: ((json['aliases'] as List<dynamic>?) ?? const <dynamic>[])
          .map((e) => e.toString())
          .toList(growable: false),
    );
  }
}

class HometownMatch {
  const HometownMatch({
    required this.language,
    required this.matchedBy,
    required this.score,
    this.hometown,
    this.pinPrefix,
  });

  final LanguageInfo language;
  final String matchedBy;
  final double score;
  final HometownEntry? hometown;
  final String? pinPrefix;

  String get displayLabel {
    if (hometown != null) {
      return '${hometown!.city}, ${hometown!.state} → ${language.nativeName} (${language.name})';
    }
    return '${language.nativeName} (${language.name})';
  }

  String get shortLocationLabel {
    if (hometown != null) {
      return '${hometown!.city} · ${language.nativeName}';
    }
    return '${language.nativeName} (${language.name})';
  }

  factory HometownMatch.fromJson(Map<String, dynamic> json) {
    final hometownJson = json['hometown'] as Map<String, dynamic>?;
    return HometownMatch(
      language: LanguageInfo.fromJson(json['language'] as Map<String, dynamic>),
      matchedBy: (json['matched_by'] as String? ?? 'hometown'),
      score: (json['score'] as num? ?? 1.0).toDouble(),
      hometown: hometownJson != null ? HometownEntry.fromJson(hometownJson) : null,
      pinPrefix: json['pin_prefix'] as String?,
    );
  }
}

class EdgePack {
  const EdgePack({
    required this.packId,
    required this.tier,
    required this.role,
    required this.languages,
    required this.minRamGb,
    required this.sizeBytes,
    required this.sha256,
    required this.license,
    required this.attribution,
    required this.downloadUrl,
  });

  final String packId;
  final String tier;
  final String role;
  final List<String> languages;
  final double minRamGb;
  final int sizeBytes;
  final String sha256;
  final String license;
  final String attribution;
  final String downloadUrl;

  double get sizeMb => sizeBytes / (1024 * 1024);

  String get formattedSize {
    final mb = sizeMb;
    if (mb >= 1024) {
      return '${(mb / 1024).toStringAsFixed(2)} GB';
    }
    return '${mb.toStringAsFixed(0)} MB';
  }

  String get friendlyName {
    switch (packId) {
      case 'mt-ct2-indic-indic-320m-int8':
        return 'Direct 22x22 Indian Translation';
      case 'mt-ct2-en-indic-200m-int8':
        return 'English to 22 Languages Translation';
      case 'mt-ct2-indic-en-200m-int8':
        return '22 Languages to English Translation';
      case 'tier1-flagship-all22':
        return 'Flagship Offline Speech Suite (All 22 Languages)';
      case 'tts-indic-speak-q5km-vocos-int8':
        return 'Expressive Natural Voices (All 22 Languages)';
      case 'tts-mithi-v1-flash-11langs':
        return 'Fast Offline Voices (Charvi & Satvik · 11 Languages)';
      default:
        if (packId.startsWith('tier2-midrange-')) {
          final code = packId.replaceFirst('tier2-midrange-', '').toUpperCase();
          return 'Offline Speech Recognition · $code';
        }
        return packId;
    }
  }

  factory EdgePack.fromJson(Map<String, dynamic> json) {
    return EdgePack(
      packId: json['pack_id'] as String,
      tier: json['tier'] as String,
      role: json['role'] as String,
      languages: ((json['languages'] as List<dynamic>?) ?? const <dynamic>[])
          .map((e) => e.toString())
          .toList(growable: false),
      minRamGb: (json['min_ram_gb'] as num).toDouble(),
      sizeBytes: (json['size_bytes'] as num).toInt(),
      sha256: json['sha256'] as String,
      license: json['license'] as String,
      attribution: json['attribution'] as String,
      downloadUrl: json['download_url'] as String,
    );
  }
}

class TurnTranscript {
  const TurnTranscript({
    required this.sourceLang,
    required this.sourceText,
    required this.targetLang,
    required this.targetText,
    required this.lidConfidence,
    this.ttfaMs,
    this.viaEdge = false,
    this.turnId,
    this.feedbackVote,
    this.isDemo = false,
    this.audioPcm24k,
    this.audioSampleRateHz = 24000,
    this.toneLabel,
  });

  final String sourceLang;
  final String sourceText;
  final String targetLang;
  final String targetText;
  final double lidConfidence;
  final double? ttfaMs;
  final bool viaEdge;
  final String? turnId;
  final String? feedbackVote;
  final bool isDemo;
  final Uint8List? audioPcm24k;
  final int audioSampleRateHz;
  final String? toneLabel;

  TurnTranscript copyWith({
    String? feedbackVote,
    Uint8List? audioPcm24k,
    int? audioSampleRateHz,
  }) {
    return TurnTranscript(
      sourceLang: sourceLang,
      sourceText: sourceText,
      targetLang: targetLang,
      targetText: targetText,
      lidConfidence: lidConfidence,
      ttfaMs: ttfaMs,
      viaEdge: viaEdge,
      turnId: turnId,
      feedbackVote: feedbackVote ?? this.feedbackVote,
      isDemo: isDemo,
      audioPcm24k: audioPcm24k ?? this.audioPcm24k,
      audioSampleRateHz: audioSampleRateHz ?? this.audioSampleRateHz,
      toneLabel: toneLabel,
    );
  }
}

enum AsrOutputMode {
  transcribe('transcribe', 'Transcribe', 'Clean punctuated native script'),
  translate('translate', 'S2S Translate', 'Stream target language speech & text'),
  verbatim('verbatim', 'Verbatim', 'Raw unedited spoken transcript'),
  translit('translit', 'Translit', 'Latin/Romanized Indic script'),
  codemix('codemix', 'CodeMix', 'Hinglish / Tanglish technical terms');

  const AsrOutputMode(this.apiValue, this.label, this.description);
  final String apiValue;
  final String label;
  final String description;

  static AsrOutputMode fromApi(String? raw) {
    final cleaned = (raw ?? '').trim().toLowerCase();
    for (final m in AsrOutputMode.values) {
      if (m.apiValue == cleaned) return m;
    }
    return AsrOutputMode.transcribe;
  }
}

enum Visuals3dMode {
  on('on', '3D Orb'),
  lite('lite', 'Lite 2D');

  const Visuals3dMode(this.apiValue, this.label);
  final String apiValue;
  final String label;

  static Visuals3dMode fromApi(String? raw) {
    return (raw ?? '').trim().toLowerCase() == 'lite'
        ? Visuals3dMode.lite
        : Visuals3dMode.on;
  }
}
