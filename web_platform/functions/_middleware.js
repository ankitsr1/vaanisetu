const SITE_ORIGIN = "https://vaanisetu.pages.dev";
const ORG_URL = "https://www.quantummindnetwork.com";

export const ROUTE_META = {
  "/": {
    title: "VaaniSetu (वाणीसेतु) — Sovereign Voice, Document & Agent AI · Quantum Mind Network",
    description:
      "100% sovereign real-time Speech-to-Speech, Multi-Speaker QR Bridge Rooms, 5-Pillar Document AI, TRAI-guarded Voice Agents, Content Studio, and Offline Edge across 22 scheduled Indian languages + English.",
    canonical: `${SITE_ORIGIN}/`,
    headline: "Speak Any Indian Language. Hear Your Own.",
    category: "AIApplication",
  },
  "/products/speech-to-speech": {
    title: "Speech-to-Speech Hub & QR Bridge Rooms (22 Languages + EN) — VaaniSetu",
    description:
      "Sub-second Auto-LID Indian Speech-to-Speech WebSocket streaming (< 750 ms uncached GPU TTFA), 24 kHz neural voice output, hometown/PIN onboarding, and Multi-Speaker QR Bridge Rooms with 0 B stored on disk.",
    canonical: `${SITE_ORIGIN}/products/speech-to-speech`,
    headline: "Real-Time Speech-to-Speech & Multi-Speaker QR Bridge Rooms",
    category: "CommunicationApplication",
  },
  "/products/document-ai": {
    title: "5-Pillar Document AI Studio (Parse · Extract · Classify · Split · Translate) — VaaniSetu",
    description:
      "Sovereign RAM-only Indian Document AI supporting PDFs, blurred IDs/scans (Aadhaar, PAN, GSTIN), Office files, DPDP PII masking, [x0,y0,x1,y1] grounding boxes, XLSX/DOCX export, and 24 kHz Voice Read-Aloud.",
    canonical: `${SITE_ORIGIN}/products/document-ai`,
    headline: "5-Pillar Sovereign Document, ID & Picture AI Studio",
    category: "BusinessApplication",
  },
  "/products/voice-agents": {
    title: "TRAI-Guarded Voice Agent Studio & Telephony Flows — VaaniSetu",
    description:
      "Build deterministic Hindi, Tamil, Telugu, and English Voice Agent state machines with automated TRAI 9 AM–9 PM IST DND window enforcement, consent gates, WebRTC streaming, and CSV campaign telemetry.",
    canonical: `${SITE_ORIGIN}/products/voice-agents`,
    headline: "TRAI-Compliant Voice Agent Builder & Campaign Dispatch",
    category: "BusinessApplication",
  },
  "/products/content-studio": {
    title: "Content Studio (24 kHz Voices · Dubbing · Cloning) — VaaniSetu",
    description:
      "Zero-disk multilingual script adaptation, block-level Indic dubbing regeneration, pitch/pace DSP control, and 24 kHz neural voice previews across 22 Indian languages.",
    canonical: `${SITE_ORIGIN}/products/content-studio`,
    headline: "Multilingual Content Studio, Dubbing & 24 kHz TTS",
    category: "MultimediaApplication",
  },
  "/products/edge": {
    title: "Offline Edge & 17 Verified Mobile Packs (Android & iOS v2.1.0) — VaaniSetu",
    description:
      "Airplane-mode Android APK (49.4 MB) and iOS IPA (20.4 MB) powered by 17 SHA-256 verified Vaani-Bridge™ and Vaani-Pulse™ sovereign edge packs with Rs. 0 marginal cloud inference cost.",
    canonical: `${SITE_ORIGIN}/products/edge`,
    headline: "Zero-COGS Offline Edge & 17 Verified Mobile Packs",
    category: "MobileApplication",
  },
  "/products/smart-frame": {
    title: "Smart AI Frame™ (Q-Translate AI · Q-Vision AI · Q-AR Nexus) — VaaniSetu",
    description:
      "Quantum Mind Network wearable AR HUD studio across 22 Indian languages + English: Apache-2.0 Q-Vision signage & object anchors, Q-Translate live subtitles, 6-DoF optical simulation, Wearable AI Agent Mesh, and 0 B DPDP disk retention.",
    canonical: `${SITE_ORIGIN}/products/smart-frame`,
    headline: "Smart AI Frame™ Multimodal AR HUD & Wearable AI Agent Mesh",
    category: "AIApplication",
  },
  "/use-cases": {
    title: "Indian Vertical Playbooks & Unit Economics — VaaniSetu",
    description:
      "BFSI collections, AI recruitment, E-Commerce COD, Logistics dispatch, Customer Support OPDs, and BPO enterprise deployments across India.",
    canonical: `${SITE_ORIGIN}/use-cases`,
    headline: "Indian Enterprise & Sovereign Vertical Playbooks",
    category: "BusinessApplication",
  },
  "/pricing": {
    title: "Pricing & Hybrid Edge Cost Calculator — VaaniSetu",
    description:
      "Transparent hybrid cloud + airplane-mode edge unit economics: zero third-party AI API markups, scale-to-zero GPU profiles, and on-prem sovereign licensing.",
    canonical: `${SITE_ORIGIN}/pricing`,
    headline: "Hybrid Edge & Sovereign Cloud Pricing Calculator",
    category: "BusinessApplication",
  },
  "/developers": {
    title: "Developers, Branded API Catalog & 11-Tool MCP — VaaniSetu",
    description:
      "Proprietary Vaani-Pulse, Vaani-Bridge, Vaani-Voice HD & Vaani-Vision Pro APIs (third_party_ai_proxies: 0) and 11-tool stdio MCP server (npx vaanisetu-mcp) on zero-disk RAM.",
    canonical: `${SITE_ORIGIN}/developers`,
    headline: "Developer Hub · Branded APIs · 11-Tool MCP Server",
    category: "DeveloperApplication",
  },
  "/security": {
    title: "Security, ISO 27001, NIST AI RMF & DPDP Trust Center — VaaniSetu",
    description:
      "Zero-disk audio and document retention, Indian DPDP Act 2023 PII masking, ISO 27001 & NIST AI RMF governance, strict CSP/SSRF guards, and open commercial licensing.",
    canonical: `${SITE_ORIGIN}/security`,
    headline: "VaaniSetu Security, Privacy & DPDP Trust Center",
    category: "SecurityApplication",
  },
};

export const STATIC_BYPASS_EXACT = new Set([
  "/runtime-config.json",
  "/sitemap.xml",
  "/robots.txt",
  "/llms.txt",
  "/manifest.json",
  "/og-image.png",
  "/favicon.ico",
  "/favicon.png",
]);

const STATIC_EXT_RE = /\.(?:js|mjs|css|map|json|png|jpg|jpeg|webp|gif|svg|ico|woff|woff2|ttf|wav|mp3|ogg|txt|xml|pdf|apk|ipa)$/i;

export function normalizePathname(rawPathname) {
  const clean = String(rawPathname || "/").trim() || "/";
  if (clean.length > 1 && clean.endsWith("/")) {
    return clean.slice(0, -1);
  }
  return clean;
}

export function isHtmlRouteRequest(pathname) {
  const norm = normalizePathname(pathname);
  if (STATIC_BYPASS_EXACT.has(norm)) return false;
  if (norm.startsWith("/assets/") || norm.startsWith("/icons/")) return false;
  if (STATIC_EXT_RE.test(norm)) return false;
  return true;
}

export const EXTENDED_ROUTE_META = {
  "/products/opd-prescription": {
    title: "Handwritten OPD Prescription Review — VaaniSetu",
    description: "Review a full handwritten prescription with Indian medicine catalog suggestions and multilingual audio guidance.",
    canonical: `${SITE_ORIGIN}/products/opd-prescription`,
    headline: "Handwritten OPD Prescription Review",
    category: "BusinessApplication",
  },
  "/use-cases/bfsi": {
    title: "BFSI & Loan Collections Voice AI — VaaniSetu",
    description: "TRAI 09:00-21:00 IST DND guarded vernacular EMI reminders and KYC voice agents at Rs. 0.55/min.",
    canonical: `${SITE_ORIGIN}/use-cases/bfsi`,
    headline: "BFSI & Collections Voice AI Playbook",
    category: "BusinessApplication",
  },
  "/use-cases/recruitment": {
    title: "AI Recruitment Screening Voice Agents — VaaniSetu",
    description: "Screen regional candidates across 22 Indian languages with instant shift & rubric scoring.",
    canonical: `${SITE_ORIGIN}/use-cases/recruitment`,
    headline: "AI Recruitment Voice Screening Playbook",
    category: "BusinessApplication",
  },
  "/use-cases/ecommerce": {
    title: "E-Commerce COD & NDR Voice Confirmation — VaaniSetu",
    description: "Reduce Tier-2/3 COD RTO returns with sub-250ms Indian short-reply confirmation.",
    canonical: `${SITE_ORIGIN}/use-cases/ecommerce`,
    headline: "E-Commerce & D2C COD Voice Playbook",
    category: "BusinessApplication",
  },
  "/use-cases/logistics": {
    title: "Logistics & Highway POD Voice + Document AI — VaaniSetu",
    description: "Airplane-mode driver voice hub and GSTIN Mod-36 POD extraction across Indian highways.",
    canonical: `${SITE_ORIGIN}/use-cases/logistics`,
    headline: "Logistics & Fleet Dispatch Playbook",
    category: "BusinessApplication",
  },
  "/use-cases/customer-support": {
    title: "Hospital OPDs & 24x7 Customer Support Voice AI — VaaniSetu",
    description: "180-deg counter translation, instant VAD barge-in, and 0 B DPDP medical storage.",
    canonical: `${SITE_ORIGIN}/use-cases/customer-support`,
    headline: "Customer Support & OPD Desk Playbook",
    category: "BusinessApplication",
  },
  "/use-cases/bpo": {
    title: "Enterprise BPO & Sovereign VPC Contact Center AI — VaaniSetu",
    description: "Air-gapped multi-tenant voice orchestration with SIP/Exotel/Plivo and QA monitoring.",
    canonical: `${SITE_ORIGIN}/use-cases/bpo`,
    headline: "BPO & Enterprise Desk Playbook",
    category: "BusinessApplication",
  },
  "/partners": {
    title: "White-Label Sovereign Voice Partner Program — VaaniSetu",
    description: "Resell or white-label VaaniSetu Voice, Document & Smart Frame AI with 42-65% partner margin.",
    canonical: `${SITE_ORIGIN}/partners`,
    headline: "White-Label Sovereign Voice Partner Program",
    category: "BusinessApplication",
  },
};

export function resolveRouteMeta(pathname) {
  const norm = normalizePathname(pathname);
  return ROUTE_META[norm] || EXTENDED_ROUTE_META[norm] || ROUTE_META["/"];
}

function escapeHtml(value) {
  return String(value || "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

export function buildJsonLd(meta) {
  const payload = {
    "@context": "https://schema.org",
    "@graph": [
      {
        "@type": "Organization",
        "@id": `${ORG_URL}/#org`,
        name: "Quantum Mind Network",
        url: ORG_URL,
        founder: { "@type": "Person", name: "Ankit Srivastava" },
      },
      {
        "@type": "SoftwareApplication",
        name: meta.headline || "VaaniSetu (वाणीसेतु)",
        applicationCategory: meta.category || "AIApplication",
        operatingSystem: "Web, Android, iOS",
        url: meta.canonical,
        publisher: { "@id": `${ORG_URL}/#org` },
        description: meta.description,
      },
    ],
  };
  if (meta.canonical === SITE_ORIGIN + "/products/opd-prescription") {
    payload["@graph"].push({
      "@type": "MedicalWebPage",
      name: meta.headline,
      description: meta.description,
      url: meta.canonical,
      audience: { "@type": "MedicalAudience", audienceType: "Clinical reviewers" },
    });
  }
  return JSON.stringify(payload).replaceAll("<", "\\u003c");
}

export function buildNoscriptHtml(meta) {
  return (
    `<noscript data-vaanisetu-edge-seo="1">` +
    `<main><h1>${escapeHtml(meta.headline)}</h1>` +
    `<p>${escapeHtml(meta.description)}</p>` +
    `<p>Canonical: <a href="${escapeHtml(meta.canonical)}">${escapeHtml(meta.canonical)}</a> · ` +
    `<a href="${SITE_ORIGIN}/llms.txt">LLMs Index</a> · ` +
    `<a href="${ORG_URL}">Quantum Mind Network</a></p>` +
    `</main></noscript>`
  );
}

class TextReplacer {
  constructor(value) {
    this.value = value;
  }
  element(el) {
    el.setInnerContent(this.value);
  }
}

class AttrReplacer {
  constructor(attr, value) {
    this.attr = attr;
    this.value = value;
  }
  element(el) {
    el.setAttribute(this.attr, this.value);
  }
}

class BodyNoscriptInjector {
  constructor(htmlSnippet) {
    this.htmlSnippet = htmlSnippet;
  }
  element(el) {
    el.append(this.htmlSnippet, { html: true });
  }
}

export async function onRequest(context) {
  const reqUrl = new URL(context.request.url);
  if (context.request.method !== "GET" || !isHtmlRouteRequest(reqUrl.pathname)) {
    return context.next();
  }

  const resp = await context.next();
  const contentType = (resp.headers.get("content-type") || "").toLowerCase();
  if (!contentType.includes("text/html") || typeof globalThis.HTMLRewriter !== "function") {
    return resp;
  }

  const meta = resolveRouteMeta(reqUrl.pathname);
  const safeJsonLd = buildJsonLd(meta);
  const noscriptHtml = buildNoscriptHtml(meta);

  return new globalThis.HTMLRewriter()
    .on("title", new TextReplacer(meta.title))
    .on('meta[name="description"]', new AttrReplacer("content", meta.description))
    .on('link[rel="canonical"]', new AttrReplacer("href", meta.canonical))
    .on('meta[property="og:title"]', new AttrReplacer("content", meta.title))
    .on('meta[property="og:description"]', new AttrReplacer("content", meta.description))
    .on('meta[property="og:url"]', new AttrReplacer("content", meta.canonical))
    .on('meta[name="twitter:title"]', new AttrReplacer("content", meta.title))
    .on('meta[name="twitter:description"]', new AttrReplacer("content", meta.description))
    .on('script[type="application/ld+json"]', new TextReplacer(safeJsonLd))
    .on("body", new BodyNoscriptInjector(noscriptHtml))
    .transform(resp);
}
