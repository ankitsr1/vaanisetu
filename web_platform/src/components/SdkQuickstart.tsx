import React, { useMemo, useState } from 'react';
import { Copy } from 'lucide-react';
import { usePlatform } from '../context/usePlatform';
import { DEFAULT_PUBLIC_API_HTTP, DEFAULT_PUBLIC_API_WS } from '../lib/runtimeOrigin';

export const SdkQuickstart: React.FC = () => {
  const { toast, backendHttp, backendWs } = usePlatform();
  const [tab, setTab] = useState<'mcp' | 'python' | 'ts' | 'curl'>('mcp');

  const apiBase = backendHttp || DEFAULT_PUBLIC_API_HTTP;
  const wsBase = backendWs || DEFAULT_PUBLIC_API_WS;

  const snippets = useMemo<Record<'mcp' | 'python' | 'ts' | 'curl', { label: string; code: string }>>(
    () => ({
      mcp: {
        label: 'vaanisetu-mcp (10 Tools)',
        code: `// Add VaaniSetu Sovereign 10-Tool MCP to Antigravity, Claude Desktop, or Cursor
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
  else playPcm24kChunk(ev.data); // 24 kHz streaming Mithi TTS audio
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
    <div
      className="overflow-hidden rounded-2xl border"
      style={{ background: '#0B1120', borderColor: 'rgba(148, 163, 184, 0.22)', color: '#E2E8F0' }}
    >
      <div
        className="flex flex-wrap items-center justify-between gap-2 border-b px-4 py-3"
        style={{ background: 'rgba(255,255,255,0.04)', borderColor: 'rgba(148,163,184,0.16)' }}
      >
        <div className="flex flex-wrap gap-1.5">
          {(Object.keys(snippets) as Array<keyof typeof snippets>).map((key) => (
            <button
              key={key}
              type="button"
              onClick={() => setTab(key)}
              className="rounded-full px-3 py-1 text-xs font-semibold transition"
              style={{
                background: tab === key ? '#F26419' : 'rgba(255,255,255,0.08)',
                color: '#FFFFFF',
              }}
            >
              {snippets[key].label}
            </button>
          ))}
        </div>
        <button
          type="button"
          onClick={copyCode}
          className="inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-semibold text-slate-200 hover:bg-white/10"
          style={{ borderColor: 'rgba(148,163,184,0.28)' }}
        >
          <Copy className="h-3.5 w-3.5" />
          Copy Snippet
        </button>
      </div>
      <pre className="font-mono-tabular overflow-x-auto p-5 text-xs leading-relaxed text-slate-200">
        {snippets[tab].code}
      </pre>
    </div>
  );
};
