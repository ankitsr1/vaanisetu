import 'dart:async';
import 'dart:js_interop';
import 'dart:math' as math;
import 'dart:typed_data';

import 'package:web/web.dart' as web;

import 'web_audio_bridge.dart';

class _BrowserWebAudioBridge implements WebAudioBridge {
  web.AudioContext? _captureCtx;
  web.MediaStream? _micStream;
  web.MediaStreamAudioSourceNode? _sourceNode;
  web.ScriptProcessorNode? _processorNode;

  web.AudioContext? _playbackCtx;
  final List<web.AudioBufferSourceNode> _activeSources = <web.AudioBufferSourceNode>[];
  double _nextPlayTime = 0.0;
  bool _capturing = false;

  @override
  bool get isSupported => web.window.isSecureContext;

  @override
  bool get isCapturing => _capturing;

  @override
  void unlockPlayback() {
    try {
      final ctx = _playbackCtx ??= web.AudioContext();
      if (ctx.state == 'suspended') {
        unawaited(ctx.resume().toDart);
      }
    } catch (_) {
      // Safe fallback when AudioContext cannot open in non-gesture context
    }
  }

  @override
  Future<void> startCapture({
    required void Function(Uint8List pcm16kFrame) onPcm16kFrame,
    required void Function(double rms) onAmplitude,
    void Function(String errorMessage)? onError,
  }) async {
    if (_capturing) return;
    if (!web.window.isSecureContext) {
      onError?.call('Microphone capture requires HTTPS on web browsers.');
      return;
    }
    try {
      final constraints = web.MediaStreamConstraints(
        audio: true.toJS,
        video: false.toJS,
      );
      final stream = await web.window.navigator.mediaDevices.getUserMedia(constraints).toDart;
      final ctx = web.AudioContext();
      if (ctx.state == 'suspended') {
        await ctx.resume().toDart;
      }

      final source = ctx.createMediaStreamSource(stream);
      final processor = ctx.createScriptProcessor(2048, 1, 1);
      final inputSampleRate = ctx.sampleRate.toDouble();
      final pcmStaging = BytesBuilder(copy: false);

      processor.onaudioprocess = ((web.AudioProcessingEvent event) {
        if (!_capturing) return;
        final channelFloat32 = event.inputBuffer.getChannelData(0).toDart;
        final resampled = _downsampleLinearTo16kPcm16(channelFloat32, inputSampleRate);
        if (resampled.isEmpty) return;

        var sumSq = 0.0;
        for (var i = 0; i < resampled.length; i++) {
          final norm = resampled[i] / 32768.0;
          sumSq += norm * norm;
        }
        onAmplitude(math.sqrt(sumSq / resampled.length).clamp(0.0, 1.0));

        final rawBytes = Uint8List.view(resampled.buffer);
        pcmStaging.add(rawBytes);
        final buffered = pcmStaging.toBytes();
        const frameBytes = 1024; // 512 samples * 2 bytes (32 ms at 16 kHz)
        var offset = 0;
        while (offset + frameBytes <= buffered.length) {
          onPcm16kFrame(Uint8List.sublistView(buffered, offset, offset + frameBytes));
          offset += frameBytes;
        }
        pcmStaging.clear();
        if (offset < buffered.length) {
          pcmStaging.add(Uint8List.sublistView(buffered, offset));
        }
      }).toJS;

      source.connect(processor);
      processor.connect(ctx.destination);

      _micStream = stream;
      _captureCtx = ctx;
      _sourceNode = source;
      _processorNode = processor;
      _capturing = true;
    } catch (err) {
      await stopCapture();
      onError?.call(
        'Microphone permission denied or unavailable (${err.toString()}).',
      );
    }
  }

  Int16List _downsampleLinearTo16kPcm16(Float32List samples, double inputSampleRate) {
    if (samples.isEmpty) return Int16List(0);
    const targetRate = 16000.0;
    if ((inputSampleRate - targetRate).abs() < 1.0 || inputSampleRate < targetRate) {
      final out = Int16List(samples.length);
      for (var i = 0; i < samples.length; i++) {
        out[i] = (samples[i].clamp(-1.0, 1.0) * 32767.0).round();
      }
      return out;
    }
    final ratio = inputSampleRate / targetRate;
    final outCount = (samples.length / ratio).floor();
    final out = Int16List(outCount);
    final last = samples.length - 1;
    for (var i = 0; i < outCount; i++) {
      final pos = i * ratio;
      final idx0 = pos.floor().clamp(0, last);
      final idx1 = (idx0 + 1).clamp(0, last);
      final frac = pos - idx0;
      final interpolated = samples[idx0] * (1.0 - frac) + samples[idx1] * frac;
      out[i] = (interpolated.clamp(-1.0, 1.0) * 32767.0).round();
    }
    return out;
  }

  @override
  Future<void> stopCapture() async {
    _capturing = false;
    try {
      _processorNode?.disconnect();
    } catch (_) {}
    try {
      _sourceNode?.disconnect();
    } catch (_) {}
    try {
      final tracks = _micStream?.getTracks().toDart ?? const <web.MediaStreamTrack>[];
      for (final track in tracks) {
        track.stop();
      }
    } catch (_) {}
    try {
      await _captureCtx?.close().toDart;
    } catch (_) {}
    _processorNode = null;
    _sourceNode = null;
    _micStream = null;
    _captureCtx = null;
  }

  @override
  Future<void> playPcm16(Uint8List pcmBytes, {int sampleRateHz = 24000}) async {
    if (pcmBytes.lengthInBytes < 2) return;
    try {
      final ctx = _playbackCtx ??= web.AudioContext();
      if (ctx.state == 'suspended') {
        await ctx.resume().toDart;
      }
      final sampleCount = pcmBytes.lengthInBytes ~/ 2;
      final byteData = ByteData.sublistView(pcmBytes);
      final floatData = Float32List(sampleCount);
      for (var i = 0; i < sampleCount; i++) {
        floatData[i] = byteData.getInt16(i * 2, Endian.little) / 32768.0;
      }

      final audioBuffer = ctx.createBuffer(1, sampleCount, sampleRateHz);
      audioBuffer.copyToChannel(floatData.toJS, 0);

      final source = ctx.createBufferSource();
      source.buffer = audioBuffer;
      source.connect(ctx.destination);
      source.onended = ((web.Event _) {
        _activeSources.remove(source);
      }).toJS;

      final now = ctx.currentTime.toDouble();
      if (_nextPlayTime < now) {
        _nextPlayTime = now;
      }
      source.start(_nextPlayTime);
      _nextPlayTime += audioBuffer.duration.toDouble();
      _activeSources.add(source);
    } catch (_) {
      // Ignore browser autoplay/context closed edge errors cleanly
    }
  }

  @override
  void stopPlayback() {
    for (final src in List<web.AudioBufferSourceNode>.from(_activeSources)) {
      try {
        src.stop();
        src.disconnect();
      } catch (_) {}
    }
    _activeSources.clear();
    _nextPlayTime = 0.0;
  }

  @override
  Future<void> dispose() async {
    await stopCapture();
    stopPlayback();
    try {
      await _playbackCtx?.close().toDart;
    } catch (_) {}
    _playbackCtx = null;
  }
}

WebAudioBridge createPlatformWebAudioBridge() => _BrowserWebAudioBridge();
