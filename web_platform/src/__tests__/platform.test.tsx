import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { PlatformProvider } from '../context/PlatformContext';
import { AppRoutes } from '../App';
import { STORAGE_KEYS, discoverBackendFromKV } from '../lib/apiClient';
import { resolveHometownOrPin } from '../data/languages';
import { computeMonthlyCosts } from '../components/SavingsCalculator';

function renderAt(path: string) {
  return render(
    <PlatformProvider>
      <MemoryRouter initialEntries={[path]}>
        <AppRoutes />
      </MemoryRouter>
    </PlatformProvider>,
  );
}

describe('VaaniSetu Flagship Multi-Page Web Platform (v2.0.0-web)', () => {
  it('renders flagship home with light/dark toggle, 3D toggle, trust strip & calculator', async () => {
    const { unmount } = renderAt('/');
    expect(screen.getByText(/Built for All of India/i)).toBeInTheDocument();
    expect(screen.getByTestId('home-trust-strip')).toBeInTheDocument();

    fireEvent.click(screen.getByTestId('toggle-theme-btn'));
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark');
    fireEvent.click(screen.getByTestId('toggle-theme-btn'));
    expect(document.documentElement.getAttribute('data-theme')).toBe('light');

    fireEvent.click(screen.getByTestId('toggle-3d-btn'));
    expect(localStorage.getItem(STORAGE_KEYS.visuals3d)).toBe('lite');
    unmount();
  });

  it('migrates legacy schema v1 asr_mode="transcribe" cleanly to "translate"', async () => {
    localStorage.clear();
    localStorage.setItem(STORAGE_KEYS.asrMode, '"transcribe"');
    const { unmount } = renderAt('/products/speech-to-speech');
    expect(localStorage.getItem(STORAGE_KEYS.schemaVersion)).toBe('2');
    expect(localStorage.getItem(STORAGE_KEYS.asrMode)).toBe('translate');
    unmount();
  });

  it('computes Pricing Savings Calculator & resolves 6-digit PIN codes accurately', () => {
    const res = computeMonthlyCosts(50000);
    expect(res.sarvam).toBe(175000);
    expect(res.bolna).toBe(276000);
    expect(res.vaani).toBeLessThan(res.sarvam);

    const pinTa = resolveHometownOrPin('625001');
    expect(pinTa?.lang).toBe('ta');
    const cityHi = resolveHometownOrPin('Kanpur');
    expect(cityHi?.lang).toBe('hi');
  });

  it('renders all 10 routes cleanly without errors', async () => {
    const routes = [
      ['/', /Built for All of India/i],
      ['/products/speech-to-speech', /Speak Any Indian Language/i],
      ['/products/document-ai', /Parse, Extract, Classify, Split/i],
      ['/products/voice-agents', /Self-Improve Voice Agents/i],
      ['/products/content-studio', /Neural Voices, Multi-Speaker Dubbing/i],
      ['/products/edge', /17 SHA-256 Verified Offline Packs/i],
      ['/use-cases', /Where Connectivity, Languages/i],
      ['/pricing', /Scale Without Per-Minute Tax/i],
      ['/developers', /Sovereign Own-Model Gateway/i],
      ['/security', /Healthcare, BFSI/i],
    ] as const;

    for (const [route, pattern] of routes) {
      const { unmount } = renderAt(route);
      expect(screen.getByText(pattern)).toBeInTheDocument();
      unmount();
    }
  });

  it('supports Voice Agent Auto-Build and custom draft deletion while protecting templates', async () => {
    renderAt('/products/voice-agents');
    fireEvent.click(screen.getByRole('button', { name: /Auto-Build Agent/i }));
    await waitFor(() => {
      expect(screen.getAllByText(/Custom Draft/i).length).toBeGreaterThanOrEqual(1);
    });
    const delBtn = screen.getByRole('button', { name: /Delete custom agent/i });
    fireEvent.click(delBtn);
    expect(screen.queryByRole('button', { name: /Delete custom agent/i })).not.toBeInTheDocument();
  });

  it('self-heals stale trycloudflare tunnel via Cloudflare KV /runtime-config.json', async () => {
    localStorage.setItem(STORAGE_KEYS.backendWsOverride, 'wss://stale-old-tunnel.trycloudflare.com');
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes('/runtime-config.json')) {
        return new Response(
          JSON.stringify({
            backend_ws_url: 'wss://fresh-rtx-tunnel.trycloudflare.com',
            source: 'cloudflare_kv',
          }),
          { status: 200 },
        );
      }
      if (url.includes('fresh-rtx-tunnel.trycloudflare.com/health')) {
        return new Response(JSON.stringify({ status: 'ok', platform_version: '2.0.0' }), { status: 200 });
      }
      return new Response('{}', { status: 404 });
    });

    const resolved = await discoverBackendFromKV();
    expect(resolved?.wsUrl).toBe('wss://fresh-rtx-tunnel.trycloudflare.com');
    expect(resolved?.source).toBe('cloudflare_kv');
    fetchSpy.mockRestore();
  });

  it('supports Document AI 5-pillar pills and Content Studio controls', () => {
    renderAt('/products/document-ai');
    fireEvent.click(screen.getByRole('button', { name: 'Extract (Schema)' }));
    expect(screen.getByText(/Structured Result \(EXTRACT\)/i)).toBeInTheDocument();
    expect(screen.getByTestId('doc-pii-pill')).toBeInTheDocument();
    expect(screen.getByTestId('doc-translate-pill')).toBeInTheDocument();

    renderAt('/products/content-studio');
    expect(screen.getByLabelText(/Output Voice Language/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /OPD · हिन्दी/i })).toBeInTheDocument();
  });
});
