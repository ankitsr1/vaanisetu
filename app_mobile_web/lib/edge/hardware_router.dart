// ignore_for_file: constant_identifier_names

const String kFlagshipPackId = 'tier1-flagship-all22';
const double kTier1MinTotalRamGb = 8.0;
const double kTier1MinFreeRamGb = 3.5;
const double kTier2MinTotalRamGb = 4.0;
const double kTier2MinFreeRamGb = 1.8;
const double kNetworkFailoverRttMs = 450.0;

const Set<String> kMidrangeLanguages = <String>{
  'hi',
  'en',
  'bn',
  'gu',
  'kn',
  'ml',
  'mr',
  'or',
  'pa',
  'ta',
  'te',
};

enum ExecutionTier {
  FLAGSHIP_EDGE,
  MIDRANGE_EDGE,
  CLOUD_STREAMING,
}

String midrangePackId(String langCode) => 'tier2-midrange-${langCode.trim().toLowerCase()}';

class DeviceTelemetry {
  const DeviceTelemetry({
    required this.totalRamGb,
    required this.freeRamGb,
    required this.freeStorageGb,
    this.cpuArch = 'arm64-v8a',
    this.hasWebGpu = false,
    this.networkRttMs = 80.0,
    this.isOffline = false,
    this.wsDisconnected = false,
    this.downloadedPacks = const <String>[],
    this.targetLang = 'hi',
    this.batteryPercent = 100.0,
    this.thermalThrottled = false,
    this.preferEdge = true,
    this.offlinePrivacyOnly = false,
  });

  final double totalRamGb;
  final double freeRamGb;
  final double freeStorageGb;
  final String cpuArch;
  final bool hasWebGpu;
  final double? networkRttMs;
  final bool isOffline;
  final bool wsDisconnected;
  final List<String> downloadedPacks;
  final String targetLang;
  final double batteryPercent;
  final bool thermalThrottled;
  final bool preferEdge;
  final bool offlinePrivacyOnly;

  factory DeviceTelemetry.fromJson(Map<String, dynamic> json) {
    return DeviceTelemetry(
      totalRamGb: (json['total_ram_gb'] as num).toDouble(),
      freeRamGb: (json['free_ram_gb'] as num).toDouble(),
      freeStorageGb: (json['free_storage_gb'] as num).toDouble(),
      cpuArch: (json['cpu_arch'] as String? ?? 'arm64-v8a'),
      hasWebGpu: json['has_webgpu'] == true,
      networkRttMs: (json['network_rtt_ms'] as num?)?.toDouble(),
      isOffline: json['is_offline'] == true,
      wsDisconnected: json['ws_disconnected'] == true,
      downloadedPacks: ((json['downloaded_packs'] as List<dynamic>?) ?? const <dynamic>[])
          .map((e) => e.toString())
          .toList(growable: false),
      targetLang: (json['target_lang'] as String? ?? 'hi'),
      batteryPercent: (json['battery_percent'] as num? ?? 100.0).toDouble(),
      thermalThrottled: json['thermal_throttled'] == true,
      preferEdge: json['prefer_edge'] != false,
      offlinePrivacyOnly: json['offline_privacy_only'] == true,
    );
  }
}

class RoutingDecision {
  const RoutingDecision({
    required this.tier,
    required this.reason,
    required this.asrBackend,
    required this.mtBackend,
    required this.ttsBackend,
    required this.vadBackend,
    this.failoverActive = false,
    this.edgeReady = false,
    this.recommendedPackIds = const <String>[],
  });

  final ExecutionTier tier;
  final String reason;
  final String asrBackend;
  final String mtBackend;
  final String ttsBackend;
  final String vadBackend;
  final bool failoverActive;
  final bool edgeReady;
  final List<String> recommendedPackIds;
}

class HardwareRouter {
  const HardwareRouter();

  bool _hasFlagshipPack(Set<String> packs) => packs.contains(kFlagshipPackId);

  bool _hasMidrangePack(Set<String> packs, String targetLang) {
    final lang = targetLang.trim().toLowerCase();
    if (!kMidrangeLanguages.contains(lang)) {
      return false;
    }
    return packs.contains(midrangePackId(lang)) || packs.contains('tier2-midrange-core');
  }

  List<String> _recommendPacks(DeviceTelemetry telemetry) {
    final lang = telemetry.targetLang.trim().toLowerCase();
    final recs = <String>[];
    if (telemetry.totalRamGb >= kTier1MinTotalRamGb && telemetry.freeStorageGb >= 4.0) {
      recs.add(kFlagshipPackId);
    }
    if (telemetry.totalRamGb >= kTier2MinTotalRamGb &&
        kMidrangeLanguages.contains(lang) &&
        telemetry.freeStorageGb >= 0.85) {
      recs.add(midrangePackId(lang));
    }
    return recs;
  }

  RoutingDecision _buildFlagshipDecision(String reason, {required bool failover}) {
    return RoutingDecision(
      tier: ExecutionTier.FLAGSHIP_EDGE,
      reason: reason,
      asrBackend: 'adidsh/indic-transcribe-core-int8-onnx',
      mtBackend: 'ct2-int8:ai4bharat/indictrans2-indic-indic-dist-320M+dist-200M',
      ttsBackend: 'adidsh/indic-speak-int8-onnx',
      vadBackend: 'snakers4/silero-vad-onnx',
      failoverActive: failover,
      edgeReady: true,
      recommendedPackIds: const <String>[kFlagshipPackId],
    );
  }

  RoutingDecision _buildMidrangeDecision(
    String lang,
    String reason, {
    required bool failover,
  }) {
    return RoutingDecision(
      tier: ExecutionTier.MIDRANGE_EDGE,
      reason: reason,
      asrBackend: 'NiranjanYadavIN/indicconformer-sherpa-onnx/$lang',
      mtBackend: 'ct2-int8:ai4bharat/indictrans2-indic-indic-dist-320M+dist-200M',
      ttsBackend: 'Oomni/mithi-v1-flash',
      vadBackend: 'snakers4/silero-vad-onnx',
      failoverActive: failover,
      edgeReady: true,
      recommendedPackIds: <String>[midrangePackId(lang)],
    );
  }

  RoutingDecision _buildCloudDecision(
    DeviceTelemetry telemetry,
    String reason, {
    bool failover = false,
  }) {
    return RoutingDecision(
      tier: ExecutionTier.CLOUD_STREAMING,
      reason: reason,
      asrBackend: 'cloud:bodhan-ai/indic-transcribe-core',
      mtBackend: 'cloud:ai4bharat/indictrans2-isolated-rpc',
      ttsBackend: 'cloud:bodhan-ai/indic-speak-stream',
      vadBackend: 'snakers4/silero-vad-onnx',
      failoverActive: failover,
      edgeReady: false,
      recommendedPackIds: _recommendPacks(telemetry),
    );
  }

  RoutingDecision selectTier(DeviceTelemetry telemetry) {
    final lang = telemetry.targetLang.trim().toLowerCase();
    final packs = telemetry.downloadedPacks.map((e) => e.trim()).where((e) => e.isNotEmpty).toSet();
    final hasT1 = _hasFlagshipPack(packs);
    final hasT2 = _hasMidrangePack(packs, lang);
    final highRtt = telemetry.networkRttMs != null && telemetry.networkRttMs! > kNetworkFailoverRttMs;
    final networkDegraded = telemetry.isOffline || telemetry.wsDisconnected || highRtt;
    final tier1MemOk = telemetry.totalRamGb >= kTier1MinTotalRamGb &&
        telemetry.freeRamGb >= kTier1MinFreeRamGb;
    final tier2MemOk = telemetry.totalRamGb >= kTier2MinTotalRamGb &&
        telemetry.freeRamGb >= kTier2MinFreeRamGb;
    final privacyLocked = telemetry.offlinePrivacyOnly;

    if (telemetry.thermalThrottled && !networkDegraded && !privacyLocked) {
      return _buildCloudDecision(
        telemetry,
        'Thermal throttling active; offloading inference to Cloud WS',
      );
    }
    if (telemetry.batteryPercent < 12.0 && !networkDegraded && !privacyLocked) {
      return _buildCloudDecision(
        telemetry,
        'Battery critically low (<12%); offloading inference to Cloud WS',
      );
    }
    if (telemetry.totalRamGb < kTier2MinTotalRamGb || telemetry.freeRamGb < kTier2MinFreeRamGb) {
      if (!networkDegraded && !privacyLocked) {
        return _buildCloudDecision(
          telemetry,
          'Insufficient RAM (${telemetry.freeRamGb.toStringAsFixed(1)}/${telemetry.totalRamGb.toStringAsFixed(1)} GB) for edge packs; using Cloud WS',
        );
      }
    }

    final allowEdge = networkDegraded || telemetry.preferEdge || privacyLocked;
    if (allowEdge && hasT1 && tier1MemOk) {
      final reason = privacyLocked
          ? 'Offline privacy mode locked to local Flagship Edge'
          : (networkDegraded
              ? 'Automatic failover to Flagship Edge due to degraded/offline network'
              : 'Flagship Edge pack ready with sufficient RAM (>= 8 GB total, >= 3.5 GB free)');
      return _buildFlagshipDecision(reason, failover: networkDegraded && !privacyLocked);
    }

    if (allowEdge && hasT2 && tier2MemOk && kMidrangeLanguages.contains(lang)) {
      final reason = privacyLocked
          ? "Offline privacy mode locked to local Mid-Range Edge for '$lang'"
          : (networkDegraded
              ? 'Automatic failover to Mid-Range Edge due to degraded/offline network'
              : "Mid-Range Edge pack ready for '$lang'");
      return _buildMidrangeDecision(lang, reason, failover: networkDegraded && !privacyLocked);
    }

    if (telemetry.isOffline || privacyLocked) {
      final prefix = privacyLocked ? 'Offline privacy mode blocks Cloud WS' : 'Device offline';
      return RoutingDecision(
        tier: ExecutionTier.CLOUD_STREAMING,
        reason:
            "$prefix and no compatible cached edge pack for '$lang' (free RAM ${telemetry.freeRamGb.toStringAsFixed(1)} GB)",
        asrBackend: 'unavailable_offline',
        mtBackend: 'unavailable_offline',
        ttsBackend: 'unavailable_offline',
        vadBackend: 'snakers4/silero-vad-onnx',
        failoverActive: false,
        edgeReady: false,
        recommendedPackIds: _recommendPacks(telemetry),
      );
    }

    if (!kMidrangeLanguages.contains(lang) && !tier1MemOk) {
      return _buildCloudDecision(
        telemetry,
        "Low-resource language '$lang' requires Flagship (>= 8 GB RAM) pack or Cloud WS",
      );
    }

    return _buildCloudDecision(
      telemetry,
      'No offline edge pack cached locally; routing via local Silero VAD -> Cloud WS',
    );
  }
}
