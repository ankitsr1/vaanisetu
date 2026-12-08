import React, { useMemo, useState } from 'react';
import { Copy } from 'lucide-react';
import { usePlatform } from '../context/usePlatform';
import { DEFAULT_PUBLIC_API_HTTP, DEFAULT_PUBLIC_API_WS } from '../lib/runtimeOrigin';

export const SdkQuickstart: React.FC = () => {
  const { toast, backendHttp, backendWs } = usePlatform();
  const [tab, setTab] = useState<'mcp' | 'smartframe' | 'python' | 'ts' | 'curl'>('mcp');

  const apiBase = backendHttp || DEFAULT_PUBLIC_API_HTTP;
  const wsBase = backendWs || DEFAULT_PUBLIC_API_WS;

  const snippets = useMemo<
    Record<'mcp' | 'smartframe' | 'python' | 'ts' | 'curl', { label: string; code: string }>
  >(
    () => ({
      mcp: {
        label: 'vaanisetu-mcp (11 Tools)',
        code: `// Add VaaniSetu Sovereign 11-Tool MCP (incl. vaanisetu_analyze_ar_frame) to Antigravity, Claude Desktop, or Cursor
// Local dev GPU server: http://127.0.0.1:8000 | Live Cloud/Tunnel: ${apiBase}
{
  "mcpServers": {
    "vaanisetu": {
      "command": "npx",
      "args": ["-y", "vaanisetu-mcp"],
      "env": {
        "VAANISETU_API_URL": "${apiBase}"
      }
    }
  }
}`,
      },
      smartframe: {
        label: 'Smart AI Frame (AR HUD)',
        code: `import httpx

# Q-Vision AI (Apache-2.0 Vaani-Vision™ Edge) + Q-Translate AI + Q-AR Nexus (0 B Disk, 0 AGPL)
with open("station_signage.jpg", "rb") as img:
    hud = httpx.post(
        "${apiBase}/api/v1/smart-frame/analyze-frame",
        files={"file": ("station_signage.jpg", img, "image/jpeg")},
        data={"target_lang": "ta", "scenario": "railway_signage", "redact_pii": "true", "speak_cue": "true"},
    ).json()
print("OCR anchors:", hud["ocr_anchors"], "Audio cue B64 len:", len(hud.get("audio_wav_b64", "")))
# Streaming HUD WebSocket (256 KiB frame cap): ${wsBase}/api/v1/smart-frame/hud?target_lang=ta`,
      },
      python: {
        label: 'Python (5-Pillar Doc AI)',
        code: `import httpx

# RAM-Only Document AI · 0 B Disk · Auto DPDP PII Redaction + [x0,y0,x1,y1] BBoxes
with open("hospital_opd.pdf", "rb") as f:
    resp = httpx.post(
        "${apiBase}/v1/documents/process",
        files={"file": ("hospital_opd.pdf", f, "application/pdf")},
        data={"target_lang": "ta", "redact_pii": "true", "domain": "medical"},
    )
print(resp.json()["translated_markdown"])`,
      },
      ts: {
        label: 'TypeScript (Live S2S WS)',
        code: `// Bidirectional Own-Model Speech-to-Speech WebSocket (22 Languages + Auto-LID)
const ws = new WebSocket("${wsBase}/v1/s2s/stream?target_lang=ta&asr_mode=translate");
ws.binaryType = "arraybuffer";
ws.onmessage = (ev) => {
  if (typeof ev.data === "string") console.log("Stage telemetry:", JSON.parse(ev.data));
  else playPcm24kChunk(ev.data); // 24 kHz streaming Vaani-Voice™ HD audio
};`,
      },
      curl: {
        label: 'cURL (Voice Agent Auto-Build)',
        code: `# Create & deduplicate a TRAI-guarded Voice Agent backed by SQLite WAL
curl -X POST ${apiBase}/api/v1/agents/auto-build \\
  -H "Content-Type: application/json" \\
  -d '{"description":"Lucknow hospital OPD booking desk in Hindi and Tamil","language":"hi","domain":"medical"}'`,
      },
    }),
    [apiBase, wsBase],
  );

  const copyCode = async () => {
    try {
      if (!navigator.clipboard?.writeText) {
        throw new Error('Clipboard API unavailable');
      }
      await navigator.clipboard.writeText(snippets[tab].code);
      toast(`Copied ${snippets[tab].label} snippet`);
    } catch {
      toast('Clipboard permission unavailable — please copy snippet manually');
    }
  };

  return (
    <div className="vs-card overflow-hidden">
      <div
        className="flex flex-wrap items-center justify-between gap-2 border-b px-4 py-3"
        style={{ backgroundColor: 'var(--bg-subtle)', borderColor: 'var(--border-hairline)' }}
      >
        <div className="flex flex-wrap gap-1.5">
          {(Object.keys(snippets) as Array<keyof typeof snippets>).map((key) => (
            <button
              key={key}
              type="button"
              onClick={() => setTab(key)}
              className="rounded-full border px-3 py-1 text-xs font-semibold transition-[transform,border-color,box-shadow,opacity]"
              style={{
                backgroundColor: tab === key ? 'var(--brand-saffron)' : 'var(--bg-surface-solid)',
                borderColor: tab === key ? 'var(--brand-saffron)' : 'var(--border-hairline)',
                color: tab === key ? '#FFFFFF' : 'var(--ink-secondary)',
              }}
            >
              {snippets[key].label}
            </button>
          ))}
        </div>
        <button
          type="button"
          onClick={copyCode}
          className="inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-semibold transition-[transform,border-color,box-shadow,opacity] hover:opacity-90"
          style={{
            backgroundColor: 'var(--bg-surface-solid)',
            borderColor: 'var(--border-strong)',
            color: 'var(--ink-primary)',
          }}
        >
          <Copy className="h-3.5 w-3.5" />
          Copy Snippet
        </button>
      </div>
      <pre
        className="font-mono-tabular overflow-x-auto p-5 text-xs leading-relaxed"
        style={{ backgroundColor: 'var(--bg-subtle)', color: 'var(--ink-primary)' }}
      >
        {snippets[tab].code}
      </pre>
    </div>
  );
};
