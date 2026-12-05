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

  ensureContext(): AudioContext | null {
    if (!this.ctx && typeof window !== 'undefined') {
      const AudioCtor =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
      if (typeof AudioCtor === 'function') {
        try {
          this.ctx = new AudioCtor();
        } catch {
          return null;
        }
      }
    }
    if (this.ctx && this.ctx.state === 'suspended') {
      void Promise.resolve(this.ctx.resume()).catch(() => undefined);
    }
    return this.ctx;
  }

  async startMicCapture(onPcm16Frame: (bytes: ArrayBuffer) => void): Promise<void> {
    const ctx = this.ensureContext();
    if (!ctx) {
      throw new Error('WebAudio AudioContext is unavailable in this browser environment');
    }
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
    if (!ctx) {
      onEnded?.();
      return;
    }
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

  private activeAudios = new Set<HTMLAudioElement>();

  stopPlayback(): void {
    this.activeSources.forEach((src) => {
      try {
        src.stop();
      } catch {
        // Ignore already stopped source
      }
    });
    this.activeSources.clear();
    this.activeAudios.forEach((el) => {
      try {
        el.pause();
        el.currentTime = 0;
      } catch {
        // Ignore paused audio errors
      }
    });
    this.activeAudios.clear();
    if (this.ctx) {
      this.nextPlayTime = this.ctx.currentTime;
    }
  }

  /** Play a WAV ArrayBuffer cleanly via WebAudio PCM16 queue (gapless chunks) or HTMLAudio fallback. */
  async playWavBuffer(bytes: ArrayBuffer, onEnded?: () => void): Promise<void> {
    if (bytes.byteLength >= 44 && this.ensureContext()) {
      const view = new DataView(bytes);
      const isRiff = view.getUint32(0, false) === 0x52494646; // 'RIFF'
      const audioFmt = view.getUint16(20, true);
      const channels = view.getUint16(22, true);
      const sampleRate = view.getUint32(24, true) || 24000;
      const bitsPerSample = view.getUint16(34, true);
      if (isRiff && audioFmt === 1 && bitsPerSample === 16 && channels === 1) {
        let offset = 12;
        while (offset + 8 <= bytes.byteLength) {
          const chunkId = view.getUint32(offset, false);
          const chunkSize = view.getUint32(offset + 4, true);
          if (chunkId === 0x64617461) {
            const dataStart = offset + 8;
            const pcmSlice = bytes.slice(dataStart, Math.min(bytes.byteLength, dataStart + chunkSize));
            if (pcmSlice.byteLength > 0) {
              this.enqueuePcm16Chunk(pcmSlice, sampleRate, onEnded);
              return;
            }
          }
          offset += 8 + chunkSize + (chunkSize % 2);
        }
      }
    }
    if (typeof URL.createObjectURL !== 'function' || typeof Audio === 'undefined') {
      onEnded?.();
      return;
    }
    const url = URL.createObjectURL(new Blob([bytes], { type: 'audio/wav' }));
    const audio = new Audio(url);
    this.activeAudios.add(audio);
    audio.onended = () => {
      this.activeAudios.delete(audio);
      URL.revokeObjectURL(url);
      onEnded?.();
    };
    await Promise.resolve(audio.play()).catch(() => {
      this.activeAudios.delete(audio);
      URL.revokeObjectURL(url);
      onEnded?.();
    });
  }

  playBase64Wav(b64: string, onEnded?: () => void): HTMLAudioElement {
    const audio = new Audio(`data:audio/wav;base64,${b64}`);
    this.activeAudios.add(audio);
    audio.onended = () => {
      this.activeAudios.delete(audio);
      onEnded?.();
    };
    void Promise.resolve(audio.play()).catch(() => {
      this.activeAudios.delete(audio);
      onEnded?.();
    });
    return audio;
  }
}
