# VaaniSetu (वाणीसेतु · वाणीसेतुः) — Design System (`DESIGN.md` v1.7)

> **Owner:** Quantum Mind Network (`https://www.quantummindnetwork.com`) · Principal Architect: Ankit Srivastava  
> **Stitch Project:** `projects/9711637782104684279` (`VaaniSetu Flagship Web Platform v1.7`)  
> **Aesthetic Philosophy:** *Luminous Sovereign Bharat Editorial + Airy High-Conversion Conversational AI Studio* (fusing editorial display warmth, spacious 2-column Bento cards, centered 3D WebGL acoustic centerpieces, and crisp monospace live telemetry).

## 1. Color & Surface Tokens (Dual-Theme Parity)

### Luminous Sovereign Light Mode (Default Editorial View)
- `canvas`: `#FAF8F5` (Warm Sandstone Ivory)
- `surface`: `#FFFFFF` (Pure Alabaster Cards)
- `surfaceSubtle`: `#F2EDE4` (Warm Stone Chip Surface)
- `border`: `#E2DDD3` (1px hairline card border, elevation 0)
- `primary`: `#14244B` (Peacock Indigo — headings, structural chrome, primary actions)
- `secondary`: `#F26419` (Radiant Saffron Amber — acoustic orb highlights, primary CTAs)
- `tertiary`: `#0E9F6E` (Emerald Teal — live AI ready, DPDP 0 B verification, TRAI compliance)
- `textPrimary`: `#0F172A` · `textSecondary`: `#475569`

### Midnight Peacock Dark Mode
- `canvas`: `#0B1226` (Obsidian Peacock Navy)
- `surface`: `#121C38` (Elevated indigo bento panel with 1px `#26314F` luminous hairline)
- `surfaceElevated`: `#1B2542`
- `primary`: `#93B4FF` · `secondary`: `#FF7A33` · `tertiary`: `#10B981`
- `textPrimary`: `#F8FAFC` (`>= 12:1` contrast) · `textSecondary`: `#CBD5E1` (`>= 7:1` contrast)

### Hero Aura Gradient
- Soft ambient mesh sweep blending `#F26419` (`18%` alpha) -> `#3B82F6` (`14%` alpha) -> `#14244B` (`10%` alpha), never harsh solid neon blocks.

## 2. Typography Hierarchy (Multi-Script & Tabular Precision)
- **Editorial Display (`displayLarge`, `headlineLarge`):** `Instrument Serif` (`-0.02em` tracking, crisp generous `1.22` line height).
- **Primary UI & Body (`title*`, `body*`, `label*`):** `Plus Jakarta Sans` (`400`, `500`, `600`, `700`).
- **Telemetry, Latency Waterfalls, Code & MCP Snippets:** `JetBrains Mono` with `fontFeatures: [FontFeature.tabularFigures()]` so live millisecond badges never jitter horizontally.
- **22 Scheduled Indian Languages Script Fallback Stack (`fontFamilyFallback`):** `Noto Sans`, `Noto Sans Devanagari`, `Noto Sans Tamil`, `Noto Sans Telugu`, `Noto Sans Bengali`, `Noto Sans Gujarati`, `Noto Sans Gurmukhi`, `Noto Sans Kannada`, `Noto Sans Malayalam`, `Noto Sans Oriya`, `Noto Sans Ol Chiki`, `Noto Nastaliq Urdu` (`1.35–1.50` line-height so Indic matras never clip).

## 3. Spatial Grid & Zero-Void Layout Rules
- **Max Content Width:** Every Workspace (`Home`, `Docs`, `Agents`, `Studio`) centers inside `ConstrainedBox(maxWidth: 1200)` with `20–24px` desktop gutter (`12–16px` mobile). Never stretch single textfields or sliders full-width across `1300px+`.
- **Two-Column Bento Grids:** Dense operator tools (`Voice Agent Insights`, `Content Studio`, `Home Product Suite`) always arrange controls cleanly beside live visual output / waveforms / latency waterfalls so `0%` empty void appears.
- **Strict Overflow & Clipping Invariants:** AppBar action chips and badges must always stay `<= viewportWidth` with `Flexible`/`overflow: TextOverflow.ellipsis`. Verified across `1440×900`, `1280×720`, `768×1024`, and `390×844`.
- **Self-Hosted 3D WebGL Orb (`web/vendor/three.min.js`):** `200–240px` centerpiece in Hero & Speak dock (never hidden as a tiny pill), reactive to Web Audio `AnalyserNode` FFT/RMS energy (`Idle` · `Listening` · `Translating` · `Speaking`), with `Lite 2D` toggle (`strict script-src 'self'`).
