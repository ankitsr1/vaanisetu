/** Browser Web Audio Engine: 16 kHz PCM16 capture + AnalyserNode FFT + 24 kHz PCM16 playback. */

export function downsampleToPcm16(input: Float32Array, sourceRate: number, targetRate = 16000): Int16Array {
  if (sourceRate <= targetRate) {
    const out = new Int16Array(input.length);
    for (let i = 0; i < input.length; i++) {
      const clamped = Math.max(-1, Math.min(1, input[i]));
      out[i] = clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff;
    }
    return out;
  }
  const ratio = sourceRate / targetRate;
  const newLen = Math.max(1, Math.floor(input.length / ratio));
  const out = new Int16Array(newLen);
  for (let i = 0; i < newLen; i++) {
    const start = Math.floor(i * ratio);
    const end = Math.min(input.length, Math.floor((i + 1) * ratio));
    let sum = 0;
    let count = 0;
    for (let j = start; j < end; j++) {
      sum += input[j];
      count++;
    }
    const sample = count > 0 ? sum / count : 0;
    const clamped = Math.max(-1, Math.min(1, sample));
    out[i] = clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff;
  }
  return out;
}

export class WebAudioEngine {
  private ctx: AudioContext | null = null;
  private analyser: AnalyserNode | null = null;
  private micStream: MediaStream | null = null;
  private processor: ScriptProcessorNode | null = null;
  private nextPlayTime = 0;
  private activeSources: Set<AudioBufferSourceNode> = new Set();
  private fftBins = new Uint8Array(64);

  ensureContext(): AudioContext {
    if (!this.ctx) {
      const AudioCtor =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      this.ctx = new AudioCtor();
    }
    if (this.ctx.state === 'suspended') {
      void this.ctx.resume();
    }
    return this.ctx;
  }

  async startMicCapture(onPcm16Frame: (bytes: ArrayBuffer) => void): Promise<void> {
    const ctx = this.ensureContext();
    this.micStream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    const source = ctx.createMediaStreamSource(this.micStream);
    this.analyser = ctx.createAnalyser();
    this.analyser.fftSize = 128;
    this.fftBins = new Uint8Array(this.analyser.frequencyBinCount);
    this.processor = ctx.createScriptProcessor(4096, 1, 1);

    source.connect(this.analyser);
    this.analyser.connect(this.processor);
    this.processor.connect(ctx.destination);

    this.processor.onaudioprocess = (ev) => {
      const floatSamples = ev.inputBuffer.getChannelData(0);
      const pcm = downsampleToPcm16(floatSamples, ctx.sampleRate, 16000);
      onPcm16Frame(pcm.buffer as ArrayBuffer);
    };
  }

  stopMicCapture(): void {
    if (this.processor) {
      this.processor.disconnect();
      this.processor.onaudioprocess = null;
      this.processor = null;
    }
    if (this.analyser) {
      this.analyser.disconnect();
      this.analyser = null;
    }
    if (this.micStream) {
      this.micStream.getTracks().forEach((t) => t.stop());
      this.micStream = null;
    }
  }

  readNormalizedEnergy(): number {
    if (!this.analyser) return 0;
    this.analyser.getByteFrequencyData(this.fftBins);
    let total = 0;
    for (let i = 0; i < this.fftBins.length; i++) {
      total += this.fftBins[i];
    }
    return Math.min(1, (total / (Math.max(1, this.fftBins.length) * 255)) * 2.4);
  }

  enqueuePcm16Chunk(bytes: ArrayBuffer, sampleRate = 24000, onEnded?: () => void): void {
    const ctx = this.ensureContext();
    const int16 = new Int16Array(bytes);
    if (int16.length === 0) return;
    const buffer = ctx.createBuffer(1, int16.length, sampleRate);
    const channel = buffer.getChannelData(0);
    for (let i = 0; i < int16.length; i++) {
      channel[i] = int16[i] / 32768;
    }
    const src = ctx.createBufferSource();
    src.buffer = buffer;
    src.connect(ctx.destination);
    const startAt = Math.max(ctx.currentTime + 0.01, this.nextPlayTime);
    this.nextPlayTime = startAt + buffer.duration;
    this.activeSources.add(src);
    src.onended = () => {
      this.activeSources.delete(src);
      if (this.activeSources.size === 0) onEnded?.();
    };
    src.start(startAt);
  }

  stopPlayback(): void {
    this.activeSources.forEach((src) => {
      try {
        src.stop();
      } catch {
        // Ignore already stopped source
      }
    });
    this.activeSources.clear();
    if (this.ctx) {
      this.nextPlayTime = this.ctx.currentTime;
    }
  }

  playBase64Wav(b64: string, onEnded?: () => void): HTMLAudioElement {
    const audio = new Audio(`data:audio/wav;base64,${b64}`);
    audio.onended = () => onEnded?.();
    void Promise.resolve(audio.play()).catch(() => onEnded?.());
    return audio;
  }
}
