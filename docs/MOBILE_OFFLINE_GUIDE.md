# VaaniSetu Offline Mobile Guide (Android `.apk` & iOS `.ipa`)

> **© 2026 Quantum Mind Network** · Principal Architect: **Ankit Srivastava** (`ankit.srivastava@quantummindnetwork.com`)  
> Zero Local Android Studio / Xcode / NDK Bloat Required (`< 500 MB` local repo size preserved).

---

## 1. Build Android `.apk` & iOS `.ipa` in Free GitHub Actions CI

1. Initialize Git (if not pushed yet) and push `d:\Projects\Speechtospeech` to a private or public GitHub repository:
   ```powershell
   git init
   git add .
   git commit -m "VaaniSetu v1.0 offline mobile + VC demo release"
   git branch -M main
   git remote add origin https://github.com/<your-username>/vaanisetu.git
   git push -u origin main
   ```
2. Open **GitHub → Actions → VaaniSetu Mobile Offline Builds** (defined in `.github/workflows/build_mobile.yml`, triggered strictly on `v*` release tags or manual `workflow_dispatch`).
3. Download verified public release assets from [`https://github.com/ankitsr1/vaanisetu/releases/latest`](https://github.com/ankitsr1/vaanisetu/releases/latest):
   - **`build-android-apk` (`ubuntu-latest`)** compiles `sherpa_onnx` C++ ARM64 `.so` libraries and outputs **`VaaniSetu-v2.2.0-arm64-v8a.apk`** (plus `armeabi-v7a` and `SHA256SUMS.txt`).
   - **`build-ios-unsigned` (`macos-latest`)** runs `flutter build ios --release --no-codesign` and outputs **`VaaniSetu-v2.2.0-unsigned.ipa`**.
   - **Zero-Config Live Connectivity (`v2.2.0`):** Installed Android & iOS binaries default cleanly to `wss://vaanisetu-api.hukum-ki-tikki.workers.dev` (with Cloudflare KV `/runtime-config.json` self-heal and CGNAT/ULA SSRF parity guards), with **3-Pillar Smart AI Frame™**, **Clean-Text 15–30 DPI Document AI**, **Enterprise Voice Monitoring**, and **QR Bridge Rooms** parity.

---

## 2. 3-Step Android Offline & Airplane-Mode Demo Setup

1. **Install APK:** Download `VaaniSetu-v2.2.0-arm64-v8a.apk` from the GitHub Release onto your Android phone, tap the `.apk`, and allow **Install unknown apps** if prompted.
2. **Download Verified Packs on Wi-Fi:**
   - Open **VaaniSetu → Packs**.
   - Verify **Wi-Fi Only Downloads** is enabled.
   - Tap **Download** on:
     - `Direct 22x22 Indian Translation` (`330.67 MB`, MIT)
     - Your local **Offline Speech Recognition** language pack (`188.44 MB`/lang from `NiranjanYadavIN/indicconformer-sherpa-onnx`)
     - `Fast Offline Voices (Charvi & Satvik · 11 Languages)` (`Oomni/mithi-v1-flash`, Apache-2.0)
   - Every archive is resume-downloaded via HTTP `Range` requests, SHA-256 checksum verified, and safely extracted into app documents storage (`vaanisetu_packs/active/`).
3. **Flip Airplane Mode ON & Translate Offline:**
   - Enable **Airplane Mode** (Wi-Fi & Mobile Data OFF).
   - Return to **Speak**, enable **Private Offline** (`#2A9D8F`), and tap **Speak** or open **Quick Phrases** (`Hospital OPD`, `Auto & Travel`, `Emergency`, `Market & UPI`) for instant `$0` cloud cost translation.

---

## 3. Installing on iPhone (Personal Demo vs Investor TestFlight)

- **Personal iPhone (`$0`):** Sign `VaaniSetu-v2.2.0-unsigned.ipa` cleanly via **AltStore** or **Sideloadly** with your Apple ID (valid for 7-day renewals).
- **VC & Customer Distribution (TestFlight):** Enroll in the **Apple Developer Program (`$99/yr`)**, configure your Distribution Certificate + Provisioning Profile secrets (`APPSTORE_ISSUER_ID`, `APPSTORE_KEY_ID`, `APPSTORE_PRIVATE_KEY`), and distribute a 1-tap public TestFlight link directly to partners' iPhones.

---

## 4. Android System Share Sheet & Highlight-to-Translate (`v2.2.0`)

- **WhatsApp / Files Voice Note Share (`ACTION_SEND` `audio/*`):** Tap **Share → VaaniSetu** on `.ogg`/`.opus`/`.wav`/`.mp3` voice notes to route straight to `/v1/s2s/translate-audio` (`<= 10 MiB`, `<= 120s`, `0 bytes` on server disk) and play 24 kHz translated speech.
- **Instant PDF & Scan Share (`ACTION_SEND` `application/pdf`, `image/*`):** Opens **Docs** with interactive **Source Preview + Bounding-Box Highlights**.
- **System Text Selection (`ACTION_PROCESS_TEXT`):** Select text in any Android app and tap **VaaniSetu** to translate cleanly.
