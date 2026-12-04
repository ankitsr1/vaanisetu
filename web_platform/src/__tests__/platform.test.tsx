import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { PlatformProvider } from '../context/PlatformContext';
import { AppRoutes } from '../App';
import { STORAGE_KEYS, discoverBackendFromKV, validateBackendUrl } from '../lib/apiClient';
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

describe('VaaniSetu Flagship Multi-Page Web Platform (v2.2.0-web)', () => {
  it('renders flagship home with light/dark toggle, 3D toggle, trust strip & Quantum Mind Network badge', async () => {
    const { unmount } = renderAt('/');
    expect(screen.getByText(/Built for All of India/i)).toBeInTheDocument();
    expect(screen.getByTestId('home-trust-strip')).toBeInTheDocument();
    expect(screen.getAllByText(/Quantum Mind Network/i).length).toBeGreaterThanOrEqual(1);

    fireEvent.click(screen.getByTestId('toggle-theme-btn'));
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark');
    fireEvent.click(screen.getByTestId('toggle-theme-btn'));
    expect(document.documentElement.getAttribute('data-theme')).toBe('light');

    fireEvent.click(screen.getByTestId('toggle-3d-btn'));
    expect(localStorage.getItem(STORAGE_KEYS.visuals3d)).toBe('lite');
    unmount();
  });

  it('toggles Airplane Mode on Interactive Showcase Bento and renders Smart AI Frame synergy', async () => {
    const { unmount } = renderAt('/');
    const modeBtn = screen.getByRole('button', { name: /Airplane Mode: ON/i });
    fireEvent.click(modeBtn);
    expect(screen.getByRole('button', { name: /Hybrid Cloud/i })).toBeInTheDocument();
    expect(screen.getByText(/Powering Smart AI Frame/i)).toBeInTheDocument();
    unmount();
  });

  it('migrates legacy schema v1 asr_mode="transcribe" cleanly to "translate"', async () => {
    localStorage.clear();
    localStorage.setItem(STORAGE_KEYS.asrMode, '"transcribe"');
    const { unmount } = renderAt('/products/speech-to-speech');
    await screen.findByText(/Speak Any Indian Language/i);
    expect(localStorage.getItem(STORAGE_KEYS.schemaVersion)).toBe('2');
    expect(localStorage.getItem(STORAGE_KEYS.asrMode)).toBe('translate');
    unmount();
  });

  it('computes Pricing Savings Calculator & O(1) Indian PIN/city lookups accurately', () => {
    const res = computeMonthlyCosts(50000);
    expect(res.sarvam).toBe(175000);
    expect(res.bolna).toBe(276000);
    expect(res.vaani).toBeLessThan(res.sarvam);

    const pinTa = resolveHometownOrPin('625001');
    expect(pinTa?.lang).toBe('ta');
    const cityHi = resolveHometownOrPin('Kanpur');
    expect(cityHi?.lang).toBe('hi');
  });

  it('renders all 10 routes cleanly without errors via lazy chunks', async () => {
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
      expect(await screen.findByText(pattern)).toBeInTheDocument();
      unmount();
    }
  });

  it('supports Voice Agent Auto-Build, Selected Inspector, and custom draft deletion', async () => {
    const { unmount } = renderAt('/products/voice-agents');
    expect(await screen.findByTestId('agent-blueprint-inspector')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Auto-Build Agent/i }));
    await waitFor(() => {
      expect(screen.getAllByText(/Custom Draft/i).length).toBeGreaterThanOrEqual(1);
    });
    const delBtn = screen.getByRole('button', { name: /Delete custom agent/i });
    fireEvent.click(delBtn);
    expect(screen.queryByRole('button', { name: /Delete custom agent/i })).not.toBeInTheDocument();
    unmount();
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
        return new Response(JSON.stringify({ status: 'ok', platform_version: '2.2.0' }), { status: 200 });
      }
      return new Response('{}', { status: 404 });
    });

    const resolved = await discoverBackendFromKV();
    expect(resolved?.wsUrl).toBe('wss://fresh-rtx-tunnel.trycloudflare.com');
    expect(resolved?.source).toBe('cloudflare_kv');
    fetchSpy.mockRestore();
  });

  it('rejects SSRF internal IPs, credentials, and javascript: schemes in validateBackendUrl', () => {
    expect(validateBackendUrl('javascript:alert(1)')).toBeNull();
    expect(validateBackendUrl('data:text/html,<script>alert(1)</script>')).toBeNull();
    expect(validateBackendUrl('https://169.254.169.254/latest/meta-data')).toBeNull();
    expect(validateBackendUrl('https://10.0.0.5:8000')).toBeNull();
    expect(validateBackendUrl('https://user:pass@evil.example.com')).toBeNull();
    expect(validateBackendUrl('wss://valid-tunnel.trycloudflare.com/')).toBe('wss://valid-tunnel.trycloudflare.com');
  });

  it('injects backend API URL (never static vaanisetu.pages.dev) in MCP quickstart snippet', async () => {
    const { unmount } = renderAt('/developers');
    await screen.findByText(/Sovereign Own-Model Gateway/i);
    const preBlocks = document.querySelectorAll('pre');
    const mcpBlock = Array.from(preBlocks).find((el) => el.textContent?.includes('vaanisetu-mcp'));
    expect(mcpBlock?.textContent).toContain('VAANISETU_API_URL');
    expect(mcpBlock?.textContent).not.toContain('"VAANISETU_API_URL": "https://vaanisetu.pages.dev"');
    unmount();
  });

  it('auto-syncs Speak sample transcript card cleanly to selected Tamil output language', async () => {
    localStorage.setItem(STORAGE_KEYS.targetLang, 'ta');
    const { unmount } = renderAt('/products/speech-to-speech');
    expect(await screen.findByText(/கான்பூரிலிருந்து சென்னைக்கான/i)).toBeInTheDocument();
    expect(document.body.textContent).not.toContain('`Kanpur`');
    unmount();
  });

  it('keeps Document AI extracted fields unclipped with readable wrapping & 5-pillar controls', async () => {
    const { unmount } = renderAt('/products/document-ai');
    fireEvent.click(await screen.findByRole('button', { name: 'Extract (Schema)' }));
    expect(screen.getByText(/Structured Result \(EXTRACT\)/i)).toBeInTheDocument();
    const diagBox = screen.getByLabelText('Edit Clinical Diagnosis') as HTMLTextAreaElement;
    expect(diagBox.tagName).toBe('TEXTAREA');
    expect(diagBox.className).toContain('break-words');
    expect(screen.getByTestId('doc-pii-pill')).toBeInTheDocument();
    expect(screen.getByTestId('doc-translate-pill')).toBeInTheDocument();
    unmount();
  });

  it('syncs Content Studio Tamil script, enables Waveform Play & .wav export, and runs Transliterate', async () => {
    localStorage.setItem(STORAGE_KEYS.targetLang, 'ta');
    const { unmount } = renderAt('/products/content-studio');
    const scriptInput = (await screen.findByLabelText(/Text to Speak/i)) as HTMLTextAreaElement;
    expect(scriptInput.value).toContain('வணக்கம்');

    expect(screen.getByTestId('studio-export-wav')).toHaveAttribute('download', 'vaanisetu_ta.wav');
    const playBtn = screen.getByTestId('studio-deck-play-btn');
    fireEvent.click(playBtn);
    expect(screen.getByTestId('studio-deck-play-btn')).toHaveTextContent(/Stop/i);
    fireEvent.click(playBtn);

    fireEvent.click(screen.getByRole('button', { name: /Transliterate \(Latin\)/i }));
    expect(screen.getByTestId('studio-transform-output').textContent).toContain('Latin Transliteration');
    unmount();
  });

  it('displays Quantum Mind Network security trust center (ISO 27001 & NIST AI RMF) & contact email', async () => {
    const { unmount } = renderAt('/security');
    expect(
      await screen.findByText(/Quantum Mind Network — Enterprise AI, Smart Glass & Quantum Computing/i),
    ).toBeInTheDocument();
    expect(screen.getAllByText(/ISO 27001 & NIST AI RMF/i).length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText(/ankit\.srivastava@quantummindnetwork\.com/i)).toBeInTheDocument();
    unmount();
  });

  it('displays 4 bespoke Indian vertical story cards on Home with clean navigation buttons', async () => {
    const { unmount } = renderAt('/');
    expect(screen.getByText('Hospital OPD Counter')).toBeInTheDocument();
    expect(screen.getByText('Inter-State Freight Highway')).toBeInTheDocument();
    expect(screen.getByText('Railway Station Helpdesk')).toBeInTheDocument();
    expect(screen.getByText('Rural Banking Kiosk')).toBeInTheDocument();
    unmount();
  });

  it('verifies v2.2 release badge in footer and navbar banner', async () => {
    const { unmount } = renderAt('/');
    expect(screen.getByText(/VaaniSetu Sovereign Stack v2\.2/i)).toBeInTheDocument();
    expect(screen.getByText(/v2\.2\.0-web/i)).toBeInTheDocument();
    unmount();
  });

  it('switches Homepage Use Case vertical pills cleanly without clipping', async () => {
    const { unmount } = renderAt('/');
    const finBtn = screen.getByRole('button', { name: /BFSI/i });
    fireEvent.click(finBtn);
    expect(screen.getByText(/All 6 Verticals/i)).toBeInTheDocument();
    unmount();
  });
});
