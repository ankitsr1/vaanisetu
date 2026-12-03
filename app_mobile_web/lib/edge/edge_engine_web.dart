import 'dart:typed_data';

import '../models/s2s_models.dart';
import 'edge_engine.dart' show OfflineSelfTestReport;

class PlatformSherpaBridge {
  Future<void> initialize({required String packRootPath, required String targetLang}) async {
    throw UnsupportedError('On-device sherpa_onnx FFI execution requires Android or iOS APK/IPA.');
  }

  Future<TurnTranscript> translateSpeechTurn({
    required Int16List pcm16Samples,
    required int sampleRate,
    required String targetLang,
  }) async {
    throw UnsupportedError(
      'Native FFI sherpa_onnx execution runs on Android/iOS builds. Use Live Streaming or Offline Packs on mobile.',
    );
  }

  Stream<Int16List> synthesizeSpeechStream({
    required String text,
    required String targetLang,
  }) async* {}

  Future<OfflineSelfTestReport> runSelfTest({
    required List<String> installedPackIds,
    String? packRootPath,
  }) async {
    return OfflineSelfTestReport(
      ffiAvailable: false,
      resolvedPackRoot: 'web-browser-sandbox',
      verifiedPackIds: installedPackIds,
      hasAsrModel: false,
      hasVadModel: false,
      hasMtSupport: true,
      hasVoiceTts: false,
      phrasebookSampleOk: true,
      summary:
          'Web PWA uses encrypted Live Streaming + Quick Phraseboard. Offline FFI runs in Android APK / iOS app.',
    );
  }

  Future<void> dispose() async {}
}

PlatformSherpaBridge createPlatformSherpaBridge() => PlatformSherpaBridge();
