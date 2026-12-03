import 'dart:async';
import 'dart:math' as math;
import 'dart:typed_data';

import 'web_audio_bridge.dart';

/// Hardware-backed audio capture configuration matching backend WebSocket expectations.
class AudioCaptureConfig {
  const AudioCaptureConfig({
    this.sampleRateHz = 16000,
    this.frameSamples = 512, // 32 ms per chunk at 16 kHz
    this.echoCancellation = true,
    this.noiseSuppression = true,
    this.autoGainControl = true,
  });

  final int sampleRateHz;
  final int frameSamples;
  final bool echoCancellation;
  final bool noiseSuppression;
  final bool autoGainControl;

  /// Platform-specific audio mode hints for Web / Android VOICE_COMMUNICATION / iOS voiceChat.
  Map<String, dynamic> toPlatformHints() => <String, dynamic>{
        'sampleRate': sampleRateHz,
        'channelCount': 1,
        'echoCancellation': echoCancellation,
        'noiseSuppression': noiseSuppression,
        'autoGainControl': autoGainControl,
        'androidAudioSource': 'VOICE_COMMUNICATION',
        'iosAudioSessionMode': 'voiceChat',
      };
}

class DecodedWavPcm16 {
  const DecodedWavPcm16({
    required this.pcm16Bytes,
    required this.sampleRateHz,
  });

  final Uint8List pcm16Bytes;
  final int sampleRateHz;
}

/// Decodes a standard mono PCM16 RIFF/WAVE payload dynamically by scanning fmt & data chunks.
DecodedWavPcm16 decodeWavPcm16(Uint8List wavBytes) {
  if (wavBytes.lengthInBytes < 44) {
    throw ArgumentError('WAV payload too short (${wavBytes.lengthInBytes} bytes)');
  }
  final bd = ByteData.sublistView(wavBytes);
  final riff = String.fromCharCodes(wavBytes.sublist(0, 4));
  final wave = String.fromCharCodes(wavBytes.sublist(8, 12));
  if (riff != 'RIFF' || wave != 'WAVE') {
    throw ArgumentError('Invalid RIFF/WAVE header');
  }

  var sampleRateHz = 16000;
  var offset = 12;
  while (offset + 8 <= wavBytes.lengthInBytes) {
    final chunkId = String.fromCharCodes(wavBytes.sublist(offset, offset + 4));
    final chunkSize = bd.getUint32(offset + 4, Endian.little);
    final payloadStart = offset + 8;
    final payloadEnd = (payloadStart + chunkSize).clamp(payloadStart, wavBytes.lengthInBytes);

    if (chunkId == 'fmt ' && payloadEnd - payloadStart >= 16) {
      sampleRateHz = bd.getUint32(payloadStart + 4, Endian.little);
    } else if (chunkId == 'data') {
      return DecodedWavPcm16(
        pcm16Bytes: Uint8List.sublistView(wavBytes, payloadStart, payloadEnd),
        sampleRateHz: sampleRateHz,
      );
    }
    offset = payloadEnd + (chunkSize.isOdd ? 1 : 0);
  }
  throw ArgumentError('WAV data chunk not found');
}

/// Computes normalized PCM16 RMS level for ambient-noise warnings & waveform metering.
double computePcm16Rms(Uint8List pcm16Bytes) {
  if (pcm16Bytes.lengthInBytes < 2) {
    return 0.0;
  }
  final byteData = ByteData.sublistView(pcm16Bytes);
  final sampleCount = pcm16Bytes.lengthInBytes ~/ 2;
  var sumSquares = 0.0;
  for (var i = 0; i < sampleCount; i++) {
    final sample = byteData.getInt16(i * 2, Endian.little) / 32768.0;
    sumSquares += sample * sample;
  }
  return math.sqrt(sumSquares / sampleCount);
}

/// Synthesizes a brief gentle chime PCM16 buffer for fallback verification in tests/sandboxes.
Uint8List buildWarmChimePcm16({
  int sampleRateHz = 24000,
  int durationMs = 260,
}) {
  final sampleCount = (sampleRateHz * durationMs) ~/ 1000;
  final out = Int16List(sampleCount);
  for (var i = 0; i < sampleCount; i++) {
    final t = i / sampleRateHz;
    final envelope = math.sin(math.pi * (i / sampleCount)).clamp(0.0, 1.0);
    final tone = math.sin(2 * math.pi * 523.25 * t) * 0.45 +
        math.sin(2 * math.pi * 659.25 * t) * 0.35;
    out[i] = (tone * envelope * 9000.0).round();
  }
  return Uint8List.view(out.buffer);
}

/// Progressive mono PCM16 playback queue supporting immediate barge-in cancellation.
class ProgressiveAudioPlayer {
  ProgressiveAudioPlayer({
    this.outputSampleRateHz = 24000,
    this.bridge,
  });

  final int outputSampleRateHz;
  final WebAudioBridge? bridge;
  final List<Uint8List> _queuedChunks = <Uint8List>[];
  bool _isPlaying = false;
  int _bargeInCount = 0;

  bool get isPlaying => _isPlaying;
  int get queuedChunkCount => _queuedChunks.length;
  int get bargeInCount => _bargeInCount;

  void unlock() => bridge?.unlockPlayback();

  void enqueuePcm16(Uint8List chunkPcm16, {int? sampleRateHz}) {
    if (chunkPcm16.isEmpty) {
      return;
    }
    _queuedChunks.add(chunkPcm16);
    _isPlaying = true;
    final audioBridge = bridge;
    if (audioBridge != null) {
      unawaited(
        audioBridge.playPcm16(
          chunkPcm16,
          sampleRateHz: sampleRateHz ?? outputSampleRateHz,
        ),
      );
    }
  }

  void enqueueWav(Uint8List wavBytes) {
    final decoded = decodeWavPcm16(wavBytes);
    enqueuePcm16(decoded.pcm16Bytes, sampleRateHz: decoded.sampleRateHz);
  }

  void markPlaybackFinished() {
    if (_queuedChunks.isEmpty) {
      _isPlaying = false;
    }
  }

  /// Instantly stops TTS output & drops buffered chunks when the speaker interrupts.
  void stopAndFlush() {
    _queuedChunks.clear();
    _isPlaying = false;
    _bargeInCount += 1;
    bridge?.stopPlayback();
  }
}

/// Rolling ambient noise evaluator that flags sustained background noise > -24 dBFS.
class AmbientNoiseMonitor {
  AmbientNoiseMonitor({this.highNoiseThreshold = 0.065, this.sustainedFramesThreshold = 6});

  final double highNoiseThreshold;
  final int sustainedFramesThreshold;
  int _consecutiveHighFrames = 0;
  double _lastRms = 0.0;

  double get lastRms => _lastRms;

  bool pushFrame(Uint8List pcm16Frame, {required bool isUserSpeaking}) {
    _lastRms = computePcm16Rms(pcm16Frame);
    if (!isUserSpeaking && _lastRms >= highNoiseThreshold) {
      _consecutiveHighFrames += 1;
    } else {
      _consecutiveHighFrames = 0;
    }
    return _consecutiveHighFrames >= sustainedFramesThreshold;
  }
}
