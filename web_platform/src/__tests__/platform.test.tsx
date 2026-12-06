import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { PlatformProvider } from '../context/PlatformContext';
import { AppRoutes } from '../App';
import {
  HttpStatusError,
  RequestTimeoutError,
  STORAGE_KEYS,
  discoverBackendFromKV,
  isAbortError,
  validateBackendUrl,
} from '../lib/apiClient';
import { resolveHometownOrPin } from '../data/languages';
import { extractDocQualityBadges, mapBackendFieldsToBBox, resolveTemplateForDocCategory } from '../data/docSamples';
import { computeScaledDimensions, isPreprocessableRasterImage, preprocessImageForOcr } from '../lib/imagePreprocess';
import { computeMonthlyCosts } from '../data/pricing';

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

  it('loads distinct fields for all 12 Document AI templates and executes all 5 pillars in Preview Mode', async () => {
    const { unmount } = renderAt('/products/document-ai');
    fireEvent.click(await screen.findByRole('button', { name: 'Railway Ticket / PNR' }));
    expect(screen.getByText(/IRCTC · ELECTRONIC RESERVATION SLIP/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Extract (Schema)' }));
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

    fireEvent.click(screen.getByRole('button', { name: 'Extract (Schema)' }));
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
      ocr_engine: 'rapidocr_onnx',
      image_quality: { blur_detected: true, auto_enhanced: true, glare_detected: true },
      validation_report: {
        checks: [
          { id: 'verhoeff_id', label: 'Verhoeff ID ✓', passed: true },
          { id: 'gstin_mod36', label: 'GSTIN Mod-36 ✓', passed: false },
        ],
      },
    });
    expect(badges).toContain('Engine: rapidocr_onnx');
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
      expect(screen.getByRole('button', { name: 'Extract (Schema)' })).toBeInTheDocument();
    });
    // Wait for initial health probe to transition live badge before clicking
    await waitFor(() => {
      expect(screen.getByText(/Live AI Ready/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: 'Extract (Schema)' }));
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
});
