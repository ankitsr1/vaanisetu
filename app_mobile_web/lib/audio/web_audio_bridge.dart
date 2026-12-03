import 'dart:typed_data';

import 'web_audio_bridge_stub.dart' if (dart.library.js_interop) 'web_audio_bridge_web.dart'
    as impl;

/// Cross-platform bridge for live browser/device mic capture and progressive PCM16 audio playback.
abstract class WebAudioBridge {
  bool get isSupported;
  bool get isCapturing;

  /// Must be safe to call synchronously from a user tap gesture before awaiting asset/network IO.
  void unlockPlayback();

  Future<void> startCapture({
    required void Function(Uint8List pcm16kFrame) onPcm16kFrame,
    required void Function(double rms) onAmplitude,
    void Function(String errorMessage)? onError,
  });

  Future<void> stopCapture();

  Future<void> playPcm16(
    Uint8List pcmBytes, {
    int sampleRateHz = 24000,
  });

  void stopPlayback();

  Future<void> dispose();
}

WebAudioBridge createWebAudioBridge() => impl.createPlatformWebAudioBridge();
