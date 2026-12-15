import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { PlatformProvider } from '../context/PlatformContext';
import { AppRoutes } from '../App';
import { consumeSseStreamCleanly } from '../lib/sseCleanReader';
import {
  HttpStatusError,
  RequestTimeoutError,
  STORAGE_KEYS,
  VaaniApiClient,
  discoverBackendFromKV,
  isAbortError,
  validateBackendUrl,
} from '../lib/apiClient';
import {
  buildClientAbdmFhirBundle, confirmMedicine, exportScheduleH1Csv,
  opdExportRows, opdReportJson, prescriptionSpeech, sampleResult, scheduleH1CsvRows,
} from '../lib/opdPrescription';
import { formatCsvRow } from '../lib/csvSanitize';
import { LANGUAGES_23, formatDropdownLanguageLabel, getLanguageMeta, resolveHometownOrPin } from '../data/languages';
import {
  DOC_SAMPLES,
  TEMPLATES_12,
  extractDocQualityBadges,
  mapBackendFieldsToBBox,
  resolveTemplateForDocCategory,
  resolveUiCategoryForDocument,
} from '../data/docSamples';
import { computeScaledDimensions, isPreprocessableRasterImage, preprocessImageForOcr } from '../lib/imagePreprocess';
import { computeMonthlyCosts } from '../data/pricing';
import { buildQrMatrix, buildQrSvgPath } from '../lib/qrSvg';
import { DEFAULT_PUBLIC_API_HTTP, DEFAULT_PUBLIC_API_WS } from '../lib/runtimeOrigin';
import { DocProcessingProgressBar } from '../components/doc/DocProcessingProgressBar';
import { measureWarmHealthRtt, parseServerTimingMs } from '../lib/rttProbe';
import { SmartGlassesWebGLRig } from '../components/smartframe/SmartGlassesWebGLRig';
import {
  DTMF_FREQUENCIES,
  closeAudioContextSafely,
  createPstnBandpassChain,
  playDtmfTone,
} from '../lib/pstnAudioFilter';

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
  it('keeps OPD scanning disabled until the upload destination is ready', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(() => new Promise<Response>(() => undefined));
    const { unmount } = renderAt('/products/opd-prescription');
    try {
      expect(await screen.findByLabelText('Upload complete prescription sheet')).toBeDisabled();
      expect(screen.getByRole('button', { name: 'Scan 20 DPI sample' })).toBeDisabled();
      expect(screen.getByRole('button', { name: 'Show sample results' })).toBeEnabled();
    } finally {
      unmount();
      fetchSpy.mockRestore();
    }
  });
  it('renders the full-page OPD demo with review fields and audio action', async () => {
    renderAt('/products/opd-prescription');
    expect(await screen.findByText(/Full-Page Mode.*No Cropping/i)).toBeInTheDocument();
    fireEvent.click(screen.getByText('Try another fictional sheet'));
    expect(screen.getByRole('button', { name: 'Negative emergency card' })).toBeVisible();
    fireEvent.click(screen.getByRole('button', { name: /sample results/i }));
    expect(screen.getByRole('button', { name: 'Rotate clockwise' })).toBeVisible();
    expect(screen.getByRole('button', { name: 'Open full sheet' })).toBeVisible();
    expect(screen.getByRole('columnheader', { name: 'Generic salt' })).toBeInTheDocument();
    expect(screen.getByText(/Missing \/ Unreadable Information/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Explain Prescription Aloud/i })).toBeDisabled();
    expect(document.body.textContent).not.toMatch(/glm-ocr|q8_0|trycloudflare/i);
  });
  it('rejects stale catalog choices on rapid edits and failed searches', async () => {
    const search = vi.spyOn(VaaniApiClient.prototype, 'searchOpdCatalog');
    const item = { brand: 'SyntheticOne', generic_salt: '', dosage_form: 'Tablet', similarity: 1 };
    let finish: () => void = () => { throw new Error('Lookup did not start'); };
    search.mockImplementationOnce(() => new Promise(resolve => { finish = () => resolve([item]); }))
      .mockResolvedValueOnce([{ ...item, brand: 'SyntheticTwo' }])
      .mockRejectedValueOnce(new Error('offline'));
    const { unmount } = renderAt('/products/opd-prescription');
    try {
      fireEvent.click(await screen.findByRole('button', { name: /show sample results/i }));
      const field = screen.getByLabelText('Search catalog on line 1');
      fireEvent.change(field, { target: { value: 'First' } });
      await waitFor(() => expect(search).toHaveBeenCalledTimes(1));
      fireEvent.change(field, { target: { value: 'Second' } });
      expect(await screen.findByText('SyntheticTwo')).toBeVisible();
      expect(search.mock.calls[0][2]?.aborted).toBe(true);
      finish();
      fireEvent.change(field, { target: { value: 'Third' } });
      expect(screen.queryByText('SyntheticTwo')).toBeNull();
      expect(await screen.findByText(/Search unavailable/)).toBeVisible();
      expect(screen.queryByText('SyntheticOne')).toBeNull();
    } finally {
      unmount();
      search.mockRestore();
    }
  });
  it('previews the uploaded OPD sheet, shows review leads and releases the preview URL', async () => {
    const createUrl = vi.fn(() => 'blob:uploaded-opd');
    const revokeUrl = vi.fn();
    vi.stubGlobal('URL', Object.assign(class extends URL {}, { createObjectURL: createUrl, revokeObjectURL: revokeUrl }));
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      return new Response(JSON.stringify(url.includes('/runtime-config.json')
        ? { backend_ws_url: DEFAULT_PUBLIC_API_WS, source: 'cloudflare_kv' }
        : { status: 'ok', platform_version: '2.2.0' }), { status: 200 });
    });
    const scan = vi.spyOn(VaaniApiClient.prototype, 'scanOpdPrescription').mockResolvedValue({
      ...sampleResult,
      enhanced_preview_b64: 'YWJj',
      auto_inverted: true,
      medicines: [{ ...sampleResult.medicines[0], raw_line: 'its\' onset', matched_brand: '', generic_salt: '',
        match_status: 'needs_review', alternatives: [
          { brand: 'Emeset Injection', generic_salt: 'Ondansetron (2mg/ml)', dosage_form: 'Injection', similarity: 0.85 },
        ] }],
    });
    const { unmount } = renderAt('/products/opd-prescription');
    const review = vi.spyOn(VaaniApiClient.prototype, 'reviewOpdLines').mockResolvedValue({
      medicines: [sampleResult.medicines[1]], missing_fields: ['medicine_1_duration'],
      patient_voice_summary: 'One edited line to review.',
    });
    try {
      const input = await screen.findByLabelText('Upload complete prescription sheet');
      await waitFor(() => expect(input).toBeEnabled());
      fireEvent.change(input, { target: { files: [new File(['image'], 'my-sheet.jpg', { type: 'image/jpeg' })] } });
      expect(screen.getByRole('img', { name: 'Uploaded full sheet' })).toHaveAttribute('src', 'blob:uploaded-opd');
      expect(screen.getByText('my-sheet.jpg')).toBeInTheDocument();
      expect(await screen.findByText('Emeset Injection')).toBeVisible();
      expect(screen.getByRole('button', { name: /Explain Prescription Aloud/i })).toBeDisabled();
      expect(screen.getByText(/Negative scan corrected/)).toBeVisible();
      fireEvent.change(screen.getByLabelText('Audio language'), { target: { value: 'en' } });
      expect(screen.getByText(/Ondansetron/)).toBeVisible();
      fireEvent.click(screen.getByRole('button', { name: 'Confirm Emeset Injection on line 1' }));
      expect(screen.getByText('Reviewer confirmed')).toBeVisible();
      expect(screen.getByRole('button', { name: /Explain Prescription Aloud/i })).toBeEnabled();
      fireEvent.click(screen.getByRole('button', { name: 'Clean Text' }));
      expect(screen.getByText(/Edited transcription.*Emeset Injection.*Original scan/)).toBeVisible();
      fireEvent.click(screen.getByRole('button', { name: 'Restore scan' }));
      fireEvent.click(screen.getByRole('button', { name: 'Enhanced' }));
      expect(screen.getByRole('img', { name: 'Enhanced full sheet' })).toHaveAttribute('src', 'data:image/jpeg;base64,YWJj');
      fireEvent.click(screen.getByRole('button', { name: 'Edit medicine lines' }));
      fireEvent.change(screen.getByLabelText('One medicine per line'), { target: { value: 'Pan D OD' } });
      fireEvent.click(screen.getByRole('button', { name: 'Check edited lines' }));
      expect(await screen.findByText('One edited line to review.')).toBeVisible();
      expect(review).toHaveBeenCalledWith(['Pan D OD'], expect.any(AbortSignal));
      expect(scan).toHaveBeenCalledTimes(1);
      fireEvent.click(screen.getByRole('button', { name: 'Restore scan' }));
      expect(screen.getByText("its' onset")).toBeInTheDocument();
      scan.mockResolvedValueOnce({ ...sampleResult, medicines: [] });
      const file = new File(['test'], 'empty.jpg', { type: 'image/jpeg' });
      fireEvent.change(input, { target: { files: [file] } });
      fireEvent.click(await screen.findByRole('button', { name: /Run Deep Clinical Read/i }));
      await waitFor(() => expect(scan).toHaveBeenLastCalledWith(file, expect.any(AbortSignal), true));
      await screen.findByText('Emeset Injection');
      scan.mockResolvedValueOnce({ ...sampleResult, medicines: [] });
      fireEvent.change(input, { target: { files: [file] } });
      fireEvent.click(await screen.findByRole('button', { name: /Add Medicine Line/i }));
      expect(screen.getByLabelText('One medicine per line')).toHaveFocus();
      expect(screen.getByText(/Catalog entries are for comparison only/)).toBeVisible();
      expect(screen.getByLabelText('Search catalog on line 1')).toBeVisible();
    } finally {
      review.mockRestore();
      unmount();
      fetchSpy.mockRestore();
      scan.mockRestore();
      vi.unstubAllGlobals();
    }
    expect(revokeUrl).toHaveBeenCalledWith('blob:uploaded-opd');
  });
  it('labels manually edited lines and preserves the source in spreadsheet exports', () => {
    const rows = opdExportRows({ ...sampleResult, original_medicine_lines: ['Unclear name'] });
    expect(rows[0][0]).toBe('Edited transcription');
    expect(rows.flat()).toContain('Unclear name');
    expect(rows.flat()).toContain(sampleResult.clinical_safety_notice);
  });
  it('excludes weak hidden candidates from the review and spreadsheet', () => {
    const weak = { brand: 'Hidden brand', generic_salt: 'Hidden ingredient', dosage_form: 'Tablet', similarity: 0.55 };
    const rows = opdExportRows({ ...sampleResult, medicines: [{ ...sampleResult.medicines[0],
      matched_brand: '', generic_salt: '', alternatives: [weak], top_candidate: weak }] });
    expect(rows.flat().join(' ')).not.toMatch(/Hidden brand|Hidden ingredient/);
  });
  it('keeps name-only confirmation separate from a verified strength', () => {
    const choice = { brand: 'Example', generic_salt: '', dosage_form: 'Tablet', similarity: 1, name_only: true };
    const sample = { ...sampleResult, medicines: [{ ...sampleResult.medicines[0], matched_brand: '',
      generic_salt: '', strength: '', alternatives: [choice], top_candidate: choice }] };
    expect(opdExportRows(sample)[1][7]).toBe('Name only · Check strength');
    const confirmed = confirmMedicine(sample, 0, choice);
    expect(opdExportRows(confirmed)[1][7]).toBe('Name confirmed · Check strength');
    expect(confirmed.medicines[0].strength).toBe('');
    const line = JSON.parse(opdReportJson(confirmed)).medicines[0];
    expect(line.strength).toBe('');
    expect(line.duration).toBe(sample.medicines[0].duration);
  });
  it('labels tentative ingredients in exports and excludes them from speech', () => {
    const hint = { brand: '', generic_salt: 'Examplevir', dosage_form: 'Injection', similarity: 0.9 };
    const sample = { ...sampleResult, medicines: [{ ...sampleResult.medicines[0], matched_brand: '',
      generic_salt: '', match_status: 'needs_review' as const, alternatives: [hint], top_candidate: hint }] };
    const row = opdExportRows(sample)[1];
    expect(row[1]).toBe('');
    expect(row[2]).toBe('Examplevir');
    expect(row[7]).toBe('Possible ingredient · Check spelling');
    expect(prescriptionSpeech(sample, 'en')).not.toContain('Examplevir');
    const selected = confirmMedicine(sample, 0, { ...hint, brand: 'Example', generic_salt: 'Chosen', similarity: 0 });
    expect(opdExportRows(selected)[1][7]).toBe('Reviewer confirmed');
    expect(opdExportRows(selected)[1].join(' ')).not.toContain('Examplevir');
  });
  it('keeps OPD confirmations in every export and speaks only selected names', () => {
    const confirmed = confirmMedicine(sampleResult, 0, {
      brand: 'Example A', generic_salt: 'Example salt', dosage_form: 'Tablet', similarity: 0.66,
    });
    expect(opdExportRows(confirmed)[1]).toContain('Reviewer confirmed');
    expect(opdExportRows(confirmed)[1]).toContain('Example A');
    expect(JSON.parse(opdReportJson(confirmed)).clean_text).toContain('Example A');
    for (const lang of ['hi', 'ta', 'te', 'en']) {
      expect(prescriptionSpeech(confirmed, lang)).toContain('Example A');
      expect(prescriptionSpeech(confirmed, lang)).not.toContain('Pan-D');
    }
  });
  it('renders flagship home with light/dark toggle, 3D toggle, trust strip & Quantum Mind Network badge', async () => {
    const { unmount } = renderAt('/');
    expect(screen.getByText(/Built for All of India/i)).toBeInTheDocument();
    expect(screen.getByTestId('home-trust-strip')).toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'Voice preview' })).toBeVisible();
    await waitFor(() => expect(screen.getByRole('button', { name: 'Review a prescription' })).toBeVisible());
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

  it('renders all 11 routes cleanly without errors via lazy chunks', async () => {
    const routes = [
      ['/', /Built for All of India/i],
      ['/products/speech-to-speech', /Speak Any Indian Language/i],
      ['/products/document-ai', /Parse, Extract, Classify, Split/i],
      ['/products/voice-agents', /Self-Improve Voice Agents/i],
      ['/products/content-studio', /Neural Voices, Multi-Speaker Dubbing/i],
      ['/products/smart-frame', /Q-Translate AI™ · Q-Vision AI™ · Q-AR Nexus™/i],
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

  it('blocks untrusted third-party ?backend= query hijacks while allowing trusted VaaniSetu tunnel hosts', async () => {
    localStorage.clear();
    const seenUrls: string[] = [];
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      seenUrls.push(url);
      if (url.includes('/runtime-config.json')) {
        return new Response(JSON.stringify({ backend_ws_url: '', source: 'none' }), { status: 200 });
      }
      if (url.endsWith('/health')) {
        return new Response(JSON.stringify({ status: 'ok', platform_version: '2.2.0' }), { status: 200 });
      }
      return new Response('{}', { status: 404 });
    });

    try {
      window.history.replaceState({}, '', '/?backend=https://evil-collector.example');
      await discoverBackendFromKV();
      expect(seenUrls.some((u) => u.includes('evil-collector.example'))).toBe(false);
      expect(localStorage.getItem(STORAGE_KEYS.backendWsOverride)).toBeNull();

      seenUrls.length = 0;
      window.history.replaceState({}, '', '/?backend=wss://trusted-rtx.trycloudflare.com');
      const ok = await discoverBackendFromKV();
      expect(ok?.wsUrl).toBe('wss://trusted-rtx.trycloudflare.com');
      expect(ok?.source).toBe('query_param');
    } finally {
      window.history.replaceState({}, '', '/');
      fetchSpy.mockRestore();
    }
  });

  it('rejects SSRF internal IPs, credentials, and javascript: schemes in validateBackendUrl', () => {
    expect(validateBackendUrl('javascript:alert(1)')).toBeNull();
    expect(validateBackendUrl('data:text/html,<script>alert(1)</script>')).toBeNull();
    expect(validateBackendUrl('https://169.254.169.254/latest/meta-data')).toBeNull();
    expect(validateBackendUrl('https://10.0.0.5:8000')).toBeNull();
    expect(validateBackendUrl('https://user:pass@evil.example.com')).toBeNull();
    expect(validateBackendUrl('https://[::ffff:127.0.0.1]')).toBeNull();
    expect(validateBackendUrl('https://[::ffff:169.254.169.254]/latest/meta-data')).toBeNull();
    expect(validateBackendUrl('https://[::ffff:7f00:1]/admin')).toBeNull();
    expect(validateBackendUrl('https://[::ffff:a9fe:a9fe]/latest')).toBeNull();
    expect(validateBackendUrl('https://localhost./')).toBeNull();
    expect(validateBackendUrl('https://sub.localhost/')).toBeNull();
    expect(validateBackendUrl('https://metadata.google.internal./computeMetadata')).toBeNull();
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
    fireEvent.click(await screen.findByRole('button', { name: 'Extract (Key-Value & JSON)' }));
    expect(screen.getByText(/Structured Result \(EXTRACT\)/i)).toBeInTheDocument();
    const cleanPre = screen.getByTestId('doc-clean-plain-text');
    expect(cleanPre.className).toContain('break-words');
    fireEvent.click(screen.getByRole('button', { name: 'Key-Value' }));
    const kvCard = screen.getByTestId('doc-structured-extract-card');
    expect(kvCard.textContent).toContain('Viral Fever');
    fireEvent.click(screen.getByRole('button', { name: 'Parse' }));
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

  it('verifies v2.8 release badge in footer, navbar banner & 4-Task Home Quick Launcher', async () => {
    const { unmount } = renderAt('/');
    expect(screen.getByText(/VaaniSetu Sovereign Stack v2\.8/i)).toBeInTheDocument();
    expect(screen.getByText(/v2\.8\.0-web/i)).toBeInTheDocument();
    const launcher = screen.getByTestId('home-quick-launcher');
    expect(launcher.textContent).toContain('What Would You Like To Do?');
    expect(launcher.textContent).toContain('Translate Live Speech');
    expect(launcher.textContent).toContain('Scan & Read a Document');
    expect(launcher.textContent).toContain('Try Smart AI Frame™ (AR)');
    expect(launcher.textContent).toContain('Build a Voice Calling Agent');
    expect(screen.getByRole('link', { name: 'Q-Vision AI™' }).getAttribute('href')).toBe(
      '/products/smart-frame?pillar=q-vision',
    );
    unmount();
  });

  it('switches Homepage Use Case vertical pills cleanly without clipping', async () => {
    const { unmount } = renderAt('/');
    const finBtn = screen.getByRole('button', { name: /BFSI/i });
    fireEvent.click(finBtn);
    expect(screen.getByText(/All 6 Verticals/i)).toBeInTheDocument();
    unmount();
  });

  it('loads distinct fields for all 12 Document AI templates and executes all 5 pillars in Preview Mode', async () => {
    const { unmount } = renderAt('/products/document-ai');
    fireEvent.click(await screen.findByRole('button', { name: 'Railway Ticket / PNR' }));
    expect(screen.getByText(/IRCTC · ELECTRONIC RESERVATION SLIP/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Extract (Key-Value & JSON)' }));
    expect(screen.getByTestId('doc-pillar-banner').textContent).toContain('upi_receipt');

    fireEvent.click(screen.getByRole('button', { name: 'Classify' }));
    expect(screen.getByTestId('doc-pillar-banner').textContent).toContain('Classified as railway_ticket');
    expect((screen.getByTestId('doc-output-editor') as HTMLTextAreaElement).value).toContain('Classification Verdict');

    fireEvent.click(screen.getByRole('button', { name: 'Split Bundle' }));
    expect(screen.getByTestId('doc-pillar-banner').textContent).toContain('2 logical segments');

    // Turning off Translate Pill must still preserve non-parse pillar results in editor
    fireEvent.click(screen.getByTestId('doc-translate-pill'));
    expect((screen.getByTestId('doc-output-editor') as HTMLTextAreaElement).value).toContain('Multi-Document Bundle Split');
    fireEvent.click(screen.getByTestId('doc-translate-pill'));

    fireEvent.click(screen.getByRole('button', { name: 'Batch Translate' }));
    expect(screen.getByTestId('doc-pillar-banner').textContent).toContain('Batch Translate');
    expect(screen.getByRole('button', { name: /Export \.xlsx/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Export \.docx/i })).toBeInTheDocument();

    // Selecting English ('en') must render English output (never stale Hindi)
    fireEvent.change(screen.getByLabelText('Document translation target language'), { target: { value: 'en' } });
    fireEvent.click(screen.getByRole('button', { name: 'Parse' }));
    expect((screen.getByTestId('doc-output-editor') as HTMLTextAreaElement).value).toContain('PNR: 2841905521');
    unmount();
  });

  it('dispatches live Document AI /extract, /classify, /split, /translate-batch & /speak endpoints', async () => {
    const calledUrls: string[] = [];
    localStorage.setItem(STORAGE_KEYS.backendWsOverride, 'wss://mock-rtx.trycloudflare.com');
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      calledUrls.push(url);
      if (url.includes('/runtime-config.json')) {
        return new Response(JSON.stringify({ backend_ws_url: 'wss://mock-rtx.trycloudflare.com' }), { status: 200 });
      }
      if (url.includes('/health')) {
        return new Response(JSON.stringify({ status: 'ok', platform_version: '2.2.0' }), { status: 200 });
      }
      if (url.includes('/api/v1/user/speech-preferences')) {
        return new Response(JSON.stringify({ target_lang: 'hi' }), { status: 200 });
      }
      if (url.includes('/v1/documents/extract')) {
        return new Response(
          JSON.stringify({
            template_id: 'medical_prescription',
            fields_found: 2,
            fields_total: 2,
            extracted: { patient_name: 'Rajesh Sharma', fee: '500' },
            field_details: [
              { name: 'patient_name', value: 'Rajesh Sharma', found: true, confidence: 0.99 },
              { name: 'fee', value: '₹500.00', found: true, confidence: 0.96 },
            ],
            markdown: 'Patient: Rajesh Sharma',
          }),
          { status: 200 },
        );
      }
      if (url.includes('/v1/documents/classify')) {
        return new Response(
          JSON.stringify({
            predicted_type: 'medical_prescription',
            confidence: 0.98,
            reasoning: 'Matched OPD Rx dosage tokens',
            matched_signals: ['Rx', 'Paracetamol'],
            scores: [{ type: 'medical_prescription', confidence: 0.98 }],
          }),
          { status: 200 },
        );
      }
      if (url.includes('/v1/documents/split')) {
        return new Response(
          JSON.stringify({
            total_pages: 2,
            segment_count: 2,
            segments: [
              { segment_index: 1, doc_type: 'medical_prescription', start_page: 1, end_page: 1, confidence: 0.97, summary: 'OPD Rx' },
              { segment_index: 2, doc_type: 'receipt', start_page: 2, end_page: 2, confidence: 0.93, summary: 'Fee ₹500' },
            ],
          }),
          { status: 200 },
        );
      }
      if (url.includes('/v1/documents/translate-batch')) {
        return new Response(
          JSON.stringify({
            source_markdown: 'Patient: Rajesh Sharma',
            translations: { hi: { translated_markdown: 'रोगी: राजेश शर्मा', mt_ms: 42 } },
          }),
          { status: 200 },
        );
      }
      if (url.includes('/v1/documents/speak')) {
        return new Response(new Uint8Array([82, 73, 70, 70, 36, 0, 0, 0, 87, 65, 86, 69]), {
          status: 200,
          headers: { 'Content-Type': 'audio/wav' },
        });
      }
      return new Response('{}', { status: 200 });
    });

    const { unmount } = renderAt('/products/document-ai');
    await waitFor(() => {
      expect(calledUrls.some((u) => u.includes('/health'))).toBe(true);
    });

    fireEvent.click(screen.getByRole('button', { name: 'Extract (Key-Value & JSON)' }));
    await waitFor(() => {
      expect(calledUrls.some((u) => u.includes('/v1/documents/extract'))).toBe(true);
    });

    fireEvent.click(screen.getByRole('button', { name: 'Classify' }));
    await waitFor(() => {
      expect(calledUrls.some((u) => u.includes('/v1/documents/classify'))).toBe(true);
    });

    fireEvent.click(screen.getByRole('button', { name: 'Split Bundle' }));
    await waitFor(() => {
      expect(calledUrls.some((u) => u.includes('/v1/documents/split'))).toBe(true);
    });

    fireEvent.click(screen.getByRole('button', { name: 'Batch Translate' }));
    await waitFor(() => {
      expect(calledUrls.some((u) => u.includes('/v1/documents/translate-batch'))).toBe(true);
    });

    fireEvent.click(screen.getByTestId('doc-read-aloud-btn'));
    await waitFor(() => {
      expect(calledUrls.some((u) => u.includes('/v1/documents/speak'))).toBe(true);
    });

    fetchSpy.mockRestore();
    localStorage.clear();
    unmount();
  });

  it('extracts backend validation_report.checks and image_quality telemetry badges cleanly', () => {
    const badges = extractDocQualityBadges({
      ocr_engine: 'Vaani-Vision™ Pro',
      image_quality: { blur_detected: true, auto_enhanced: true, glare_detected: true },
      validation_report: {
        checks: [
          { id: 'verhoeff_id', label: 'Verhoeff ID ✓', passed: true },
          { id: 'gstin_mod36', label: 'GSTIN Mod-36 ✓', passed: false },
        ],
      },
    });
    expect(badges).toContain('Engine: Vaani-Vision™ Pro');
    expect(badges).toContain('Blur Restored ✓');
    expect(badges).toContain('Glare Dewarped ✓');
    expect(badges).toContain('Verhoeff ID ✓');
    expect(badges).not.toContain('GSTIN Mod-36 ✓');
  });

  it('preserves normalized coordinate bboxes and SSE fallback cleanly', () => {
    const mapped = mapBackendFieldsToBBox(
      {
        field_boxes: [
          {
            field_key: 'Aadhaar Name',
            label: 'Aadhaar Name',
            value: 'Sunita Devi',
            page: 1,
            confidence: 0.97,
            bbox: [0.1, 0.25, 0.6, 0.35],
          },
        ],
      },
      [],
      false,
    );
    expect(mapped).toHaveLength(1);
    expect(mapped[0].hasRealCoords).toBe(true);
    expect(mapped[0].box.left).toBe('10.00%');
    expect(mapped[0].box.top).toBe('25.00%');
    expect(mapped[0].box.width).toBe('50.00%');
    expect(mapped[0].box.height).toBe('10.00%');
  });

  it('maps detected document categories to matching extraction templates', () => {
    expect(resolveTemplateForDocCategory('ID_AADHAAR', 'medical_rx')).toBe('aadhaar_kyc');
    expect(resolveTemplateForDocCategory('GST_INVOICE', 'medical_rx')).toBe('gst_invoice');
    expect(resolveTemplateForDocCategory('UNKNOWN_CUSTOM_TYPE', 'medical_rx')).toBe('medical_rx');
  });

  it('downscales oversized camera captures cleanly and skips non-raster uploads', async () => {
    expect(computeScaledDimensions(4000, 3000, 2400)).toEqual({
      width: 2400,
      height: 1800,
      resized: true,
    });
    expect(computeScaledDimensions(1600, 1200, 2400)).toEqual({
      width: 1600,
      height: 1200,
      resized: false,
    });

    const jpgFile = new File([new Uint8Array([1, 2, 3])], 'phone_camera.jpg', { type: 'image/jpeg' });
    const pdfFile = new File([new Uint8Array([1, 2, 3])], 'bundle.pdf', { type: 'application/pdf' });
    const svgFile = new File(['<svg></svg>'], 'diagram.svg', { type: 'image/svg+xml' });
    expect(isPreprocessableRasterImage(jpgFile)).toBe(true);
    expect(isPreprocessableRasterImage(pdfFile)).toBe(false);
    expect(isPreprocessableRasterImage(svgFile)).toBe(false);

    const prep = await preprocessImageForOcr(jpgFile);
    expect(prep.file).toBe(jpgFile);
    expect(prep.optimized).toBe(false);
  });

  it('aborts in-flight Document AI requests cleanly on rapid pillar switch without stale error toasts', async () => {
    expect(isAbortError(new DOMException('Aborted', 'AbortError'))).toBe(true);
    expect(isAbortError(new Error('network down'))).toBe(false);

    localStorage.setItem(STORAGE_KEYS.backendWsOverride, 'wss://mock-rtx.trycloudflare.com');
    let firstAbortSignalled = false;
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.includes('/runtime-config.json')) {
        return new Response(JSON.stringify({ backend_ws_url: 'wss://mock-rtx.trycloudflare.com' }), { status: 200 });
      }
      if (url.includes('/health')) {
        return new Response(JSON.stringify({ status: 'ok', platform_version: '2.2.0' }), { status: 200 });
      }
      if (url.includes('/api/v1/user/speech-preferences')) {
        return new Response(JSON.stringify({ target_lang: 'hi' }), { status: 200 });
      }
      if (url.includes('/v1/documents/extract')) {
        return await new Promise<Response>((_resolve, reject) => {
          const sig = init?.signal;
          if (sig?.aborted) {
            firstAbortSignalled = true;
            reject(new DOMException('The operation was aborted.', 'AbortError'));
            return;
          }
          sig?.addEventListener(
            'abort',
            () => {
              firstAbortSignalled = true;
              reject(new DOMException('The operation was aborted.', 'AbortError'));
            },
            { once: true },
          );
        });
      }
      if (url.includes('/v1/documents/classify')) {
        return new Response(
          JSON.stringify({
            predicted_type: 'gst_invoice',
            confidence: 0.99,
            reasoning: 'Matched GSTIN tax invoice',
            matched_signals: ['GSTIN'],
            scores: [{ type: 'gst_invoice', confidence: 0.99 }],
          }),
          { status: 200 },
        );
      }
      return new Response('{}', { status: 200 });
    });

    const { unmount } = renderAt('/products/document-ai');
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Extract (Key-Value & JSON)' })).toBeInTheDocument();
    });
    // Wait for initial health probe to transition live badge before clicking
    await waitFor(() => {
      expect(screen.getByText(/Live AI Ready/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: 'Extract (Key-Value & JSON)' }));
    fireEvent.click(screen.getByRole('button', { name: 'Classify' }));

    await waitFor(() => {
      expect(firstAbortSignalled).toBe(true);
      expect(screen.getByTestId('doc-pillar-banner').textContent).toContain('Classified: gst_invoice');
    });
    expect(screen.getByTestId('doc-pillar-banner').textContent).not.toMatch(/failed|aborted/i);

    // Changing language while active on Classify must keep Classification Verdict intact
    fireEvent.change(screen.getByLabelText('Document translation target language'), { target: { value: 'bn' } });
    await waitFor(() => {
      expect((screen.getByTestId('doc-output-editor') as HTMLTextAreaElement).value).toContain('Classification Verdict');
    });

    fetchSpy.mockRestore();
    localStorage.clear();
    unmount();
  });

  it('distinguishes timeouts from user aborts and maps real split/translate contracts cleanly', () => {
    const timeoutErr = new RequestTimeoutError('Request timed out after 95s');
    const httpErr = new HttpStatusError(413, 'File exceeds 15 MB limit');
    expect(isAbortError(timeoutErr)).toBe(false);
    expect(timeoutErr.name).toBe('RequestTimeoutError');
    expect(httpErr.status).toBe(413);

    // Real backend /v1/documents/split returns document_type + reasoning/preview_text
    const splitMapped = mapBackendFieldsToBBox(
      {
        segments: [
          {
            segment_index: 1,
            document_type: 'gst_invoice',
            start_page: 1,
            end_page: 2,
            confidence: 0.96,
            reasoning: 'Matched GSTIN invoice layout',
          },
        ],
      },
      [],
      false,
    );
    expect(splitMapped).toHaveLength(1);
    expect(splitMapped[0].label).toContain('gst_invoice');
    expect(splitMapped[0].value).toContain('Matched GSTIN invoice layout');

    // Real backend /v1/documents/translate-batch uses source_fields when fields is omitted
    const txMapped = mapBackendFieldsToBBox(
      {
        source_fields: { 'Invoice No': 'INV-908', 'Grand Total': 'Rs. 1,420.00' },
      },
      [],
      false,
    );
    expect(txMapped).toHaveLength(2);
    expect(txMapped[0].value).toBe('INV-908');
  });

  it('switches uploaded file from Parse to Split Bundle cleanly without aborting or freezing spinner', async () => {
    let splitCalls = 0;
    let splitAborted = false;
    localStorage.setItem(STORAGE_KEYS.backendWsOverride, 'wss://mock-rtx.trycloudflare.com');
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.includes('/runtime-config.json')) {
        return new Response(JSON.stringify({ backend_ws_url: 'wss://mock-rtx.trycloudflare.com' }), { status: 200 });
      }
      if (url.includes('/health')) {
        return new Response(JSON.stringify({ status: 'ok', platform_version: '2.2.0' }), { status: 200 });
      }
      if (url.includes('/api/v1/user/speech-preferences')) {
        return new Response(JSON.stringify({ target_lang: 'hi' }), { status: 200 });
      }
      if (url.includes('/v1/documents/process')) {
        return new Response(
          JSON.stringify({
            doc_category: 'DIGITAL_DOC',
            markdown: 'Page 1 Tax Invoice',
            translated_markdown: 'Page 1 Tax Invoice',
            redacted_count: 0,
            fields: { Invoice: 'INV-1' },
          }),
          { status: 200 },
        );
      }
      if (url.includes('/v1/documents/split')) {
        splitCalls += 1;
        if (init?.signal?.aborted) splitAborted = true;
        init?.signal?.addEventListener('abort', () => {
          splitAborted = true;
        });
        return new Response(
          JSON.stringify({
            total_pages: 2,
            segment_count: 2,
            segments: [
              { segment_index: 1, document_type: 'GST_INVOICE', start_page: 1, end_page: 1, confidence: 0.99, reasoning: 'Invoice p1' },
              { segment_index: 2, document_type: 'MEDICAL_PRESCRIPTION', start_page: 2, end_page: 2, confidence: 0.95, reasoning: 'Rx p2' },
            ],
          }),
          { status: 200 },
        );
      }
      return new Response('{}', { status: 200 });
    });

    const { container, unmount } = renderAt('/products/document-ai');
    await waitFor(() => {
      expect(screen.getByText(/Live AI Ready/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: 'Parse' }));
    const fileInput = container.querySelector('input[type="file"]') as HTMLInputElement;
    const sampleDoc = new File(['Tax Invoice\nInvoice: INV-1'], 'bundle.txt', { type: 'text/plain' });
    fireEvent.change(fileInput, { target: { files: [sampleDoc] } });

    await waitFor(() => {
      expect(screen.getByTestId('doc-pillar-banner').textContent).toContain('Parsed Layout');
    });

    fireEvent.click(screen.getByRole('button', { name: 'Split Bundle' }));
    await waitFor(() => {
      expect(screen.getByTestId('doc-pillar-banner').textContent).toContain('Split Bundle Complete · 2 segments');
    });
    expect(screen.getByText(/Active File: bundle\.txt/i)).toBeInTheDocument();
    expect(screen.queryByText(/Processing RAM-Only OCR/i)).not.toBeInTheDocument();
    expect(splitCalls).toBe(1);
    expect(splitAborted).toBe(false);

    fetchSpy.mockRestore();
    localStorage.clear();
    unmount();
  });

  it('keeps Use Cases navbar dropdown open on hover+click and prevents Devanagari clipping', () => {
    const { unmount } = renderAt('/');
    const useCasesBtn = screen.getByRole('button', { name: /Use Cases/i });
    fireEvent.mouseEnter(useCasesBtn);
    fireEvent.click(useCasesBtn);
    expect(screen.getByRole('link', { name: /BFSI & Collections/i })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Customer Support & OPD/i })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Explore Partnership/i })).toBeInTheDocument();

    const subtitle = screen.getByText('वाणीसेतु · वाणीसेतुः');
    expect(subtitle.className).toContain('leading-snug');
    unmount();
  });

  it('uses fixed Worker gateway fallback instead of dead api.vaanisetu.quantummindnetwork.com URLs and 11-Tool Smart Frame snippets', async () => {
    const { unmount: unmountDev } = renderAt('/developers');
    await screen.findByText(/Sovereign Own-Model Gateway/i);
    expect(document.body.textContent).not.toContain('api.vaanisetu.quantummindnetwork.com');
    expect(document.body.textContent).toContain('https://vaanisetu-api.hukum-ki-tikki.workers.dev');
    expect(screen.getByRole('button', { name: 'vaanisetu-mcp (11 Tools)' })).toBeInTheDocument();
    expect(document.body.textContent).toContain('vaanisetu_analyze_ar_frame');
    fireEvent.click(screen.getByRole('button', { name: 'Smart AI Frame (AR HUD)' }));
    expect(document.body.textContent).toContain('/api/v1/smart-frame/analyze-frame');
    unmountDev();

    const { unmount: unmountDoc } = renderAt('/products/document-ai');
    fireEvent.click(await screen.findByRole('button', { name: /View API Code/i }));
    expect(document.body.textContent).not.toContain('api.vaanisetu.quantummindnetwork.com');
    expect(document.body.textContent).toContain('https://vaanisetu-api.hukum-ki-tikki.workers.dev');
    unmountDoc();
  });

  it('filters Edge Packs by human language name (Hindi) and exposes Bundles (1) tab + RAM fit', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes('phase3_pack_manifest.json')) {
        return new Response(
          JSON.stringify({
            packs: [
              {
                pack_id: 'asr-hi-int8',
                tier: 'edge',
                role: 'asr',
                languages: ['hi'],
                min_ram_gb: 2,
                size_bytes: 180 * 1024 * 1024,
                sha256: 'abc123',
                license: 'MIT',
                attribution: 'VaaniSetu',
                download_url: 'https://huggingface.co/test/asr-hi.tar',
              },
              {
                pack_id: 'smart_frame_hi_en_bundle',
                tier: 'smart_glass',
                role: 'bundle',
                languages: ['hi', 'en'],
                min_ram_gb: 4,
                size_bytes: 512 * 1024 * 1024,
                sha256: 'def456',
                license: 'MIT',
                attribution: 'Quantum Mind Network',
                download_url: 'https://huggingface.co/test/bundle.tar',
              },
            ],
          }),
          { status: 200 },
        );
      }
      return new Response('{}', { status: 200 });
    });

    const { unmount } = renderAt('/products/edge');
    expect(await screen.findByRole('link', { name: /Download Android APK & iOS IPA · v2\.2\.0/i })).toBeInTheDocument();
    const searchBox = await screen.findByLabelText(/Search edge model packs/i);
    await screen.findByText(/asr-hi-int8/i);
    fireEvent.change(searchBox, { target: { value: 'Hindi' } });
    expect(screen.getAllByText(/asr-hi-int8/i).length).toBeGreaterThanOrEqual(1);

    fireEvent.change(searchBox, { target: { value: '' } });
    fireEvent.click(screen.getByRole('button', { name: /Bundles \(1\)/i }));
    expect(screen.getByText(/smart_frame_hi_en_bundle/i)).toBeInTheDocument();
    expect(screen.getAllByText(/RAM Fit|Exceeds Budget/i).length).toBeGreaterThanOrEqual(1);
    fetchSpy.mockRestore();
    unmount();
  });

  it('defaults Document AI to unredacted & untranslated clean Key-Value/JSON with GPU offline banner', async () => {
    const { unmount } = renderAt('/products/document-ai');
    await screen.findByTestId('doc-pii-pill');

    // Default state: offline banner visible, Mask PII OFF, Translate OFF
    expect(screen.getByTestId('doc-gpu-offline-banner')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Retry GPU Link/i })).toBeInTheDocument();
    expect(screen.getByTestId('doc-structured-extract-card')).toBeInTheDocument();
    expect(screen.getByText(/Unredacted · Full Output/i)).toBeInTheDocument();
    expect(screen.getByTestId('doc-missing-fields-panel')).toBeInTheDocument();

    // Extract hides duplicate legacy 4-card grid & false Masked badge when Mask PII is OFF
    expect(screen.queryByLabelText(/Edit Contact & ID/i)).not.toBeInTheDocument();
    expect(screen.queryByTestId('doc-output-editor')).not.toBeInTheDocument();
    expect(screen.queryByText(/Masked\s*✓/i)).not.toBeInTheDocument();
    expect(screen.getByTestId('doc-clean-plain-text').textContent).toContain('+91-9811044210');

    // Key-Value view renders clean non-duplicated fields
    fireEvent.click(screen.getByRole('button', { name: 'Key-Value' }));
    expect(screen.getByTestId('doc-structured-extract-card').textContent).toContain('+91-9811044210');

    // JSON view toggle displays formatted JSON payload cleanly
    fireEvent.click(screen.getByRole('button', { name: 'JSON' }));
    const jsonPre = screen.getByTestId('doc-extracted-json-pre');
    expect(jsonPre.textContent).toContain('"redacted": false');
    expect(jsonPre.textContent).toContain('+91-9811044210');

    // Toggling Mask PII ON redacts cleanly in Clean Text & JSON, and OFF restores unredacted text
    fireEvent.click(screen.getByRole('button', { name: 'Clean Text' }));
    fireEvent.click(screen.getByTestId('doc-pii-pill'));
    expect(screen.getByTestId('doc-clean-plain-text').textContent).toContain('[REDACTED_PHONE]');
    fireEvent.click(screen.getByTestId('doc-pii-pill'));

    // Switching to Parse keeps un-translated source text when Translate is OFF, and translates when ON
    fireEvent.click(screen.getByRole('button', { name: 'Parse' }));
    expect(screen.getByText('Parsed Original Text')).toBeInTheDocument();
    expect(screen.getByTestId('doc-output-editor')).toBeInTheDocument();
    fireEvent.click(screen.getByTestId('doc-translate-pill'));
    expect(screen.getByText(/Translated Output/i)).toBeInTheDocument();
    unmount();
  });

  it('displays live clean PAN extracted_data, missing_fields, low_dpi_note, and dropped garbage badge on upload', async () => {
    localStorage.setItem(STORAGE_KEYS.backendWsOverride, 'wss://mock-rtx.trycloudflare.com');
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes('/runtime-config.json')) {
        return new Response(JSON.stringify({ backend_ws_url: 'wss://mock-rtx.trycloudflare.com' }), { status: 200 });
      }
      if (url.includes('/health')) {
        return new Response(JSON.stringify({ status: 'ok', platform_version: '2.2.0' }), { status: 200 });
      }
      if (url.includes('/api/v1/user/speech-preferences')) {
        return new Response(JSON.stringify({ target_lang: 'hi' }), { status: 200 });
      }
      if (url.includes('/v1/documents/extract')) {
        return new Response(
          JSON.stringify({
            doc_category: 'ID_PAN',
            template_id: 'pan_card',
            fields_found: 4,
            fields_total: 6,
            extracted_data: {
              document_type: 'e-PAN Card',
              pan_number: 'GKEPD5429N',
              holder_name: 'SURUCHI DAS',
              date_of_birth: '01/02/1960',
            },
            missing_fields: ['father_name', 'issuing_authority'],
            dropped_garbage_count: 6,
            low_dpi_note: 'Low-resolution/DPI input (300x190px, ~30 DPI) enhanced 4.3x.',
            markdown: 'GKEPD5429N\nSURUCHI DAS\n01/02/1960',
          }),
          { status: 200 },
        );
      }
      return new Response('{}', { status: 200 });
    });

    const { container, unmount } = renderAt('/products/document-ai');
    await waitFor(() => {
      expect(screen.getByText(/Live AI Ready/i)).toBeInTheDocument();
    });
    expect(screen.queryByTestId('doc-gpu-offline-banner')).not.toBeInTheDocument();

    const fileInput = container.querySelector('input[type="file"]') as HTMLInputElement;
    const samplePan = new File([new Uint8Array([137, 80, 78, 71])], 'pan_30dpi.png', { type: 'image/png' });
    fireEvent.change(fileInput, { target: { files: [samplePan] } });

    await waitFor(() => {
      expect(screen.getByTestId('doc-low-dpi-banner').textContent).toContain('30 DPI');
    });
    const card = screen.getByTestId('doc-structured-extract-card');
    expect(card.textContent).toContain('GKEPD5429N');
    expect(card.textContent).toContain('SURUCHI DAS');
    expect(card.textContent).toContain('6 noise tokens removed');
    expect(card.textContent).not.toContain('fAHTOT');

    const missingPanel = screen.getByTestId('doc-missing-fields-panel');
    expect(missingPanel.textContent).toContain('Father Name (Not Found)');
    expect(missingPanel.textContent).toContain('Issuing Authority (Not Found)');

    fetchSpy.mockRestore();
    localStorage.clear();
    unmount();
  });

  it('hides redundant legacy boxes on uploaded PAN Extract, supports Clean Text & Auto-Crop Retry', async () => {
    localStorage.setItem(STORAGE_KEYS.backendWsOverride, 'wss://mock-rtx.trycloudflare.com');
    let extractCall = 0;
    let sawForceAutoCrop = '';
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.includes('/runtime-config.json')) {
        return new Response(JSON.stringify({ backend_ws_url: 'wss://mock-rtx.trycloudflare.com' }), { status: 200 });
      }
      if (url.includes('/health')) {
        return new Response(JSON.stringify({ status: 'ok', platform_version: '2.2.0' }), { status: 200 });
      }
      if (url.includes('/api/v1/user/speech-preferences')) {
        return new Response(JSON.stringify({ target_lang: 'hi' }), { status: 200 });
      }
      if (url.includes('/v1/documents/extract')) {
        extractCall += 1;
        if (init?.body instanceof FormData) {
          sawForceAutoCrop = String(init.body.get('force_auto_crop') || '');
        }
        return new Response(
          JSON.stringify(
            extractCall === 1
              ? {
                  doc_category: 'ID_PAN',
                  template_id: 'pan_card',
                  fields_found: 4,
                  fields_total: 5,
                  extracted_data: {
                    document_type: 'PAN Card',
                    pan_number: 'GKEPD5429N',
                    holder_name: 'SURUCHI DAS',
                    date_of_birth: '01/02/1960',
                  },
                  missing_fields: ['father_name'],
                  missing_details: [
                    {
                      field: 'father_name',
                      label: 'Father Name',
                      reason: "Father's Name could not be read reliably (label echoed or blurred). Try cropping closer to the card.",
                    },
                  ],
                  clean_plain_text:
                    'Document Category: ID PAN\nDocument Type: PAN Card\nPan Number: GKEPD5429N\nHolder Name: SURUCHI DAS\nDate Of Birth: 01/02/1960\nMissing Information: Father Name',
                  dropped_garbage_count: 3,
                  low_dpi_note: 'Auto-cropped document card cleanly (1240x2772 -> 1160x740).',
                  field_details: [
                    { name: 'pan_number', value: 'GKEPD5429N', found: true },
                    { name: 'fathers_name', value: null, found: false },
                  ],
                  markdown: 'GKEPD5429N\nSURUCHI DAS\n01/02/1960',
                }
              : {
                  doc_category: 'ID_PAN',
                  template_id: 'pan_card',
                  fields_found: 5,
                  fields_total: 5,
                  extracted_data: {
                    document_type: 'PAN Card',
                    pan_number: 'GKEPD5429N',
                    holder_name: 'SURUCHI DAS',
                    father_name: 'NANPI DAS',
                    date_of_birth: '01/02/1960',
                  },
                  missing_fields: [],
                  missing_details: [],
                  clean_plain_text:
                    'Document Category: ID PAN\nDocument Type: PAN Card\nPan Number: GKEPD5429N\nHolder Name: SURUCHI DAS\nFather Name: NANPI DAS\nDate Of Birth: 01/02/1960',
                  dropped_garbage_count: 2,
                  markdown: 'GKEPD5429N\nSURUCHI DAS\nNANPI DAS\n01/02/1960',
                },
          ),
          { status: 200 },
        );
      }
      return new Response('{}', { status: 200 });
    });

    const { container, unmount } = renderAt('/products/document-ai');
    await waitFor(() => {
      expect(screen.getByText(/Live AI Ready/i)).toBeInTheDocument();
    });

    const fileInput = container.querySelector('input[type="file"]') as HTMLInputElement;
    const phoneShot = new File([new Uint8Array([137, 80, 78, 71])], 'Screenshot_pan.png', { type: 'image/png' });
    fireEvent.change(fileInput, { target: { files: [phoneShot] } });

    await waitFor(() => {
      expect(screen.getByTestId('doc-structured-extract-card').textContent).toContain('SURUCHI DAS');
    });

    // Redundant legacy boxes & raw markdown source textarea MUST NOT render on uploaded Extract
    expect(screen.queryByTestId('doc-output-editor')).not.toBeInTheDocument();
    expect(screen.queryByText(/EXTRACTED RAW MARKDOWN/i)).not.toBeInTheDocument();
    expect(document.body.textContent).not.toContain('###');
    expect(document.body.textContent).not.toContain('**');
    expect(document.body.textContent).not.toContain('Father Name: Father');

    // Verify Clean Text is shown BY DEFAULT on upload & category pill auto-selects "Aadhaar / PAN KYC"
    const panPill = screen.getByRole('button', { name: 'Aadhaar / PAN KYC' });
    const opdPill = screen.getByRole('button', { name: 'OPD Prescription' });
    expect(panPill).toHaveAttribute('aria-pressed', 'true');
    expect(opdPill).toHaveAttribute('aria-pressed', 'false');

    const cleanBtn = screen.getByRole('button', { name: 'Clean Text' });
    expect(cleanBtn).toHaveAttribute('aria-pressed', 'true');
    const cleanPre = screen.getByTestId('doc-clean-plain-text');
    expect(cleanPre.textContent).toContain('Holder Name: SURUCHI DAS');
    expect(cleanPre.textContent).not.toContain('###');
    expect(cleanPre.textContent).not.toContain('**');

    // Verify manual toggle between Key-Value, JSON, plus both Copy Text and Copy JSON buttons
    expect(screen.getByTestId('doc-copy-text-btn')).toHaveTextContent('Copy Text');
    expect(screen.getByTestId('doc-copy-json-btn')).toHaveTextContent('Copy JSON');
    fireEvent.click(screen.getByRole('button', { name: 'Key-Value' }));
    expect(screen.getByTestId('doc-structured-extract-card').textContent).toContain('GKEPD5429N');
    fireEvent.click(screen.getByRole('button', { name: 'JSON' }));
    expect(screen.getByTestId('doc-extracted-json-pre').textContent).toContain('"document_type": "ID_PAN"');
    fireEvent.click(screen.getByRole('button', { name: 'Clean Text' }));

    // Verify missing_details panel
    expect(screen.getByTestId('doc-missing-fields-panel').textContent).toContain(
      "Father's Name could not be read reliably",
    );

    // Trigger Auto-Crop & Retry and verify force_auto_crop & NANPI DAS update
    fireEvent.click(screen.getByRole('button', { name: /Auto-Crop & Retry/i }));
    await waitFor(() => {
      expect(screen.getByTestId('doc-structured-extract-card').textContent).toContain('NANPI DAS');
    });
    expect(sawForceAutoCrop).toBe('true');

    // Verify deterministic 1-to-1 auto-selection for all 12 workflow categories
    for (const tplName of TEMPLATES_12) {
      const sample = DOC_SAMPLES[tplName];
      const detected = resolveUiCategoryForDocument({
        predicted_type: sample.classification.predictedType,
        template_id: sample.templateId,
        raw_text: sample.unredactedRaw,
      });
      expect(detected).toBe(tplName);
    }

    fetchSpy.mockRestore();
    localStorage.clear();
    unmount();
  });

  it('hydrates dynamic categories, persists new Driving License pill & swaps preview to cropped_preview_b64', async () => {
    localStorage.setItem(STORAGE_KEYS.backendWsOverride, 'wss://mock-rtx.trycloudflare.com');
    const croppedUri = 'data:image/jpeg;base64,/9j/4AAQSkZJRgABAQAAAQABAAD/';
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes('/runtime-config.json')) {
        return new Response(JSON.stringify({ backend_ws_url: 'wss://mock-rtx.trycloudflare.com' }), { status: 200 });
      }
      if (url.includes('/health')) {
        return new Response(JSON.stringify({ status: 'ok', platform_version: '2.2.0' }), { status: 200 });
      }
      if (url.includes('/api/v1/user/speech-preferences')) {
        return new Response(JSON.stringify({ target_lang: 'hi' }), { status: 200 });
      }
      if (url.includes('/v1/documents/categories')) {
        return new Response(
          JSON.stringify({
            categories: TEMPLATES_12.map((label) => ({
              slug: label.toLowerCase().replace(/[^a-z0-9]+/g, '_'),
              label,
              is_builtin: true,
              usage_count: 0,
            })),
          }),
          { status: 200 },
        );
      }
      if (url.includes('/v1/documents/extract')) {
        return new Response(
          JSON.stringify({
            doc_category: 'ID_PASSPORT_DL',
            template_id: 'passport_dl',
            resolved_category: {
              slug: 'driving_license',
              label: 'Driving License',
              is_builtin: false,
              is_newly_created: true,
              usage_count: 1,
            },
            cropped_preview_b64: croppedUri,
            extracted_data: {
              document_type: 'Driving License',
              dl_number: 'UP7820180045123',
              holder_name: 'ANKIT SRIVASTAVA',
              father_name: 'RAJESH SRIVASTAVA',
              date_of_birth: '04/10/1985',
            },
            missing_fields: ['valid_till'],
            clean_plain_text:
              'Document Category: Driving License\nDocument Type: Driving License\nDl Number: UP7820180045123\nHolder Name: ANKIT SRIVASTAVA\nFather Name: RAJESH SRIVASTAVA\nDate Of Birth: 04/10/1985\nMissing Information: Valid Till',
            markdown: 'ANKIT SRIVASTAVA',
          }),
          { status: 200 },
        );
      }
      return new Response('{}', { status: 200 });
    });

    const { container, unmount } = renderAt('/products/document-ai');
    await waitFor(() => {
      expect(screen.getByText(/Live AI Ready/i)).toBeInTheDocument();
    });

    const catBar = screen.getByTestId('doc-dynamic-category-bar');
    expect(catBar).toBeInTheDocument();

    const fileInput = container.querySelector('input[type="file"]') as HTMLInputElement;
    const dlFile = new File([new Uint8Array([137, 80, 78, 71])], 'dl_phone.png', { type: 'image/png' });
    fireEvent.change(fileInput, { target: { files: [dlFile] } });

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /Driving License/i })).toBeInTheDocument();
    });
    const dlPill = screen.getByRole('button', { name: /Driving License/i });
    expect(dlPill).toHaveAttribute('aria-pressed', 'true');
    expect(dlPill.textContent).toContain('New · Saved');
    expect(screen.getByTestId('doc-clean-plain-text').textContent).toContain('ANKIT SRIVASTAVA');

    const previewImg = container.querySelector('img[alt*="Preview of dl_phone.png"]') as HTMLImageElement;
    expect(previewImg).toBeTruthy();
    expect(previewImg.getAttribute('src')).toBe(croppedUri);

    fetchSpy.mockRestore();
    localStorage.clear();
    unmount();
  });

  it('renders non-hospital Logistics Dispatch graph nodes and allows dynamic domain selection on Voice Agents', async () => {
    let sentDomain = '';
    localStorage.setItem(STORAGE_KEYS.backendWsOverride, 'wss://mock-rtx.trycloudflare.com');
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.includes('/runtime-config.json')) {
        return new Response(JSON.stringify({ backend_ws_url: 'wss://mock-rtx.trycloudflare.com' }), { status: 200 });
      }
      if (url.includes('/health')) {
        return new Response(JSON.stringify({ status: 'ok', platform_version: '2.2.0' }), { status: 200 });
      }
      if (url.includes('/api/v1/agents/auto-build')) {
        const body = JSON.parse(String(init?.body || '{}')) as { domain?: string };
        sentDomain = body.domain || '';
        return new Response(
          JSON.stringify({
            agent: {
              agent_id: 'agent_util_1',
              name: 'Billing Desk',
              domain: sentDomain || 'utility',
              default_language: 'en',
              published_version: 1,
              draft_version: 1,
              is_template: false,
              graph: {
                entry_node_id: 'disc',
                nodes: [
                  { node_id: 'disc', kind: 'disclosure', label: 'Billing AI Disclosure', disclosure_text: 'Recorded.' },
                  { node_id: 'end', kind: 'end', label: 'Close Ticket', prompt_template: 'Thank you.' },
                ],
              },
            },
          }),
          { status: 200 },
        );
      }
      if (url.endsWith('/api/v1/agents')) {
        return new Response(
          JSON.stringify({
            count: 2,
            agents: [
              {
                agent_id: 'agent_hospital_opd',
                name: 'Hospital OPD',
                domain: 'medical',
                default_language: 'hi',
                published_version: 1,
                draft_version: 1,
                is_template: true,
                graph: {
                  entry_node_id: 'disclosure',
                  nodes: [
                    { node_id: 'disclosure', kind: 'disclosure', label: 'AI Disclosure' },
                    { node_id: 'slot_tool', kind: 'tool', label: 'Hospital OPD Lookup' },
                  ],
                },
              },
              {
                agent_id: 'agent_logistics_cod',
                name: 'Logistics Dispatch',
                domain: 'travel',
                default_language: 'ta',
                published_version: 1,
                draft_version: 1,
                is_template: true,
                graph: {
                  entry_node_id: 'disclosure',
                  nodes: [
                    { node_id: 'disclosure', kind: 'disclosure', label: 'COD AI Disclosure' },
                    { node_id: 'address', kind: 'collect', label: 'Address Confirmation' },
                  ],
                },
              },
            ],
          }),
          { status: 200 },
        );
      }
      return new Response('{}', { status: 200 });
    });

    const { unmount } = renderAt('/products/voice-agents');
    await waitFor(() => {
      expect(screen.getByText(/Live AI Ready/i)).toBeInTheDocument();
    });

    await screen.findByText(/Logistics Dispatch/i);
    fireEvent.click(screen.getByRole('button', { name: /Logistics Dispatch/i }));
    await waitFor(() => {
      expect(screen.getByText(/Address Confirmation/i)).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole('button', { name: /Address Confirmation/i }));
    expect(screen.getByTestId('agent-node-inspector')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /1\. Create Agent/i }));
    const domainSelect = screen.getByLabelText(/Agent Domain/i) as HTMLSelectElement;
    fireEvent.change(domainSelect, { target: { value: 'banking' } });
    fireEvent.click(screen.getByRole('button', { name: /Auto-Build Agent/i }));
    await waitFor(() => {
      expect(sentDomain).toBe('banking');
    });

    fetchSpy.mockRestore();
    localStorage.clear();
    unmount();
  });

  it('hydrates Content Studio voices from backend and guards DPDP consent when unchecked', async () => {
    let voicesCalls = 0;
    localStorage.setItem(STORAGE_KEYS.backendWsOverride, 'wss://mock-rtx.trycloudflare.com');
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes('/runtime-config.json')) {
        return new Response(JSON.stringify({ backend_ws_url: 'wss://mock-rtx.trycloudflare.com' }), { status: 200 });
      }
      if (url.includes('/health')) {
        return new Response(JSON.stringify({ status: 'ok', platform_version: '2.2.0' }), { status: 200 });
      }
      if (url.includes('/api/v1/studio/voices')) {
        voicesCalls += 1;
        return new Response(
          JSON.stringify({
            personas: [
              { id: 'charvi', name: 'Charvi', gender: 'female', style: 'Warm Neural Conversational' },
              { id: 'arjun', name: 'Arjun', gender: 'male', style: 'Calm Clinical & Support' },
            ],
            tones: ['neutral', 'polite', 'casual'],
          }),
          { status: 200 },
        );
      }
      return new Response('{}', { status: 200 });
    });

    const { unmount } = renderAt('/products/content-studio');
    await waitFor(() => {
      expect(voicesCalls).toBeGreaterThanOrEqual(1);
    });
    expect(await screen.findByRole('button', { name: /Charvi · Warm Neural Conversational/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Arjun · Calm Clinical & Support/i })).toBeInTheDocument();

    const consentCheckbox = screen.getByLabelText(/Explicit DPDP speaker consent verified/i);
    fireEvent.click(consentCheckbox);
    expect(screen.getByText(/Check DPDP consent above before uploading/i)).toBeInTheDocument();

    fetchSpy.mockRestore();
    localStorage.clear();
    unmount();
  });

  it('normalizes backend provider_id/display_name telephony carriers in Voice Agents Campaigns tab', async () => {
    localStorage.setItem(STORAGE_KEYS.backendWsOverride, 'wss://mock-rtx.trycloudflare.com');
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes('/runtime-config.json')) {
        return new Response(JSON.stringify({ backend_ws_url: 'wss://mock-rtx.trycloudflare.com' }), { status: 200 });
      }
      if (url.includes('/health')) {
        return new Response(JSON.stringify({ status: 'ok', platform_version: '2.2.0' }), { status: 200 });
      }
      if (url.endsWith('/api/v1/agents')) {
        return new Response(JSON.stringify({ count: 0, agents: [] }), { status: 200 });
      }
      if (url.includes('/api/v1/telephony/providers')) {
        return new Response(
          JSON.stringify({
            count: 2,
            providers: [
              { provider_id: 'browser_webrtc', display_name: 'Browser Web Call (Zero-Cost WebSocket/WebRTC)', mode: 'live' },
              { provider_id: 'exotel', display_name: 'Exotel India PSTN Bridge', mode: 'sandbox_dry_run' },
            ],
          }),
          { status: 200 },
        );
      }
      return new Response('{}', { status: 200 });
    });

    const { unmount } = renderAt('/products/voice-agents');
    await waitFor(() => {
      expect(screen.getByText(/Live AI Ready/i)).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole('button', { name: /3\. Test Call & Campaigns/i }));
    expect(await screen.findByRole('button', { name: /Exotel India PSTN Bridge/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Browser Web Call/i })).toBeInTheDocument();

    fetchSpy.mockRestore();
    localStorage.clear();
    unmount();
  });

  it('redirects legacy /edge.html and /developers.html semantic routes cleanly', async () => {
    const { unmount: u1 } = renderAt('/edge.html');
    expect(await screen.findByText(/17 SHA-256 Verified Offline Packs/i)).toBeInTheDocument();
    u1();

    const { unmount: u2 } = renderAt('/developers.html');
    expect(await screen.findByText(/Sovereign Own-Model Gateway/i)).toBeInTheDocument();
    u2();
  });

  it('renders QR Bridge Room panel, ?room= invite prefill, single-source origin & deterministic QR SVG', async () => {
    expect(DEFAULT_PUBLIC_API_HTTP).toBe('https://vaanisetu-api.hukum-ki-tikki.workers.dev');
    expect(DEFAULT_PUBLIC_API_WS).toBe('wss://vaanisetu-api.hukum-ki-tikki.workers.dev');

    const invite = 'https://vaanisetu.pages.dev/products/speech-to-speech?room=VS-OPD4';
    const matrix = buildQrMatrix(invite);
    expect(matrix.length).toBeGreaterThanOrEqual(29);
    // Verify top-left 7x7 finder pattern dark ring corners
    expect(matrix[0][0]).toBe(1);
    expect(matrix[0][6]).toBe(1);
    expect(matrix[6][0]).toBe(1);
    expect(matrix[6][6]).toBe(1);
    expect(matrix[3][3]).toBe(1);
    const svgData = buildQrSvgPath(invite);
    expect(svgData.pathData.startsWith('M')).toBe(true);

    const { unmount } = renderAt('/products/speech-to-speech?room=VS-RM29');
    expect(await screen.findByTestId('bridge-rooms-panel')).toBeInTheDocument();
    expect((screen.getByLabelText(/Join room code/i) as HTMLInputElement).value).toBe('VS-RM29');

    fireEvent.click(screen.getByTestId('bridge-create-btn'));
    expect(await screen.findByTestId('bridge-qr-svg')).toBeInTheDocument();
    expect(screen.getByText(/Room Code: VS-OPD4/i)).toBeInTheDocument();
    unmount();
  });

  it('renders 3D Smart Eyeglasses Frame across 3 pillars, toggles Flat/3D View & localizes Hindi outputs', async () => {
    const { unmount: uRedirect } = renderAt('/smart-glass.html');
    expect(await screen.findByText(/Q-Translate AI™ · Q-Vision AI™ · Q-AR Nexus™/i)).toBeInTheDocument();
    uRedirect();

    const { unmount: uDeepLink } = renderAt('/products/smart-frame?pillar=q-vision');
    expect(await screen.findByTestId('qvision-pillar-panel')).toBeInTheDocument();
    expect(screen.getByTestId('smart-glasses-3d-frame')).toBeInTheDocument();
    uDeepLink();

    const { unmount } = renderAt('/products/smart-frame');
    expect(await screen.findByTestId('qtranslate-pillar-panel')).toBeInTheDocument();
    expect(screen.getByTestId('smart-glasses-3d-frame')).toBeInTheDocument();
    expect(screen.getByTestId('qtranslate-play-voice-btn')).toBeInTheDocument();
    expect(document.body.textContent).not.toContain('))');
    expect(screen.getByTestId('pillar-tab-q-translate')).toBeInTheDocument();
    expect(screen.getByTestId('pillar-tab-q-vision')).toBeInTheDocument();
    expect(screen.getByTestId('pillar-tab-q-ar-nexus')).toBeInTheDocument();

    // Verify 1-tap toggle between Flat View & 3D Glasses View
    const toggleGlassesBtn = screen.getByTestId('toggle-glasses-frame-btn');
    expect(toggleGlassesBtn.textContent).toContain('Flat View');
    fireEvent.click(toggleGlassesBtn);
    expect(screen.getByTestId('toggle-glasses-frame-btn').textContent).toContain('3D Glasses View');
    fireEvent.click(screen.getByTestId('toggle-glasses-frame-btn'));
    expect(screen.getByTestId('toggle-glasses-frame-btn').textContent).toContain('Flat View');

    // Progressive disclosure hides Pro telemetry by default
    expect(screen.queryByTestId('ar-cog-sync-log')).not.toBeInTheDocument();

    // Switch to Hindi (हिन्दी) and prove ZERO English-only grounding leak across Q-Vision & Q-AR Nexus
    const langSelect = screen.getByLabelText('Smart Frame target language') as HTMLSelectElement;
    fireEvent.change(langSelect, { target: { value: 'hi' } });
    expect(screen.getByTestId('smart-glasses-3d-frame').textContent).toContain('तीन दिनों तक भोजन के बाद');

    // Pillar 2 (Q-Vision AI™): 3D visor + non-truncated pills + Hindi Contextual Grounding
    fireEvent.click(screen.getByTestId('pillar-tab-q-vision'));
    expect(await screen.findByTestId('qvision-pillar-panel')).toBeInTheDocument();
    expect(screen.getByTestId('smart-glasses-3d-frame')).toBeInTheDocument();
    expect(screen.getByTestId('qvision-contextual-insight').textContent).toContain('Contextual Grounding');
    expect(screen.getByTestId('qvision-contextual-insight').textContent).toContain('सुरक्षा सारांश');
    expect(screen.getByRole('button', { name: 'Hospital OPD' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'GST Logistics' })).toBeInTheDocument();
    fireEvent.click(screen.getByTestId('qvision-scan-btn'));

    // Pillar 3 (Q-AR Nexus™): 3D visor + Hindi seeded & chip GROUNDED answers + scenario-dynamic quick chips
    fireEvent.click(screen.getByTestId('pillar-tab-q-ar-nexus'));
    expect(await screen.findByTestId('ar-optical-viewfinder')).toBeInTheDocument();
    expect(screen.getByTestId('smart-glasses-3d-frame')).toBeInTheDocument();
    expect(screen.queryByTestId('ar-cog-sync-log')).not.toBeInTheDocument();
    expect(screen.getByTestId('smart-frame-quick-chips').textContent).toContain('Is 4.8 BAR normal?');
    expect(screen.getByTestId('smart-frame-mesh-answer').textContent).toContain('सुरक्षा सारांश');
    expect(screen.getByTestId('smart-frame-city-presets').textContent).toContain('Kanpur');
    expect(document.body.textContent).not.toContain('`VS-XXXX`');
    expect(document.body.textContent).not.toContain('English (India) (English)');

    fireEvent.change(langSelect, { target: { value: 'en' } });
    expect(screen.getByText(/Step 1B · Output Language · English \(India\)/i)).toBeInTheDocument();
    expect(screen.getByTestId('smart-frame-mesh-answer').textContent).toContain('415V lockout');
    const hudText = screen.getByTestId('ar-optical-viewfinder').textContent ?? '';
    expect(hudText).toContain('Hindi · Auto-LID');
    expect(hudText).toContain('मेन ब्रेकर बंद कर दिया गया है');
    expect(hudText).toContain('Main breaker isolated; wait thirty seconds before resetting relay B2.');
    expect(hudText).toContain('Q-TRANSLATE AI™ LIVE SUBTITLES · ENGLISH (INDIA)');

    // Revealing Pro / Dev Telemetry mounts AR_COG_SYNC_LOG
    fireEvent.click(screen.getByTestId('smart-frame-dev-toggle'));
    expect(await screen.findByTestId('ar-cog-sync-log')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Hospital OPD' }));
    expect(screen.getByTestId('smart-frame-quick-chips').textContent).toContain('Read dosage & expiry');
    expect(screen.getByTestId('smart-frame-quick-chips').textContent).toContain('Any allergy risk?');
    expect(screen.getByTestId('smart-frame-quick-chips').textContent).not.toContain('Is 4.8 BAR normal?');
    fireEvent.click(screen.getByTestId('smart-frame-scan-btn'));
    await waitFor(() => {
      expect(screen.getByTestId('ar-cog-sync-log').textContent).toContain('POV simulation locked');
    });

    fireEvent.click(screen.getByTestId('smart-frame-mesh-ask-btn'));
    expect(await screen.findByTestId('smart-frame-mesh-answer')).toBeInTheDocument();
    expect(screen.getByTestId('smart-frame-voice-toggle').className).toContain('whitespace-nowrap');
    expect(screen.getByTestId('smart-frame-mesh-answer').textContent).toContain('0 B DISK');
    expect(screen.getByTestId('smart-frame-mesh-answer').innerHTML).toContain('whitespace-nowrap');
    unmount();
  });

  it('renders interactive 5-stage progress bar with SSE stage updates, Cancel abort & filters General Document', async () => {
    localStorage.setItem(STORAGE_KEYS.backendWsOverride, 'wss://mock-rtx.trycloudflare.com');
    let extractAbortObserved = false;
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
      const url = String(input);
      if (url.includes('/runtime-config.json')) {
        return Promise.resolve(
          new Response(JSON.stringify({ backend_ws_url: 'wss://mock-rtx.trycloudflare.com' }), {
            status: 200,
          }),
        );
      }
      if (url.includes('/health')) {
        return Promise.resolve(
          new Response(JSON.stringify({ status: 'ok', platform_version: '2.2.0' }), { status: 200 }),
        );
      }
      if (url.includes('/api/v1/user/speech-preferences')) {
        return Promise.resolve(new Response(JSON.stringify({ target_lang: 'hi' }), { status: 200 }));
      }
      if (url.includes('/v1/documents/categories')) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              categories: [
                ...TEMPLATES_12.map((label) => ({
                  slug: label.toLowerCase().replace(/[^a-z0-9]+/g, '_'),
                  label,
                  is_builtin: true,
                  usage_count: 0,
                })),
                {
                  slug: 'general_document',
                  label: 'General Document',
                  is_builtin: false,
                  usage_count: 2,
                },
              ],
            }),
            { status: 200 },
          ),
        );
      }
      if (url.includes('/v1/documents/extract')) {
        return new Promise<Response>((_resolve, reject) => {
          init?.signal?.addEventListener(
            'abort',
            () => {
              extractAbortObserved = true;
              reject(new DOMException('Aborted', 'AbortError'));
            },
            { once: true },
          );
        });
      }
      if (url.includes('/v1/documents/process-stream')) {
        const ssePayload = [
          'event: stage\ndata: {"stage":"uploading","percent":16,"message":"Validated image in RAM"}\n\n',
          'event: stage\ndata: {"stage":"vlm_verify","percent":88,"message":"Running Vaani-Vision™ Pro consensus"}\n\n',
          'event: complete\ndata: {"doc_category":"ID_PAN","extracted_data":{"document_type":"e-PAN Card","pan_number":"GKEPD5429N","holder_name":"SURUCHI DAS","father_name":"NANPI DAS","date_of_birth":"01/02/1960"},"missing_fields":[],"clean_plain_text":"Holder Name: SURUCHI DAS\\nFather Name: NANPI DAS","markdown":"SURUCHI DAS"}\n\n',
        ].join('');
        const enc = new TextEncoder().encode(ssePayload);
        let sent = false;
        const stream = new ReadableStream<Uint8Array>({
          pull(controller) {
            if (!sent) {
              sent = true;
              controller.enqueue(enc);
            } else {
              controller.close();
            }
          },
        });
        return Promise.resolve(
          new Response(stream, {
            status: 200,
            headers: { 'Content-Type': 'text/event-stream' },
          }),
        );
      }
      return Promise.resolve(new Response('{}', { status: 200 }));
    });

    const { container, unmount } = renderAt('/products/document-ai');
    await waitFor(() => {
      expect(screen.getByText(/Live AI Ready/i)).toBeInTheDocument();
    });

    // General Document fallback must never pollute the dynamic category bar
    expect(screen.queryByRole('button', { name: /General Document/i })).not.toBeInTheDocument();

    const fileInput = container.querySelector('input[type="file"]') as HTMLInputElement;
    const phoneShot = new File([new Uint8Array([137, 80, 78, 71])], '1000533904.png', {
      type: 'image/png',
    });
    fireEvent.change(fileInput, { target: { files: [phoneShot] } });

    // Interactive 5-stage progress bar mounts with percentage, stages, and working Cancel button
    const bar = await screen.findByTestId('doc-interactive-progress-bar');
    expect(bar).toBeInTheDocument();
    expect(bar.textContent).toContain('1000533904.png');
    expect(bar.textContent).toContain('Upload & Validate');
    expect(bar.textContent).toContain('Auto-Crop & DPI Enhance');
    expect(bar.textContent).toContain('GPU OCR & Anchors');
    expect(bar.textContent).toContain('VLM Smart Verify');
    expect(bar.textContent).toContain('Clean Output Ready');

    fireEvent.click(screen.getByTestId('doc-progress-cancel-btn'));
    await waitFor(() => {
      expect(screen.queryByTestId('doc-interactive-progress-bar')).not.toBeInTheDocument();
    });
    expect(extractAbortObserved).toBe(true);
    expect(screen.getByText(/Extraction cancelled cleanly/i)).toBeInTheDocument();

    // Switching to Parse uses /v1/documents/process-stream SSE stages and reaches 100% completed cleanly
    fireEvent.click(screen.getByRole('button', { name: 'Parse' }));
    await waitFor(() => {
      const doneBar = screen.getByTestId('doc-interactive-progress-bar');
      expect(doneBar.getAttribute('data-stage')).toBe('completed');
      expect(doneBar.getAttribute('aria-valuenow')).toBe('100');
    });
    expect(screen.getByTestId('doc-progress-percent').textContent).toBe('100%');
    fireEvent.click(screen.getByTestId('doc-progress-dismiss-btn'));
    await waitFor(() => {
      expect(screen.queryByTestId('doc-interactive-progress-bar')).not.toBeInTheDocument();
    });
    expect((screen.getByTestId('doc-output-editor') as HTMLTextAreaElement).value).toContain(
      'SURUCHI DAS',
    );

    fetchSpy.mockRestore();
    localStorage.clear();
    unmount();
  });

  it('discards cold TLS RTT handshake probe #1 and measures warm HTTP/2 RTT + Server-Timing', async () => {
    expect(parseServerTimingMs('app;dur=0.42')).toBe(0.42);
    expect(parseServerTimingMs(null)).toBeNull();

    let callIdx = 0;
    const perfTimes = [0, 1261, 1300, 1368, 1400, 1458];
    let pIdx = 0;
    const perfSpy = vi.spyOn(performance, 'now').mockImplementation(() => {
      const val = perfTimes[pIdx] ?? 1500;
      pIdx += 1;
      return val;
    });
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async () => {
      callIdx += 1;
      return new Response(JSON.stringify({ status: 'ok', platform_version: '2.7.0', warm_ready: true }), {
        status: 200,
        headers: { 'Server-Timing': 'app;dur=0.35' },
      });
    });

    const warmRes = await measureWarmHealthRtt('https://vaanisetu-api.hukum-ki-tikki.workers.dev');
    expect(callIdx).toBe(3);
    expect(warmRes.ok).toBe(true);
    expect(warmRes.coldRttMs).toBe(1261);
    expect(warmRes.warmSamplesMs).toEqual([68, 58]);
    expect(warmRes.rttMs).toBe(58);
    expect(warmRes.serverTimingMs).toBe(0.35);
    expect(warmRes.warmReady).toBe(true);

    fetchSpy.mockRestore();
    perfSpy.mockRestore();
  });

  it('renders completed 100% progress bar with stage inspector, compact toggle, and dismiss button', () => {
    const onDismiss = vi.fn();
    const { unmount } = render(
      <DocProcessingProgressBar
        active={false}
        completed
        runKey={7}
        fileName="1000533904.jpg"
        stage="completed"
        elapsedMs={2400}
        stageTimings={{ ocr: 800, vlm_verify: 1400 }}
        onDismiss={onDismiss}
      />,
    );

    const bar = screen.getByTestId('doc-interactive-progress-bar');
    expect(bar.getAttribute('aria-valuenow')).toBe('100');
    expect(screen.getByTestId('doc-progress-percent').textContent).toBe('100%');
    expect(screen.getByTestId('doc-progress-stage-vlm_verify').getAttribute('data-stage-state')).toBe('done');

    fireEvent.click(screen.getByTestId('doc-progress-stage-vlm_verify'));
    expect(screen.getByTestId('doc-progress-stage-inspector').textContent).toContain('Vaani-Vision™ Pro');

    fireEvent.click(screen.getByTestId('doc-progress-compact-toggle'));
    expect(screen.queryByTestId('doc-progress-stage-vlm_verify')).not.toBeInTheDocument();
    fireEvent.click(screen.getByTestId('doc-progress-compact-toggle'));
    expect(screen.getByTestId('doc-progress-stage-vlm_verify')).toBeInTheDocument();

    fireEvent.click(screen.getByTestId('doc-progress-dismiss-btn'));
    expect(onDismiss).toHaveBeenCalledTimes(1);
    unmount();
  });

  it('Q-Vision AI defaults to English ON + Mask PII OFF, toggles Translate OFF, streams SSE 100%, and renders Document AI parity card', async () => {
    localStorage.setItem(STORAGE_KEYS.backendWsOverride, 'wss://mock-rtx.trycloudflare.com');
    let capturedTranslateFlag = '';
    let capturedRedactFlag = '';

    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
      const url = String(input);
      if (url.includes('/runtime-config.json')) {
        return Promise.resolve(
          new Response(JSON.stringify({ backend_ws_url: 'wss://mock-rtx.trycloudflare.com' }), { status: 200 }),
        );
      }
      if (url.endsWith('/health')) {
        return Promise.resolve(new Response(JSON.stringify({ status: 'ok', platform_version: '2.6.0' }), { status: 200 }));
      }
      if (url.includes('/api/v1/smart-frame/analyze-frame-stream')) {
        const fd = init?.body as FormData;
        capturedTranslateFlag = String(fd?.get('translate_enabled') ?? '');
        capturedRedactFlag = String(fd?.get('redact_pii') ?? '');
        const finalPayload = {
          brand: 'Smart AI Frame',
          scenario: 'document_kyc',
          scene_type: 'Aadhaar / PAN KYC',
          detected_format: 'jpeg',
          document_type: 'ID_PAN',
          target_lang: 'en',
          target_language_name: 'Original',
          ocr_engine: 'Vaani-Vision™ Pro',
          gpu_engine_used: 'Vaani-Vision™ Pro',
          objects: [{ object_id: 'doc_1', label: 'Indian KYC ID Card', confidence: 0.96, bbox: [0.02, 0.02, 0.98, 0.98] }],
          ocr_anchors: [{ anchor_id: 'anc_01', bbox: [0.08, 0.14, 0.92, 0.23], source_text: 'Pan Number: GKEPD5429N', translated_text: 'Pan Number: GKEPD5429N', confidence: 0.96, z_depth_m: 1.4 }],
          spatial_cues: [{ cue_id: 'cue_doc_grounding', severity: 'ok', title: 'Aadhaar / PAN KYC Extraction', detail: 'PAN GKEPD5429N' }],
          extracted_data: {
            pan_number: 'GKEPD5429N',
            holder_name: 'SURUCHI DAS',
            father_name: 'NANPI DAS',
            date_of_birth: '01/02/1960',
          },
          missing_fields: [],
          clean_plain_text: 'Document Category: Aadhaar / PAN KYC\nPan Number: GKEPD5429N\nHolder Name: SURUCHI DAS\nFather Name: NANPI DAS\nDate Of Birth: 01/02/1960',
          dropped_garbage_count: 6,
          low_dpi_note: 'Low-resolution input enhanced (20 DPI -> ~72 DPI).',
          cropped_preview_b64: 'data:image/jpeg;base64,/9j/croppedmock',
          contextual_grounding: 'Aadhaar / PAN KYC verified — PAN GKEPD5429N · Holder: SURUCHI DAS · Father: NANPI DAS.',
          scene_summary: 'Pan Number: GKEPD5429N',
          translated_summary: 'Pan Number: GKEPD5429N',
          redacted_count: 0,
          stage_ms: { enhance_ms: 18, ocr_ms: 120, mt_ms: 0, total_ms: 210 },
          bytes_stored_on_disk: 0,
        };
        const sse = [
          'event: stage\ndata: {"stage":"enhancing","percent":38,"message":"Auto-cropping borders"}\n\n',
          `event: complete\ndata: ${JSON.stringify({ ...finalPayload, stage: 'completed', percent: 100, result: finalPayload })}\n\n`,
        ].join('');
        const stream = new ReadableStream({
          start(controller) {
            controller.enqueue(new TextEncoder().encode(sse));
            controller.close();
          },
        });
        return Promise.resolve(new Response(stream, { status: 200, headers: { 'Content-Type': 'text/event-stream' } }));
      }
      return Promise.resolve(new Response(JSON.stringify({ categories: [] }), { status: 200 }));
    });

    const { container, unmount } = renderAt('/products/smart-frame?pillar=q-vision');
    expect(await screen.findByTestId('qvision-pillar-panel')).toBeInTheDocument();
    await waitFor(() => {
      expect(document.body.textContent).toContain('Live AI Ready');
    });

    const langSelect = screen.getByLabelText('Smart Frame target language') as HTMLSelectElement;
    expect(langSelect.value).toBe('en');

    const translateBtn = screen.getByTestId('qvision-translate-toggle');
    expect(translateBtn.textContent).toContain('Translate: ON (English (India))');
    expect(screen.getByTestId('qvision-pii-toggle').textContent).toContain('Mask PII: OFF');

    // Toggle Translate OFF before uploading
    fireEvent.click(translateBtn);
    expect(screen.getByTestId('qvision-translate-toggle').textContent).toContain('Translate: OFF (Original)');

    const fileInput = container.querySelector('input[type="file"]') as HTMLInputElement;
    const mockFile = new File([new Uint8Array([0xff, 0xd8, 0xff, 0xd9])], '1000533904.jpg', { type: 'image/jpeg' });
    fireEvent.change(fileInput, { target: { files: [mockFile] } });

    expect(await screen.findByTestId('doc-structured-extract-card')).toBeInTheDocument();
    expect(capturedTranslateFlag).toBe('false');
    expect(capturedRedactFlag).toBe('false');
    expect(screen.getByTestId('doc-progress-percent').textContent).toBe('100%');

    const visorImg = container.querySelector('img[alt="Auto-cropped optical scene preview"]') as HTMLImageElement;
    expect(visorImg?.getAttribute('src')).toBe('data:image/jpeg;base64,/9j/croppedmock');
    expect(screen.getByText(/Indian KYC ID Card/i)).toBeInTheDocument();
    expect(screen.queryByText(/control panel/i)).not.toBeInTheDocument();
    expect(screen.getByTestId('qvision-contextual-insight').textContent).toContain('SURUCHI DAS');
    expect(screen.queryByText(/415V/i)).not.toBeInTheDocument();
    expect(screen.getByText(/MISSING \/ UNREADABLE INFORMATION \(0\)/i)).toBeInTheDocument();

    fetchSpy.mockRestore();
    unmount();
  });

  it('renders /partners margin estimator & apply form, 6 /use-cases/:vertical pages, and scrubs internal model leaks across UI', async () => {
    const leakRe =
      /rtx\s*4060|rtx_cuda|local_rtx_8gb|glm[-_]?ocr|q8_0|rapidocr|indicconformer|indictrans2|silero|gtcrn|ctranslate2|\bct2\b|rf[-_]?detr|d[-_]?fine|smolvlm|pymupdf|cudaexecutionprovider|vram_gb|\bmithi\b|sherpa|ollama|huggingface\.co/i;

    // 1. Partners page renders margin estimator and validates intake submission
    const { unmount: unmountPartners } = renderAt('/partners');
    expect(await screen.findByTestId('partners-page')).toBeInTheDocument();
    expect(document.body.textContent).toContain('White-Label Sovereign Voice Partner Program');
    expect(leakRe.test(document.body.textContent || '')).toBe(false);
    unmountPartners();

    // 2. Vertical deep route /use-cases/bfsi renders specialized playbook
    const { unmount: unmountBfsi } = renderAt('/use-cases/bfsi');
    expect(await screen.findByText(/BFSI & Loan Collections/i)).toBeInTheDocument();
    expect(leakRe.test(document.body.textContent || '')).toBe(false);
    unmountBfsi();

    // 3. Voice Agents Analytics & Monitoring tabs expose zero leaked model tokens
    const { unmount: unmountAgents } = renderAt('/products/voice-agents');
    fireEvent.click(screen.getByRole('button', { name: /4\. Call Analytics/i }));
    expect(await screen.findByText(/Vaani-VAD™/i)).toBeInTheDocument();
    expect(screen.getByText(/Vaani-Voice™ HD/i)).toBeInTheDocument();
    expect(screen.getByTestId('monitoring-autofix-feed')).toBeInTheDocument();
    expect(leakRe.test(document.body.textContent || '')).toBe(false);
    unmountAgents();

    // 4. Developers & Edge pages zero model leak check
    const { unmount: unmountDevs } = renderAt('/developers');
    expect(await screen.findByText(/vaani-pulse-v2/i)).toBeInTheDocument();
    expect(leakRe.test(document.body.textContent || '')).toBe(false);
    expect(document.body.textContent).not.toMatch(/trycloudflare|127\.0\.0\.1:8000|Gate 19|26-Gate|O\(1\) Hot Paths/i);
    expect(document.body.textContent).not.toMatch(/\bMIT\b|Apache-2\.0/);
    unmountDevs();
  });

  it('wires Phase 41 4 live interactive use cases: Roll Reconciler, BFSI KYC->Voice prefill, OPD Explain Aloud & Use-Case Short-Reply NDR test', async () => {
    // 1. Voice Agents consumes ?prefill_name= from BFSI KYC flow
    const { unmount: unmountKycVoice } = renderAt('/products/voice-agents?prefill_name=SURUCHI%20DAS&vertical=bfsi');
    expect((await screen.findByTestId('voice-kyc-prefill-banner')).textContent).toContain('SURUCHI DAS');
    unmountKycVoice();

    // 2. Document AI exposes Electoral Roll Reconciler + BFSI KYC Call Bridge + Explain Prescription Aloud
    const { unmount: unmountDoc } = renderAt('/products/document-ai');
    expect(await screen.findByTestId('electoral-roll-reconciler')).toBeInTheDocument();
    expect(screen.getByTestId('explain-rx-aloud-btn')).toBeInTheDocument();
    expect(screen.getByTestId('kyc-voice-verify-link')).toBeInTheDocument();
    fireEvent.click(screen.getByTestId('load-sample-roll-btn'));
    expect((await screen.findAllByText(/Serial #15/i)).length).toBeGreaterThanOrEqual(1);
    unmountDoc();

    // 3. Use Cases exposes live Vaani-Pulse short-reply NDR tester
    const { unmount: unmountUc } = renderAt('/use-cases/logistics');
    expect(await screen.findByTestId('vertical-live-sandbox')).toBeInTheDocument();
    fireEvent.click(screen.getByTestId('run-short-reply-test-btn'));
    expect(await screen.findByTestId('short-reply-result')).toBeInTheDocument();
    unmountUc();
  });

  it('drains SSE responses to clean EOF via consumeSseStreamCleanly without cancelling terminal frames', async () => {
    const encoder = new TextEncoder();
    const chunks = [
      encoder.encode('event: stage\ndata: {"stage":"ocr","percent":45}\n\n'),
      encoder.encode('event: complete\ndata: {"stage":"completed","result":{"ok":true}}\n\n'),
    ];
    let idx = 0;
    const stream = new ReadableStream<Uint8Array>({
      pull(controller) {
        if (idx < chunks.length) {
          controller.enqueue(chunks[idx++]);
        } else {
          controller.close();
        }
      },
    });
    const resp = new Response(stream, {
      status: 200,
      headers: { 'content-type': 'text/event-stream' },
    });
    const abortCtrl = new AbortController();
    const cancelSpy = vi.spyOn(stream, 'cancel');
    const seen: string[] = [];

    await consumeSseStreamCleanly(
      resp,
      (evt) => {
        seen.push(evt.event);
        if (evt.event === 'complete') {
          abortCtrl.abort();
        }
      },
      { signal: abortCtrl.signal, drainGraceMs: 100 },
    );

    expect(seen).toEqual(['stage', 'complete']);
    expect(cancelSpy).not.toHaveBeenCalled();
  });

  it('renders SmartGlassesWebGLRig with 6-DoF pose sync, Center reset, and crisp 3D: Lite fallback', async () => {
    const errSpy = vi.spyOn(console, 'error').mockImplementation(() => undefined);
    const onPoseChange = vi.fn();

    // 1. Direct SmartGlassesWebGLRig with enable3D={false} -> crisp 3D: Lite card + interactive Yaw & Center reset
    const { unmount: unmountLite } = render(
      <SmartGlassesWebGLRig enable3D={false} theme="dark" scanning onPoseChange={onPoseChange} />,
    );
    const rig = screen.getByTestId('smart-glasses-webgl-rig');
    expect(rig).toBeInTheDocument();
    expect(screen.getByTestId('smart-glasses-lite-fallback').textContent).toContain('3D: Lite');

    const yawSlider = screen.getByLabelText('Yaw (Left/Right)') as HTMLInputElement;
    fireEvent.change(yawSlider, { target: { value: '18' } });
    expect(onPoseChange).toHaveBeenCalledWith({ yaw: 18, pitch: 0, roll: 0 });

    fireEvent.click(screen.getByTestId('webgl-pose-center-btn'));
    expect(onPoseChange).toHaveBeenLastCalledWith({ yaw: 0, pitch: 0, roll: 0 });
    unmountLite();

    // 2. Mounted inside /products/smart-frame?pillar=q-ar-nexus -> collapsible toggle & HUD reticle parallax
    const { unmount: unmountNexus } = renderAt('/products/smart-frame?pillar=q-ar-nexus');
    const toggleBtn = await screen.findByTestId('toggle-hardware-6dof-btn');
    fireEvent.click(toggleBtn);
    expect(await screen.findByTestId('smart-glasses-webgl-rig')).toBeInTheDocument();

    const nexusYaw = screen.getByLabelText('Yaw (Left/Right)') as HTMLInputElement;
    fireEvent.change(nexusYaw, { target: { value: '20' } });
    const reticle = screen.getByTestId('ar-hud-reticle-parallax');
    expect(reticle.getAttribute('style')).toContain('translate3d(-9.00px');

    fireEvent.click(screen.getByTestId('webgl-pose-center-btn'));
    expect(reticle.getAttribute('style')).toContain('translate3d(0.00px');
    unmountNexus();

    expect(errSpy).not.toHaveBeenCalled();
    errSpy.mockRestore();
  });

  it('deduplicates English dropdown labels and tightens Vaani-Pulse Short-Reply header cleanly', async () => {
    const enMeta = getLanguageMeta('en');
    expect(formatDropdownLanguageLabel(enMeta)).toBe('English (India)');
    expect(formatDropdownLanguageLabel(getLanguageMeta('hi'))).toBe('हिन्दी · Hindi');
    expect(LANGUAGES_23.some((l) => formatDropdownLanguageLabel(l).includes('English · English'))).toBe(false);

    const { unmount: unmountS2S } = renderAt('/products/speech-to-speech');
    const s2sSelect = await screen.findByLabelText(/Default Output Language/i);
    expect(s2sSelect.textContent).toContain('English (India)');
    expect(s2sSelect.textContent).not.toContain('English · English');
    unmountS2S();

    const { unmount: unmountVoice } = renderAt('/products/voice-agents');
    expect(await screen.findByText(/Vaani-Pulse™ Short-Reply \(< 250 ms\)/i)).toBeInTheDocument();
    expect(screen.getByText(/96\.2% Fast-Path Hit/i)).toBeInTheDocument();
    unmountVoice();
  });

  it('Phase 55: renders VaaniSetu Live Telephony Desk, strips URL PII, masks DPDP phone digits, toggles modes & handles DTMF 0/9 + Handoff cleanly', async () => {
    const errSpy = vi.spyOn(console, 'error').mockImplementation(() => undefined);

    // 1. Unit test Web Audio PSTN bandpass chain + ITU-T Q.23 DTMF synthesizer + muted guard
    const gains: Array<{ gain: { value: number; setValueAtTime: ReturnType<typeof vi.fn>; linearRampToValueAtTime: ReturnType<typeof vi.fn> }; connect: ReturnType<typeof vi.fn>; disconnect: ReturnType<typeof vi.fn> }> = [];
    const filters: Array<{ type: string; frequency: { value: number }; Q: { value: number }; connect: ReturnType<typeof vi.fn>; disconnect: ReturnType<typeof vi.fn> }> = [];
    const oscs: Array<{ type: string; frequency: { value: number }; connect: ReturnType<typeof vi.fn>; disconnect: ReturnType<typeof vi.fn>; start: ReturnType<typeof vi.fn>; stop: ReturnType<typeof vi.fn>; onended: (() => void) | null }> = [];
    const closeMock = vi.fn(async () => undefined);
    const mockAudioCtx = {
      state: 'running',
      currentTime: 0,
      destination: { nodeType: 'dest' },
      createGain: () => {
        const g = {
          gain: { value: 1, setValueAtTime: vi.fn(), linearRampToValueAtTime: vi.fn() },
          connect: vi.fn(),
          disconnect: vi.fn(),
        };
        gains.push(g);
        return g;
      },
      createBiquadFilter: () => {
        const f = {
          type: 'lowpass',
          frequency: { value: 0 },
          Q: { value: 0 },
          connect: vi.fn(),
          disconnect: vi.fn(),
        };
        filters.push(f);
        return f;
      },
      createWaveShaper: () => ({ curve: null, oversample: 'none', connect: vi.fn(), disconnect: vi.fn() }),
      createOscillator: () => {
        const o = {
          type: 'sine',
          frequency: { value: 0 },
          connect: vi.fn(),
          disconnect: vi.fn(),
          start: vi.fn(),
          stop: vi.fn(),
          onended: null as (() => void) | null,
        };
        oscs.push(o);
        return o;
      },
      close: closeMock,
      suspend: vi.fn(async () => undefined),
      resume: vi.fn(async () => undefined),
    } as unknown as AudioContext;

    const chain = createPstnBandpassChain(mockAudioCtx, true);
    expect(filters[0].type).toBe('highpass');
    expect(filters[0].frequency.value).toBe(300);
    expect(filters[1].type).toBe('lowpass');
    expect(filters[1].frequency.value).toBe(3400);
    expect(chain.isEnabled()).toBe(true);
    chain.setPstnMode(false);
    expect(chain.isEnabled()).toBe(false);
    chain.setPstnMode(true);
    expect(chain.isEnabled()).toBe(true);

    expect(DTMF_FREQUENCIES['0']).toEqual([941, 1336]);
    expect(DTMF_FREQUENCIES['9']).toEqual([852, 1477]);
    expect(playDtmfTone(mockAudioCtx, '0', { muted: true })).toBe(false);
    expect(oscs).toHaveLength(0);
    expect(playDtmfTone(mockAudioCtx, '0', { muted: false })).toBe(true);
    expect(oscs.map((o) => o.frequency.value)).toEqual([941, 1336]);
    chain.dispose();
    await closeAudioContextSafely(mockAudioCtx, 'close');
    expect(closeMock).toHaveBeenCalledTimes(1);

    // 2. Render /products/voice-agents with query PII -> verify stripped from URL immediately & rebranded UI
    const { unmount } = renderAt('/products/voice-agents?prefill_name=Rajesh%20Sharma&vertical=bfsi');
    const desk = await screen.findByTestId('live-telephony-desk');
    expect(desk).toBeInTheDocument();
    expect(window.location.search).toBe('');
    expect(desk.textContent).toContain('VaaniSetu Live Telephony Desk');
    expect(desk.textContent).not.toMatch(/VC Interactive|Phone Simulator/i);
    expect(screen.getByTestId('desk-call-timer').textContent).toBe('00:00');
    expect(screen.getByTestId('desk-compliance-hud').textContent).toContain('RBI 08:00–19:00 IST Window');
    expect(screen.getByTestId('desk-hud-ttfa-ms').textContent).toBe('--');
    expect(screen.getByTestId('desk-hud-turn-ms').textContent).toBe('--');
    expect(screen.getByTestId('desk-inbound-card').textContent).toContain('+91 80 6434 2356');
    expect(screen.getByTestId('desk-outbound-form')).toBeInTheDocument();
    expect(document.body.textContent).not.toContain(String.fromCharCode(96));

    // Switch to Tab 2: Instant Browser Call -> test 8 kHz PSTN toggle & DPDP masked dialing
    fireEvent.click(screen.getByTestId('desk-mode-browser'));
    const pstnBtn = screen.getByTestId('desk-pstn-toggle-btn');
    expect(pstnBtn.textContent).toContain('8 kHz Phone');
    fireEvent.click(pstnBtn);
    expect(screen.getByTestId('desk-pstn-toggle-btn').textContent).toContain('24 kHz HD');
    fireEvent.click(pstnBtn);
    expect(screen.getByTestId('desk-pstn-toggle-btn').textContent).toContain('8 kHz Phone');

    // Dialing 10-digit phone displays DPDP masked +91 ••••••6183 (never full raw number in dial display)
    for (const d of ['9', '8', '9', '9', '3', '4', '6', '1', '8', '3']) {
      fireEvent.click(screen.getByTestId(`desk-dtmf-key-${d}`));
    }
    const dialInput = screen.getByTestId('desk-dialed-number-display') as HTMLInputElement;
    expect(dialInput.value).toContain('6183');
    expect(dialInput.value).not.toContain('9899346183');
    expect(screen.getByTestId('desk-call-status-pill').textContent).toBe('Idle');
    fireEvent.click(screen.getByTestId('desk-dialed-clear-btn'));
    expect(dialInput.value).toBe('');

    // Switch scenario preset -> handset label & compliance badge update cleanly
    fireEvent.click(screen.getByTestId('desk-preset-ecommerce_cod_ndr'));
    expect(desk.textContent).toContain('E-Commerce 2-Hr COD/NDR');
    expect(screen.getByTestId('desk-compliance-hud').textContent).toContain('TRAI 09:00–21:00');
    fireEvent.click(screen.getByTestId('desk-call-toggle-btn'));
    await waitFor(() => {
      expect(screen.getByTestId('desk-call-status-pill').textContent).toContain('Connected');
    });

    // DTMF 0 triggers Human Escalation & Handoff Summary Card
    fireEvent.click(screen.getByTestId('desk-dtmf-key-0'));
    expect(screen.getByTestId('desk-call-status-pill').textContent).toContain('Escalated to Human');
    expect(screen.getByTestId('desk-outcome-banner').textContent).toContain('Transferred to Human Agent Queue');
    expect(screen.getByTestId('desk-handoff-card')).toBeInTheDocument();

    // Start again and press DTMF 9 -> Instant TRAI DND Opt-Out Recorded
    fireEvent.click(screen.getByTestId('desk-call-toggle-btn'));
    await waitFor(() => {
      expect(screen.getByTestId('desk-call-status-pill').textContent).toContain('Connected');
    });
    fireEvent.click(screen.getByTestId('desk-dtmf-key-9'));
    expect(screen.getByTestId('desk-call-status-pill').textContent).toContain('DND Opted Out');
    expect(screen.getByTestId('desk-outcome-banner').textContent).toContain('Instant TRAI DND Opt-Out Recorded');

    unmount();
    expect(errSpy).not.toHaveBeenCalled();
    errSpy.mockRestore();
  });

  it('Phase 56: distinguishes open BPO Hindi queries from confirm and supports smooth chip initiation without false escalation', async () => {
    const errSpy = vi.spyOn(console, 'error').mockImplementation(() => {});
    const { mapShortReplyIntent } = await import('../components/voice/liveTelephonyPresets');
    expect(mapShortReplyIntent('डॉक्टर वर्मा से')).toBe('query');
    expect(mapShortReplyIntent('open_utterance_route')).toBe('query');
    expect(mapShortReplyIntent('Haan ji')).toBe('confirm');
    expect(mapShortReplyIntent('Kal baat karna')).toBe('reschedule');
    expect(mapShortReplyIntent('Transfer to human')).toBe('escalate');

    const { unmount } = renderAt('/products/voice-agents');
    await screen.findByTestId('live-telephony-desk');
    fireEvent.click(screen.getByTestId('desk-preset-hospital_opd_rx'));
    fireEvent.click(screen.getByTestId('desk-mode-browser'));
    fireEvent.click(screen.getByRole('button', { name: 'Cardiology OPD timings kya hain?' }));

    await waitFor(() => {
      expect(screen.getByTestId('desk-transcript-feed').textContent).toContain('Token OPD-42');
      expect(screen.getByTestId('desk-call-status-pill').textContent).toBe('Connected');
    });
    // Ending call immediately generates structured Post-Call Resolution Summary card
    fireEvent.click(screen.getByTestId('desk-call-toggle-btn'));
    const sumCard = await screen.findByTestId('desk-call-summary-card');
    expect(sumCard.textContent).toContain('Appointment Confirmed (OPD-42)');
    expect(sumCard.textContent).toContain('Zero Disk Audio');
    expect(sumCard.textContent).not.toContain('9899346183');
    unmount();
    expect(errSpy).not.toHaveBeenCalled();
    errSpy.mockRestore();
  });

  it('Phase 58: renders 3-step OPD stepper, Ink-to-Card spotlight, ABDM FHIR R4, Schedule H1 CSV, and OPD API pricing', async () => {
    const errSpy = vi.spyOn(console, 'error').mockImplementation(() => {});
    const { unmount } = renderAt('/products/opd-prescription');
    expect(await screen.findByText('1. Scan Full Sheet')).toBeVisible();
    expect(screen.getByText('2. Tap-to-Highlight & Confirm')).toBeVisible();
    fireEvent.click(screen.getByRole('button', { name: /show sample results/i }));

    // Click row 1 to activate Ink-to-Card spotlight band on sheet
    const rows = document.querySelectorAll('tbody tr');
    expect(rows.length).toBeGreaterThanOrEqual(2);
    fireEvent.click(rows[0]);
    expect(rows[0].getAttribute('data-active-row')).toBe('true');
    expect(document.querySelector('.opd-spotlight-band')).not.toBeNull();

    // Switch to ABDM FHIR R4 view
    fireEvent.click(screen.getByRole('button', { name: 'FHIR R4' }));
    expect(screen.getByText(/440545006/)).toBeInTheDocument();

    // Pure helper checks: ABDM FHIR R4 bundle + formula-safe Schedule H1 CSV
    const bundle = buildClientAbdmFhirBundle(sampleResult);
    expect(bundle.resourceType).toBe('Bundle');
    const h1Input = { ...sampleResult, doctor_clinic_details: { doctor_name: '=CMD|calc' } };
    const h1Blob = exportScheduleH1Csv(h1Input);
    expect(h1Blob.type).toContain('text/csv');
    const csvText = scheduleH1CsvRows(h1Input).map(formatCsvRow).join('\r\n');
    expect(csvText).toContain("'=CMD|calc");
    unmount();

    // Developers page shows OPD Rx API + FHIR R4 tab & 4-tier OPD pricing estimator
    const { unmount: unmountDev } = renderAt('/developers');
    fireEvent.click(await screen.findByRole('button', { name: 'OPD Rx API + FHIR R4' }));
    expect(
      screen.getAllByText(/\/v1\/opd\/extract\?format=abdm_fhir_r4/).length,
    ).toBeGreaterThanOrEqual(2);
    expect(screen.getByText(/Per-Image OPD API Pricing/i)).toBeInTheDocument();
    unmountDev();

    expect(errSpy).not.toHaveBeenCalled();
    errSpy.mockRestore();
  });
});
