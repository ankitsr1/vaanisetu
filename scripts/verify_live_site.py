"""Automated live deployment, HTTP security header, asset, and headless browser verifier."""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

DEFAULT_LIVE_URL = "https://vaanisetu.pages.dev"

REQUIRED_STATIC_ASSETS: tuple[str, ...] = (
    "/favicon.ico",
    "/favicon.png",
    "/og-image.png",
    "/sitemap.xml",
    "/robots.txt",
    "/manifest.json",
    "/assets/branding/vaanisetu_lockup_light.png",
    "/assets/branding/vaanisetu_lockup_dark.png",
    "/assets/branding/vaanisetu_mark_light.png",
    "/assets/branding/vaanisetu_mark_dark.png",
    "/assets/demo_audio/demo_hi_to_ta.wav",
    "/assets/demo_audio/demo_te_to_mr.wav",
    "/assets/demo_audio/demo_ta_to_hi.wav",
    "/assets/phase3_pack_manifest.json",
    "/products/speech-to-speech",
    "/products/document-ai",
    "/products/voice-agents",
    "/products/content-studio",
    "/products/edge",
    "/use-cases",
    "/pricing",
    "/developers",
    "/security",
)

REQUIRED_SECURITY_HEADERS: tuple[str, ...] = (
    "Content-Security-Policy",
    "Strict-Transport-Security",
    "X-Frame-Options",
    "X-Content-Type-Options",
    "Referrer-Policy",
    "Permissions-Policy",
    "Cross-Origin-Embedder-Policy",
    "Cross-Origin-Opener-Policy",
)


def _fetch_url(url: str) -> tuple[int, dict[str, str], bytes]:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) VaaniSetuVerifier/1.0"},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return int(resp.status), {k.lower(): v for k, v in resp.headers.items()}, resp.read()


def verify_http_surface(base_url: str) -> dict[str, Any]:
    """Verify live HTML markers, hardened security headers, and static asset endpoints."""
    clean_base = base_url.rstrip("/")
    status, headers, html_bytes = _fetch_url(f"{clean_base}/")
    if status != 200:
        raise RuntimeError(f"Expected HTTP 200 on {clean_base}/, got {status}")
    html = html_bytes.decode("utf-8")

    for marker in (
        "VaaniSetu",
        "Quantum Mind Network",
        "Ankit Srivastava",
        "favicon.ico",
        "favicon.png",
        "https://vaanisetu.pages.dev",
    ):
        if marker not in html:
            raise AssertionError(f"Missing live HTML marker {marker!r} at {clean_base}/")

    present_headers: dict[str, str] = {}
    for h_name in REQUIRED_SECURITY_HEADERS:
        val = headers.get(h_name.lower())
        if not val:
            raise AssertionError(f"Missing required security header {h_name} at {clean_base}/")
        present_headers[h_name] = val

    asset_sizes: dict[str, int] = {}
    manifest_pack_count = 0
    for ep in REQUIRED_STATIC_ASSETS:
        ep_status, _, body = _fetch_url(f"{clean_base}{ep}")
        if ep_status != 200 or not body:
            raise AssertionError(f"Unexpected response for {clean_base}{ep}: {ep_status}")
        asset_sizes[ep] = len(body)
        if ep.endswith("phase3_pack_manifest.json"):
            doc = json.loads(body.decode("utf-8"))
            packs = doc.get("packs", [])
            manifest_pack_count = len(packs)
            if manifest_pack_count != 17:
                raise AssertionError(f"Expected 17 manifest packs, got {manifest_pack_count}")

    return {
        "base_url": clean_base,
        "html_bytes": len(html_bytes),
        "security_headers": present_headers,
        "asset_count": len(asset_sizes),
        "manifest_pack_count": manifest_pack_count,
    }


def _find_local_chromium_binary() -> str | None:
    candidates = (
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
        "/usr/bin/google-chrome",
    )
    for cand in candidates:
        if Path(cand).is_file():
            return cand
    return None


def verify_headless_browser(base_url: str, *, timeout_ms: int = 35000) -> dict[str, Any]:
    """Run headless Chromium verification asserting zero console/CSP/HTTP errors."""
    from playwright.sync_api import sync_playwright  # noqa: PLC0415

    console_errors: list[str] = []
    page_errors: list[str] = []
    failed_requests: list[str] = []
    bad_responses: list[str] = []
    csp_violations: list[str] = []

    with sync_playwright() as p:
        launch_errors: list[str] = []
        browser = None
        fallback_exe = _find_local_chromium_binary()
        attempts: list[dict[str, Any]] = [
            {"headless": True, "args": ["--no-sandbox", "--disable-gpu-sandbox"]},
        ]
        if fallback_exe:
            attempts.append(
                {
                    "headless": True,
                    "executable_path": fallback_exe,
                    "args": ["--no-sandbox", "--disable-gpu-sandbox"],
                }
            )
        for opts in attempts:
            try:
                browser = p.chromium.launch(**opts)
                break
            except Exception as err:  # noqa: BLE001
                launch_errors.append(str(err).splitlines()[0])
        if browser is None:
            raise RuntimeError(f"Unable to launch headless browser: {'; '.join(launch_errors)}")
        context = browser.new_context(viewport={"width": 1280, "height": 840})
        page = context.new_page()
        page.on(
            "console",
            lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
        )
        page.on("pageerror", lambda err: page_errors.append(str(err)))
        page.on(
            "requestfailed",
            lambda req: failed_requests.append(f"{req.url}: {req.failure}"),
        )
        page.on(
            "response",
            lambda resp: bad_responses.append(f"{resp.status} {resp.url}")
            if resp.status >= 400
            else None,
        )
        page.add_init_script(
            """
            window.__vaaniCspViolations = [];
            document.addEventListener('securitypolicyviolation', (e) => {
                window.__vaaniCspViolations.push(`${e.violatedDirective}: ${e.blockedURI}`);
            });
            """
        )

        page.goto(base_url, wait_until="networkidle", timeout=timeout_ms)
        page.wait_for_timeout(1800)
        title = page.title()
        csp_violations = page.evaluate("() => window.__vaaniCspViolations || []")
        has_web_surface = page.evaluate(
            "() => Boolean(document.querySelector('#root') && "
            "document.querySelector('[data-testid=\"vaanisetu-webgl-canvas\"], "
            "[data-testid=\"vaanisetu-2d-canvas\"], canvas'))"
        )
        context.close()
        browser.close()

    if csp_violations:
        raise AssertionError(f"CSP violations on {base_url}: {csp_violations}")
    if console_errors:
        raise AssertionError(f"Browser console errors on {base_url}: {console_errors}")
    if page_errors:
        raise AssertionError(f"Uncaught page errors on {base_url}: {page_errors}")
    if failed_requests:
        raise AssertionError(f"Failed network requests on {base_url}: {failed_requests}")
    if bad_responses:
        raise AssertionError(f"HTTP >=400 responses on {base_url}: {bad_responses}")
    if "VaaniSetu" not in title:
        raise AssertionError(f"Unexpected page title: {title!r}")
    if not has_web_surface:
        raise AssertionError("VaaniSetu React root or WebGL/2D canvas did not mount")

    return {
        "title": title,
        "web_mounted": has_web_surface,
        "console_errors": 0,
        "csp_violations": 0,
        "bad_responses": 0,
    }


def main(argv: list[str] | None = None) -> int:
    """Verify HTTP endpoints, headers, and headless Chromium runtime against live site."""
    parser = argparse.ArgumentParser(description="Verify live VaaniSetu deployment health and CSP.")
    parser.add_argument("--url", default=DEFAULT_LIVE_URL)
    parser.add_argument("--skip-browser", action="store_true")
    args = parser.parse_args(argv)

    result: dict[str, Any] = {"http": verify_http_surface(args.url)}
    if not args.skip_browser:
        result["browser"] = verify_headless_browser(args.url)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001
        print(f"VERIFICATION FAILED: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
