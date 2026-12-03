import 'dart:typed_data';

import '../models/s2s_models.dart';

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

  Future<void> dispose() async {}
}

PlatformSherpaBridge createPlatformSherpaBridge() => PlatformSherpaBridge();
