import 'dart:typed_data';

import 'web_audio_bridge.dart';

class _NoopWebAudioBridge implements WebAudioBridge {
  @override
  bool get isSupported => false;

  @override
  bool get isCapturing => false;

  @override
  void unlockPlayback() {}

  @override
  Future<void> startCapture({
    required void Function(Uint8List pcm16kFrame) onPcm16kFrame,
    required void Function(double rms) onAmplitude,
    void Function(String errorMessage)? onError,
  }) async {}

  @override
  Future<void> stopCapture() async {}

  @override
  Future<void> playPcm16(Uint8List pcmBytes, {int sampleRateHz = 24000}) async {}

  @override
  void stopPlayback() {}

  @override
  Future<void> dispose() async {}
}

WebAudioBridge createPlatformWebAudioBridge() => _NoopWebAudioBridge();
