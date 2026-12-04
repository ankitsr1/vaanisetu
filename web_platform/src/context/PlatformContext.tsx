import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import {
  ResolvedBackend,
  STORAGE_KEYS,
  VaaniApiClient,
  discoverBackendFromKV,
  probeHealth,
} from '../lib/apiClient';
import { WebAudioEngine } from '../lib/audioEngine';

export type ThemeMode = 'light' | 'dark';
export type WaveState = 'idle' | 'listening' | 'translating' | 'speaking';

interface PlatformContextValue {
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

const PlatformContext = createContext<PlatformContextValue | null>(null);

function readStored(key: string, fallback: string): string {
  try {
    return localStorage.getItem(key) ?? fallback;
  } catch {
    return fallback;
  }
}

function writeStored(key: string, val: string): void {
  try {
    localStorage.setItem(key, val);
  } catch {
    // Ignore storage quota / private mode
  }
}

function loadInitialAsrMode(): string {
  try {
    const ver = Number(localStorage.getItem(STORAGE_KEYS.schemaVersion) || '1');
    const stored = (localStorage.getItem(STORAGE_KEYS.asrMode) || 'translate').replace(/^"|"$/g, '');
    if (ver < 2) {
      const migrated = stored === 'transcribe' ? 'translate' : stored;
      localStorage.setItem(STORAGE_KEYS.schemaVersion, '2');
      localStorage.setItem(STORAGE_KEYS.asrMode, migrated);
      return migrated;
    }
    return stored || 'translate';
  } catch {
    return 'translate';
  }
}

export const PlatformProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [theme, setTheme] = useState<ThemeMode>(() =>
    readStored(STORAGE_KEYS.theme, 'light') === 'dark' ? 'dark' : 'light',
  );
  const [use3D, setUse3D] = useState<boolean>(() => {
    const stored = readStored(STORAGE_KEYS.visuals3d, '');
    if (stored === 'lite') return false;
    if (stored === 'on') return true;
    try {
      return !window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    } catch {
      return true;
    }
  });
  const [targetLang, setTargetLangState] = useState<string>(() => readStored(STORAGE_KEYS.targetLang, 'ta'));
  const [hometownLabel, setHometownLabel] = useState<string>(() => readStored(STORAGE_KEYS.hometown, 'Kanpur'));
  const [asrMode, setAsrModeState] = useState<string>(loadInitialAsrMode);
  const [domain, setDomain] = useState<string>('general');
  const [tone, setTone] = useState<string>('neutral');
  const [persona, setPersona] = useState<string>('charvi');
  const [pace, setPace] = useState<number>(1.0);
  const [pitch, setPitch] = useState<number>(0.0);

  const [backendStatus, setBackendStatus] = useState<'connecting' | 'live' | 'preview'>('connecting');
  const [backendHttp, setBackendHttp] = useState<string>('');
  const [backendWs, setBackendWs] = useState<string>('');
  const [rttMs, setRttMs] = useState<number>(0);
  const [waveState, setWaveState] = useState<WaveState>('idle');
  const [toastMessage, setToastMessage] = useState<string>('');
  const toastTimer = useRef<number | null>(null);
  const warmRttTimer = useRef<number | null>(null);
  const mountedRef = useRef<boolean>(true);
  const kvAbortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      if (toastTimer.current) {
        window.clearTimeout(toastTimer.current);
        toastTimer.current = null;
      }
      if (warmRttTimer.current) {
        window.clearTimeout(warmRttTimer.current);
        warmRttTimer.current = null;
      }
      if (kvAbortRef.current) {
        kvAbortRef.current.abort();
        kvAbortRef.current = null;
      }
    };
  }, []);

  const toast = useCallback((msg: string) => {
    if (!mountedRef.current || typeof window === 'undefined') return;
    setToastMessage(msg);
    if (toastTimer.current) window.clearTimeout(toastTimer.current);
    toastTimer.current = window.setTimeout(() => {
      if (mountedRef.current && typeof window !== 'undefined') {
        setToastMessage('');
      }
    }, 3400);
  }, []);

  const audio = useMemo(() => new WebAudioEngine(), []);
  const applyBackend = useCallback((resolved: ResolvedBackend | null) => {
    if (!mountedRef.current || typeof window === 'undefined') return;
    if (resolved) {
      setBackendHttp(resolved.httpUrl);
      setBackendWs(resolved.wsUrl);
      setRttMs(resolved.rttMs);
      setBackendStatus('live');
    } else {
      setBackendHttp('');
      setBackendWs('');
      setRttMs(0);
      setBackendStatus('preview');
    }
  }, []);

  const api = useMemo(() => new VaaniApiClient('', applyBackend), [applyBackend]);

  const refreshKV = useCallback(
    async (manual = false, signal?: AbortSignal) => {
      if (!mountedRef.current || typeof window === 'undefined') return null;
      let localController: AbortController | null = null;
      let activeSignal = signal;
      if (!activeSignal) {
        kvAbortRef.current?.abort();
        localController = new AbortController();
        kvAbortRef.current = localController;
        activeSignal = localController.signal;
      }
      if (manual) setBackendStatus('connecting');
      const resolved = await discoverBackendFromKV(activeSignal);
      if (!mountedRef.current || activeSignal.aborted || typeof window === 'undefined') {
        return resolved;
      }
      api.setHttpBase(resolved?.httpUrl || '');
      applyBackend(resolved);
      if (resolved) {
        if (warmRttTimer.current) window.clearTimeout(warmRttTimer.current);
        warmRttTimer.current = window.setTimeout(() => {
          if (!mountedRef.current || activeSignal.aborted || typeof window === 'undefined') return;
          void probeHealth(resolved.httpUrl, activeSignal).then((warm) => {
            if (warm.ok && mountedRef.current && !activeSignal.aborted && typeof window !== 'undefined') {
              setRttMs(warm.rttMs);
            }
          });
        }, 1200);
      }
      if (manual) {
        toast(
          resolved
            ? `Synced with live VaaniSetu GPU (${resolved.rttMs} ms)`
            : 'Interactive Preview Mode active — start RTX demo script to connect live GPU',
        );
      }
      return resolved;
    },
    [api, applyBackend, toast],
  );

  useEffect(() => {
    if (typeof document !== 'undefined') {
      document.documentElement.setAttribute('data-theme', theme);
    }
    writeStored(STORAGE_KEYS.theme, theme);
  }, [theme]);

  useEffect(() => {
    const controller = new AbortController();
    kvAbortRef.current?.abort();
    kvAbortRef.current = controller;
    void refreshKV(false, controller.signal);
    return () => {
      controller.abort();
    };
  }, [refreshKV]);

  const toggleTheme = useCallback(() => {
    setTheme((prev) => (prev === 'light' ? 'dark' : 'light'));
  }, []);

  const syncPrefsRemote = useCallback(
    (patch: Partial<{ default_output_lang: string; hometown_label: string; asr_mode: string; visuals_3d_mode: 'on' | 'lite' }>) => {
      if (!api.getHttpBase()) return;
      void api.putSpeechPreferences(patch).catch(() => {});
    },
    [api],
  );

  const toggle3D = useCallback(() => {
    setUse3D((prev) => {
      const next = !prev;
      const mode: 'on' | 'lite' = next ? 'on' : 'lite';
      writeStored(STORAGE_KEYS.visuals3d, mode);
      syncPrefsRemote({ visuals_3d_mode: mode });
      toast(next ? '3D WebGL Kinetic Wave enabled' : '3D Lite 2D mode enabled');
      return next;
    });
  }, [syncPrefsRemote, toast]);

  const setTargetLang = useCallback(
    (lang: string, label?: string) => {
      setTargetLangState(lang);
      writeStored(STORAGE_KEYS.targetLang, lang);
      if (label) {
        setHometownLabel(label);
        writeStored(STORAGE_KEYS.hometown, label);
      }
      syncPrefsRemote({
        default_output_lang: lang,
        ...(label ? { hometown_label: label } : {}),
      });
    },
    [syncPrefsRemote],
  );

  const setAsrMode = useCallback(
    (mode: string) => {
      setAsrModeState(mode);
      writeStored(STORAGE_KEYS.asrMode, mode);
      writeStored(STORAGE_KEYS.schemaVersion, '2');
      syncPrefsRemote({ asr_mode: mode });
    },
    [syncPrefsRemote],
  );

  const value = useMemo<PlatformContextValue>(
    () => ({
      theme,
      toggleTheme,
      use3D,
      toggle3D,
      targetLang,
      setTargetLang,
      hometownLabel,
      asrMode,
      setAsrMode,
      domain,
      setDomain,
      tone,
      setTone,
      persona,
      setPersona,
      pace,
      setPace,
      pitch,
      setPitch,
      backendStatus,
      backendHttp,
      backendWs,
      rttMs,
      refreshKV,
      waveState,
      setWaveState,
      api,
      audio,
      toastMessage,
      toast,
    }),
    [
      theme,
      toggleTheme,
      use3D,
      toggle3D,
      targetLang,
      setTargetLang,
      hometownLabel,
      asrMode,
      setAsrMode,
      domain,
      tone,
      persona,
      pace,
      pitch,
      backendStatus,
      backendHttp,
      backendWs,
      rttMs,
      refreshKV,
      waveState,
      api,
      audio,
      toastMessage,
      toast,
    ],
  );

  return (
    <PlatformContext.Provider value={value}>
      {children}
      {toastMessage ? (
        <div
          role="status"
          aria-live="polite"
          className="fixed bottom-5 right-5 z-50 rounded-xl px-4 py-3 text-sm font-semibold shadow-2xl"
          style={{ background: 'var(--ink-primary)', color: 'var(--bg-canvas)' }}
        >
          {toastMessage}
        </div>
      ) : null}
    </PlatformContext.Provider>
  );
};

export function usePlatform(): PlatformContextValue {
  const ctx = useContext(PlatformContext);
  if (!ctx) throw new Error('usePlatform must be used inside PlatformProvider');
  return ctx;
}
