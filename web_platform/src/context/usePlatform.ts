import { createContext, useContext } from 'react';
import { ResolvedBackend, VaaniApiClient } from '../lib/apiClient';
import { WebAudioEngine } from '../lib/audioEngine';

export type ThemeMode = 'light' | 'dark';
export type WaveState = 'idle' | 'listening' | 'translating' | 'speaking';

export interface PlatformContextValue {
  theme: ThemeMode;
  toggleTheme: () => void;
  use3D: boolean;
  toggle3D: () => void;
  targetLang: string;
  setTargetLang: (lang: string, label?: string) => void;
  hometownLabel: string;
  asrMode: string;
  setAsrMode: (mode: string) => void;
  domain: string;
  setDomain: (d: string) => void;
  tone: string;
  setTone: (t: string) => void;
  persona: string;
  setPersona: (p: string) => void;
  pace: number;
  setPace: (p: number) => void;
  pitch: number;
  setPitch: (p: number) => void;
  backendStatus: 'connecting' | 'live' | 'preview';
  backendHttp: string;
  backendWs: string;
  rttMs: number;
  refreshKV: (manual?: boolean) => Promise<ResolvedBackend | null>;
  waveState: WaveState;
  setWaveState: (s: WaveState) => void;
  api: VaaniApiClient;
  audio: WebAudioEngine;
  toastMessage: string;
  toast: (msg: string) => void;
}

export const PlatformContext = createContext<PlatformContextValue | null>(null);

export function usePlatform(): PlatformContextValue {
  const ctx = useContext(PlatformContext);
  if (!ctx) throw new Error('usePlatform must be used inside PlatformProvider');
  return ctx;
}
