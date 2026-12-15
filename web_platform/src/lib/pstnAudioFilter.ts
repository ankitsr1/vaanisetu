/** Pure browser Web Audio 8 kHz PSTN bandpass chain & ITU-T Q.23 DTMF synthesizer. */

export const PSTN_HIGHPASS_HZ = 300;
export const PSTN_LOWPASS_HZ = 3400;
export const DEFAULT_DTMF_DURATION_MS = 140;

/** ITU-T Q.23 dual-tone multi-frequency pairs [lowHz, highHz]. */
export const DTMF_FREQUENCIES: Readonly<Record<string, readonly [number, number]>> = {
  '1': [697, 1209],
  '2': [697, 1336],
  '3': [697, 1477],
  '4': [770, 1209],
  '5': [770, 1336],
  '6': [770, 1477],
  '7': [852, 1209],
  '8': [852, 1336],
  '9': [852, 1477],
  '*': [941, 1209],
  '0': [941, 1336],
  '#': [941, 1477],
};

export interface PstnBandpassChain {
  readonly input: AudioNode;
  readonly output: AudioNode;
  readonly highPassHz: number;
  readonly lowPassHz: number;
  isEnabled: () => boolean;
  setPstnMode: (enabled: boolean) => void;
  dispose: () => void;
}

export interface PcmPlaybackState {
  nextPlayTime: number;
  activeSources: Set<AudioBufferSourceNode>;
}

function createSoftClipCurve(drive = 1.06, samples = 1024): Float32Array<ArrayBuffer> {
  const curve = new Float32Array(new ArrayBuffer(samples * 4));
  const norm = Math.tanh(drive) || 1;
  for (let i = 0; i < samples; i++) {
    const x = (i * 2) / (samples - 1) - 1;
    curve[i] = Math.tanh(drive * x) / norm;
  }
  return curve;
}

export function createSafeAudioContext(): AudioContext | null {
  if (typeof window === 'undefined') return null;
  const AudioCtor =
    window.AudioContext ||
    (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (typeof AudioCtor !== 'function') return null;
  try {
    const ctx = new AudioCtor();
    if (ctx.state === 'suspended') {
      void Promise.resolve(ctx.resume()).catch(() => undefined);
    }
    return ctx;
  } catch {
    return null;
  }
}

export async function closeAudioContextSafely(
  audioCtx: AudioContext | null,
  mode: 'suspend' | 'close' = 'close',
): Promise<void> {
  if (!audioCtx || audioCtx.state === 'closed') return;
  try {
    if (mode === 'suspend') {
      if (audioCtx.state === 'running' && typeof audioCtx.suspend === 'function') {
        await audioCtx.suspend();
      }
      return;
    }
    if (typeof audioCtx.close === 'function') {
      await audioCtx.close();
    }
  } catch {
    // Ignore browser autoplay / already-closed lifecycle errors
  }
}

export function createPstnBandpassChain(
  audioCtx: AudioContext,
  initialEnabled = true,
  options?: { connectDestination?: boolean },
): PstnBandpassChain {
  const inputGain = audioCtx.createGain();
  const outputGain = audioCtx.createGain();
  const bypassGain = audioCtx.createGain();
  const wetGain = audioCtx.createGain();

  const highPass = audioCtx.createBiquadFilter();
  highPass.type = 'highpass';
  highPass.frequency.value = PSTN_HIGHPASS_HZ;
  highPass.Q.value = 0.707;

  const lowPass = audioCtx.createBiquadFilter();
  lowPass.type = 'lowpass';
  lowPass.frequency.value = PSTN_LOWPASS_HZ;
  lowPass.Q.value = 0.707;

  const shaper =
    typeof audioCtx.createWaveShaper === 'function' ? audioCtx.createWaveShaper() : null;
  if (shaper) {
    shaper.curve = createSoftClipCurve();
    shaper.oversample = '2x';
  }

  inputGain.connect(bypassGain);
  bypassGain.connect(outputGain);

  inputGain.connect(highPass);
  highPass.connect(lowPass);
  if (shaper) {
    lowPass.connect(shaper);
    shaper.connect(wetGain);
  } else {
    lowPass.connect(wetGain);
  }
  wetGain.connect(outputGain);

  if (options?.connectDestination !== false && audioCtx.destination) {
    outputGain.connect(audioCtx.destination);
  }

  let enabled = initialEnabled;
  const applyGains = (pstnActive: boolean) => {
    enabled = pstnActive;
    const now = Number.isFinite(audioCtx.currentTime) ? audioCtx.currentTime : 0;
    if (typeof wetGain.gain.setValueAtTime === 'function') {
      wetGain.gain.setValueAtTime(pstnActive ? 1 : 0, now);
      bypassGain.gain.setValueAtTime(pstnActive ? 0 : 1, now);
    } else {
      wetGain.gain.value = pstnActive ? 1 : 0;
      bypassGain.gain.value = pstnActive ? 0 : 1;
    }
  };
  applyGains(initialEnabled);

  return {
    input: inputGain,
    output: outputGain,
    highPassHz: PSTN_HIGHPASS_HZ,
    lowPassHz: PSTN_LOWPASS_HZ,
    isEnabled: () => enabled,
    setPstnMode: (nextEnabled: boolean) => {
      applyGains(Boolean(nextEnabled));
    },
    dispose: () => {
      for (const node of [inputGain, bypassGain, wetGain, highPass, lowPass, shaper, outputGain]) {
        if (!node) continue;
        try {
          node.disconnect();
        } catch {
          // Ignore already disconnected node
        }
      }
    },
  };
}

export function playDtmfTone(
  audioCtx: AudioContext | null,
  digit: string,
  options?: { muted?: boolean; durationMs?: number; destination?: AudioNode },
): boolean {
  if (!audioCtx || options?.muted || audioCtx.state === 'closed') {
    return false;
  }
  const pair = DTMF_FREQUENCIES[digit];
  if (!pair) return false;

  if (audioCtx.state === 'suspended' && typeof audioCtx.resume === 'function') {
    void Promise.resolve(audioCtx.resume()).catch(() => undefined);
  }

  const durationSec = Math.max(0.06, (options?.durationMs ?? DEFAULT_DTMF_DURATION_MS) / 1000);
  const now = Number.isFinite(audioCtx.currentTime) ? audioCtx.currentTime : 0;
  const attackEnd = now + 0.008;
  const releaseStart = Math.max(attackEnd + 0.01, now + durationSec - 0.012);
  const endTime = now + durationSec;

  const oscLow = audioCtx.createOscillator();
  const oscHigh = audioCtx.createOscillator();
  const envelope = audioCtx.createGain();

  oscLow.type = 'sine';
  oscHigh.type = 'sine';
  oscLow.frequency.value = pair[0];
  oscHigh.frequency.value = pair[1];

  envelope.gain.setValueAtTime(0.0001, now);
  envelope.gain.linearRampToValueAtTime(0.12, attackEnd);
  envelope.gain.setValueAtTime(0.12, releaseStart);
  envelope.gain.linearRampToValueAtTime(0.0001, endTime);

  oscLow.connect(envelope);
  oscHigh.connect(envelope);
  envelope.connect(options?.destination ?? audioCtx.destination);

  oscLow.onended = () => {
    try {
      oscLow.disconnect();
      oscHigh.disconnect();
      envelope.disconnect();
    } catch {
      // Ignore cleanup errors
    }
  };

  oscLow.start(now);
  oscHigh.start(now);
  oscLow.stop(endTime + 0.005);
  oscHigh.stop(endTime + 0.005);
  return true;
}

export function playSoftRingingBurst(
  audioCtx: AudioContext | null,
  options?: { muted?: boolean; destination?: AudioNode },
): () => void {
  if (!audioCtx || options?.muted || audioCtx.state === 'closed') {
    return () => {};
  }
  if (audioCtx.state === 'suspended' && typeof audioCtx.resume === 'function') {
    void Promise.resolve(audioCtx.resume()).catch(() => undefined);
  }
  const now = Number.isFinite(audioCtx.currentTime) ? audioCtx.currentTime : 0;
  const end = now + 0.34;
  const oscA = audioCtx.createOscillator();
  const oscB = audioCtx.createOscillator();
  const gain = audioCtx.createGain();
  oscA.type = 'sine';
  oscB.type = 'sine';
  oscA.frequency.value = 400;
  oscB.frequency.value = 450;
  gain.gain.setValueAtTime(0.0001, now);
  gain.gain.linearRampToValueAtTime(0.045, now + 0.02);
  gain.gain.setValueAtTime(0.045, end - 0.03);
  gain.gain.linearRampToValueAtTime(0.0001, end);
  oscA.connect(gain);
  oscB.connect(gain);
  gain.connect(options?.destination ?? audioCtx.destination);
  oscA.start(now);
  oscB.start(now);
  oscA.stop(end + 0.005);
  oscB.stop(end + 0.005);
  return () => {
    try {
      oscA.stop();
      oscB.stop();
      oscA.disconnect();
      oscB.disconnect();
      gain.disconnect();
    } catch {
      // Ignore stop errors
    }
  };
}

export function enqueuePcm16ToDestination(
  audioCtx: AudioContext,
  bytes: ArrayBuffer,
  sampleRate: number,
  destination: AudioNode,
  state: PcmPlaybackState,
  onEnded?: () => void,
): void {
  const evenBytes = bytes.byteLength - (bytes.byteLength % 2);
  if (evenBytes <= 0) return;
  const int16 = new Int16Array(bytes, 0, evenBytes / 2);
  if (int16.length === 0) return;
  if (audioCtx.state === 'suspended' && typeof audioCtx.resume === 'function') {
    void Promise.resolve(audioCtx.resume()).catch(() => undefined);
  }
  const buffer = audioCtx.createBuffer(1, int16.length, sampleRate);
  const channel = buffer.getChannelData(0);
  for (let i = 0; i < int16.length; i++) {
    channel[i] = int16[i] / 32768;
  }
  const fadeSamples = Math.min(48, Math.floor(int16.length / 8));
  for (let i = 0; i < fadeSamples; i++) {
    const ramp = i / fadeSamples;
    channel[i] *= ramp;
    channel[int16.length - 1 - i] *= ramp;
  }
  const src = audioCtx.createBufferSource();
  src.buffer = buffer;
  src.connect(destination);
  const startAt = Math.max(audioCtx.currentTime + 0.005, state.nextPlayTime);
  state.nextPlayTime = startAt + buffer.duration;
  state.activeSources.add(src);
  src.onended = () => {
    state.activeSources.delete(src);
    if (state.activeSources.size === 0) onEnded?.();
  };
  src.start(startAt);
}

export function stopAllQueuedSources(
  audioCtx: AudioContext | null,
  state: PcmPlaybackState,
): void {
  state.activeSources.forEach((src) => {
    try {
      src.stop();
      src.disconnect();
    } catch {
      // Ignore already stopped nodes
    }
  });
  state.activeSources.clear();
  state.nextPlayTime = audioCtx ? audioCtx.currentTime : 0;
}
