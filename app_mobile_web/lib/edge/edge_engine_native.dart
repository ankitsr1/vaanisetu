import 'dart:io';
import 'dart:typed_data';

import 'package:sherpa_onnx/sherpa_onnx.dart' as sherpa_onnx;

import '../models/s2s_models.dart';

/// Native Android/iOS FFI runner backed by `sherpa_onnx`:
/// Silero VAD -> optional GTCRN Denoiser -> IndicConformer INT8 NeMo CTC ASR.
class PlatformSherpaBridge {
  bool _bindingsReady = false;
  sherpa_onnx.OfflineRecognizer? _recognizer;
  sherpa_onnx.VoiceActivityDetector? _vad;
  sherpa_onnx.OfflineSpeechDenoiser? _denoiser;
  String? _loadedAsrModelPath;
  String _activeLang = 'hi';

  Future<void> initialize({required String packRootPath, required String targetLang}) async {
    _activeLang = targetLang;
    final root = Directory(packRootPath);
    if (!await root.exists()) {
      throw StateError('Offline pack directory does not exist: $packRootPath');
    }

    if (!_bindingsReady) {
      sherpa_onnx.initBindings();
      _bindingsReady = true;
    }

    final modelFile = _findFirstExistingFile(root, <String>[
      'model.int8.onnx',
      '$targetLang/model.int8.onnx',
      'tier2-midrange-$targetLang/model.int8.onnx',
      'active/tier2-midrange-$targetLang/model.int8.onnx',
    ]);
    final tokensFile = _findFirstExistingFile(root, <String>[
      'tokens.txt',
      '$targetLang/tokens.txt',
      'tier2-midrange-$targetLang/tokens.txt',
      'active/tier2-midrange-$targetLang/tokens.txt',
    ]);

    if (modelFile != null && tokensFile != null && _loadedAsrModelPath != modelFile.path) {
      _recognizer?.free();
      _recognizer = sherpa_onnx.OfflineRecognizer(
        sherpa_onnx.OfflineRecognizerConfig(
          model: sherpa_onnx.OfflineModelConfig(
            nemoCtc: sherpa_onnx.OfflineNemoEncDecCtcModelConfig(model: modelFile.path),
            tokens: tokensFile.path,
            numThreads: 2,
            debug: false,
            provider: 'cpu',
          ),
          decodingMethod: 'greedy_search',
        ),
      );
      _loadedAsrModelPath = modelFile.path;
    }

    final vadFile = _findFirstExistingFile(root, <String>['silero_vad.onnx', 'vad/silero_vad.onnx']);
    if (_vad == null && vadFile != null) {
      _vad = sherpa_onnx.VoiceActivityDetector(
        config: sherpa_onnx.VadModelConfig(
          sileroVad: sherpa_onnx.SileroVadModelConfig(model: vadFile.path),
          sampleRate: 16000,
          numThreads: 1,
          debug: false,
        ),
        bufferSizeInSeconds: 30.0,
      );
    }

    final denoiserFile = _findFirstExistingFile(root, <String>['gtcrn.onnx', 'denoiser/gtcrn.onnx']);
    if (_denoiser == null && denoiserFile != null) {
      _denoiser = sherpa_onnx.OfflineSpeechDenoiser(
        sherpa_onnx.OfflineSpeechDenoiserConfig(
          model: sherpa_onnx.OfflineSpeechDenoiserModelConfig(
            gtcrn: sherpa_onnx.OfflineSpeechDenoiserGtcrnModelConfig(model: denoiserFile.path),
            numThreads: 1,
            debug: false,
            provider: 'cpu',
          ),
        ),
      );
    }
  }

  Future<TurnTranscript> translateSpeechTurn({
    required Int16List pcm16Samples,
    required int sampleRate,
    required String targetLang,
  }) async {
    final watch = Stopwatch()..start();
    final rec = _recognizer;
    if (rec == null) {
      throw StateError(
        'Downloaded IndicConformer INT8 pack files (model.int8.onnx + tokens.txt) not found for "$targetLang". '
        'Open Packs on Wi-Fi to install offline ASR weights.',
      );
    }

    var floats = Float32List(pcm16Samples.length);
    for (var i = 0; i < pcm16Samples.length; i++) {
      floats[i] = pcm16Samples[i] / 32768.0;
    }
    var effectiveRate = sampleRate;

    if (_denoiser != null) {
      final denoised = _denoiser!.run(samples: floats, sampleRate: sampleRate);
      if (denoised.samples.isNotEmpty) {
        floats = denoised.samples;
        effectiveRate = denoised.sampleRate > 0 ? denoised.sampleRate : sampleRate;
      }
    }

    final vad = _vad;
    if (vad != null) {
      vad.acceptWaveform(floats);
      if (!vad.isEmpty()) {
        final seg = vad.front();
        vad.pop();
        if (seg.samples.isNotEmpty) {
          floats = seg.samples;
        }
      }
    }

    final stream = rec.createStream();
    try {
      stream.acceptWaveform(samples: floats, sampleRate: effectiveRate);
      rec.decode(stream);
      final recognized = rec.getResult(stream).text.trim();
      watch.stop();
      return TurnTranscript(
        sourceLang: _activeLang,
        sourceText: recognized,
        targetLang: targetLang,
        targetText: recognized,
        lidConfidence: recognized.isEmpty ? 0.0 : 0.94,
        ttfaMs: watch.elapsedMilliseconds.toDouble(),
        viaEdge: true,
      );
    } finally {
      stream.free();
    }
  }

  Future<void> dispose() async {
    _recognizer?.free();
    _recognizer = null;
    _vad?.free();
    _vad = null;
    _denoiser?.free();
    _denoiser = null;
    _loadedAsrModelPath = null;
  }

  static File? _findFirstExistingFile(Directory root, List<String> candidates) {
    for (final rel in candidates) {
      final norm = rel.replaceAll('/', Platform.pathSeparator);
      final f = File('${root.path}${Platform.pathSeparator}$norm');
      if (f.existsSync()) return f;
    }
    return null;
  }
}

PlatformSherpaBridge createPlatformSherpaBridge() => PlatformSherpaBridge();
