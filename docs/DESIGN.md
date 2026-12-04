# VaaniSetu (वाणीसेतु · वाणीसेतुः) — Design System (`DESIGN.md` v2.0 Native Web Platform)

> **Owner:** Quantum Mind Network (`https://www.quantummindnetwork.com`) · Principal Architect: Ankit Srivastava  
> **Stitch Project:** `projects/9711637782104684279` (`VaaniSetu Flagship Web Platform`)  
> **Frontend Engine (`v2.0.0-web`):** Native Multi-Page **React 19 + TypeScript + Tailwind CSS v4 + Framer Motion + Self-Hosted Three.js WebGL + Vite** in `web_platform/`, keeping Flutter `app_mobile_web/` cleanly frozen for Android & iOS (`v2.0.0` mobile release).  
> **Aesthetic Philosophy:** *Sovereign Daylight & Midnight Bharat* — pairing Sarvam-caliber editorial typography (`Instrument Serif`), radiant saffron-to-indigo top mesh aura, and warm alabaster depth with Bolna-caliber dot-matrix engineering precision, sticky frosted-glass mega-navigation, interactive 3D WebGL kinetic acoustics, and dual-theme WCAG AAA clarity.

## 1. Color & Surface Tokens (Dual-Theme Parity)

### Sovereign Daylight (Light Mode — Default Landing Theme)
- `bgCanvas`: `#FDFBF7` (Warm Alabaster with `24×24px` subtle dot-matrix canvas)
- `bgSurface`: `rgba(255, 255, 255, 0.88)` (Elevated frosted-glass Bento cards)
- `bgSurfaceSolid`: `#FFFFFF`
- `bgSubtle`: `#F4F0E8` (Warm Sandstone nested panels & pills)
- `inkPrimary`: `#0E172E` (Deep Peacock Indigo headings & primary copy)
- `inkSecondary`: `#334155` · `inkMuted`: `#64748B`
- `brandSaffron`: `#F26419` (Radiant Saffron primary CTAs, wave crests & mic focus)
- `brandBlue`: `#2563EB` · `brandEmerald`: `#059669` (`Live AI Ready`, `0 B Audio`, TRAI DND)
- `borderHairline`: `rgba(15, 23, 42, 0.09)` · `borderStrong`: `rgba(15, 23, 42, 0.18)`

### Midnight Bharat (Dark Mode)
- `bgCanvas`: `#050814` (Obsidian Space Indigo with bioluminescent dot matrix)
- `bgSurface`: `rgba(13, 21, 44, 0.80)` (Frosted glassmorphic Bento surface)
- `bgSubtle`: `rgba(23, 36, 72, 0.65)`
- `inkPrimary`: `#F8FAFC` (`>= 14:1` contrast) · `inkSecondary`: `#CBD5E1` (`>= 7:1` contrast)
- `brandSaffron`: `#FF7A33` · `brandBlue`: `#60A5FA` · `brandEmerald`: `#10B981`
- `borderHairline`: `rgba(148, 163, 184, 0.16)`

## 2. Typography Hierarchy (Self-Hosted OFL + 22-Script Indic Fidelity)
- **Editorial Display (`.font-display`):** Self-hosted `@fontsource/instrument-serif` (`clamp(2.6rem, 5.4vw, 4.9rem)`, `line-height: 1.04`, `-0.025em` tracking).
- **Primary UI & Navigation:** Self-hosted `@fontsource/plus-jakarta-sans` (`400 / 500 / 600 / 700`).
- **Telemetry, Waterfalls, SHA-256 & Code (`.font-mono-tabular`):** Self-hosted `@fontsource/jetbrains-mono` with `font-variant-numeric: tabular-nums`.
- **22 Scheduled Indian Scripts:** Google Fonts Noto Indic fallback CSS (`Noto Sans Devanagari`, `Tamil`, `Telugu`, `Bengali`, `Gujarati`, `Gurmukhi`, `Kannada`, `Malayalam`, `Oriya`, `Ol Chiki`, `Noto Nastaliq Urdu`) with `line-height: 1.52` so matras and shirorekha never clip.

## 3. Navigation & Responsive Layout System
- **Sticky Frosted-Glass Top Mega-Navbar (`70px`):** `Products ▾` (6 studios), `Use Cases ▾` (6 verticals), `Pricing`, `Developers`, `Security`, plus live Cloudflare KV status pill, `3D: On / Lite`, `Light / Dark` theme switcher, and saffron `Talk Live` CTA. Zero clunky sidebar on public routes.
- **Responsive Auto-Fit:** Seamlessly adapts across Mobile (`360×800`), Tablet (`768×1024`), Laptop (`1280×720`), Desktop (`1440×900`), and 4K (`1920×1080`) with zero horizontal overflow (`overflow-x: clip`).

## 4. Full-Bleed Self-Hosted Three.js WebGL Acoustics
- Lazy-loaded `AcousticBridgeCanvas` built strictly on bundled `three` (`0` external JS CDNs under strict `script-src 'self'` CSP):
  - Morphs across `idle`, `listening` (real Web Audio `AnalyserNode` FFT reactivity), `translating` (indigo-saffron bridge pulses), and `speaking` (harmonic emerald resonance).
  - Handles `webglcontextlost` / `webglcontextrestored`, pauses when `document.hidden`, honors `prefers-reduced-motion`, and switches cleanly to a smooth Canvas-2D ribbon when `3D: Lite` is enabled.
