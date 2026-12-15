"""Full-Site Multi-Viewport Responsive, Accessibility, Security & Live Desk Playwright Audit."""

from __future__ import annotations

import argparse
import json
from typing import Any

from playwright.sync_api import ConsoleMessage, Page, sync_playwright

try:
    from scripts.verify_live_site import _is_backend_probe_url
except ImportError:
    from verify_live_site import _is_backend_probe_url

PUBLIC_ROUTES: tuple[str, ...] = (
    "/",
    "/products/speech-to-speech",
    "/products/document-ai",
    "/products/opd-prescription",
    "/products/voice-agents",
    "/products/content-studio",
    "/products/smart-frame",
    "/pricing",
    "/partners",
    "/developers",
    "/security",
    "/use-cases",
)
VIEWPORTS: tuple[int, ...] = (360, 390, 768, 1024, 1280, 1440)


def _attach_page_guards(
    page: Page,
    *,
    allow_offline_backend: bool,
) -> tuple[list[str], list[str], list[str], list[str], Any]:
    """Attach console, pageerror, CSP, and network failure guards and return cleanup fn."""
    consoles: list[str] = []
    page_errs: list[str] = []
    failed_reqs: list[str] = []
    bad_resps: list[str] = []

    def _on_console(msg: ConsoleMessage) -> None:
        if msg.type not in ("warning", "error"):
            return
        if msg.type == "warning" and "GL Driver Message" in msg.text:
            return
        loc_url = str((getattr(msg, "location", None) or {}).get("url", ""))
        if (
            allow_offline_backend
            and msg.text.startswith("Failed to load resource:")
            and (_is_backend_probe_url(loc_url) or not loc_url)
        ):
            return
        consoles.append(f"{msg.type}:{msg.text}")

    def _on_pageerror(exc: Exception) -> None:
        page_errs.append(str(exc))

    def _on_requestfailed(req: Any) -> None:
        if req.failure == "net::ERR_ABORTED":
            return
        if allow_offline_backend and _is_backend_probe_url(req.url):
            return
        failed_reqs.append(f"{req.url}: {req.failure}")

    def _on_response(resp: Any) -> None:
        if resp.status < 400 or (allow_offline_backend and _is_backend_probe_url(resp.url)):
            return
        bad_resps.append(f"{resp.status} {resp.url}")

    page.on("console", _on_console)
    page.on("pageerror", _on_pageerror)
    page.on("requestfailed", _on_requestfailed)
    page.on("response", _on_response)

    def _detach() -> None:
        page.remove_listener("console", _on_console)
        page.remove_listener("pageerror", _on_pageerror)
        page.remove_listener("requestfailed", _on_requestfailed)
        page.remove_listener("response", _on_response)

    return consoles, page_errs, failed_reqs, bad_resps, _detach


def run_audit(
    base_url: str,
    *,
    themes: tuple[str, ...] = ("light", "dark"),
    allow_offline_backend: bool = False,
) -> int:
    clean_base = base_url.rstrip("/")
    failures: list[str] = []
    report: list[dict[str, Any]] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"],
        )

        # 1. Verify Voice Agents URL PII stripping + Live Telephony Desk branding & masking
        pii_ctx = browser.new_context(
            viewport={"width": 1280, "height": 900},
            permissions=["microphone"],
        )
        pii_page = pii_ctx.new_page()
        pii_consoles, pii_errs, pii_reqs, pii_resps, detach_pii = _attach_page_guards(
            pii_page, allow_offline_backend=allow_offline_backend
        )
        pii_page.goto(
            f"{clean_base}/products/voice-agents?prefill_name=Rajesh%20Sharma&vertical=bfsi",
            wait_until="load",
            timeout=35000,
        )
        pii_page.wait_for_selector('[data-testid="desk-mode-browser"]', timeout=15000)
        pii_page.wait_for_timeout(400)
        final_search = pii_page.evaluate("() => window.location.search")
        body_text = pii_page.locator("body").inner_text()
        if final_search != "":
            failures.append(f"URL PII query string leaked after mount: {final_search!r}")
        if "VC Interactive" in body_text or "Phone Simulator" in body_text:
            failures.append("Stale VC/Simulator copy found on /products/voice-agents")
        if "VaaniSetu Live Telephony Desk" not in body_text:
            failures.append("Missing VaaniSetu Live Telephony Desk heading")

        # Interactive check: Browser Call mode + DPDP masked dialing + Preset switch + DTMF 0
        pii_page.get_by_test_id("desk-mode-browser").click()
        for digit in ("9", "8", "9", "9", "3", "4", "6", "1", "8", "3"):
            pii_page.get_by_test_id(f"desk-dtmf-key-{digit}").click()
        dial_val = pii_page.get_by_test_id("desk-dialed-number-display").input_value()
        if "9899346183" in dial_val or "6183" not in dial_val:
            failures.append(f"Expected DPDP-masked dial value ending 6183, got {dial_val!r}")
        pii_page.get_by_test_id("desk-dialed-clear-btn").click()

        pii_page.get_by_test_id("desk-preset-ecommerce_cod_ndr").click()
        pii_page.get_by_test_id("desk-call-toggle-btn").click()
        pii_page.wait_for_timeout(900)
        pii_page.get_by_test_id("desk-dtmf-key-0").click()
        pii_page.wait_for_timeout(200)
        status_txt = pii_page.get_by_test_id("desk-call-status-pill").inner_text()
        if "Escalated to Human" not in status_txt:
            failures.append("DTMF 0 did not transition to Escalated to Human")
        if pii_consoles or pii_errs or pii_reqs or pii_resps:
            failures.append(
                f"Runtime err on voice-agents: console={pii_consoles} page={pii_errs} "
                f"req={pii_reqs} resp={pii_resps}"
            )
        detach_pii()
        pii_ctx.close()

        # 2. Multi-route x Multi-viewport x Multi-theme layout & error sweep
        for width in VIEWPORTS:
            ctx = browser.new_context(viewport={"width": width, "height": 900})
            page = ctx.new_page()
            for route in PUBLIC_ROUTES:
                consoles, page_errs, failed_reqs, bad_resps, detach = _attach_page_guards(
                    page, allow_offline_backend=allow_offline_backend
                )
                page.goto(f"{clean_base}{route}", wait_until="load", timeout=35000)
                page.wait_for_selector("main, #root > *", timeout=15000)
                page.wait_for_timeout(350)

                for theme in themes:
                    cur = page.evaluate(
                        "() => document.documentElement.getAttribute('data-theme') || 'light'"
                    )
                    if cur != theme:
                        page.get_by_test_id("toggle-theme-btn").click()
                        page.wait_for_timeout(120)

                    check = page.evaluate("""() => {
                        const docEl = document.documentElement;
                        const overflow = Math.max(0, docEl.scrollWidth - window.innerWidth);
                        const els = Array.from(
                            document.querySelectorAll('header a, header button')
                        );
                        const clipped = els.filter(el => {
                            const r = el.getBoundingClientRect();
                            return r.width > 0 && (r.right > window.innerWidth + 1 || r.left < -1);
                        }).length;
                        const hasBacktick = (document.body.innerText || '').includes('`');
                        return { overflow, clipped, hasBacktick };
                    }""")
                    if check["overflow"] > 0:
                        failures.append(f"{theme}@{width} {route}: overflow={check['overflow']}px")
                    if check["clipped"] > 0:
                        failures.append(f"{theme}@{width} {route}: clipped={check['clipped']}")
                    if check["hasBacktick"]:
                        failures.append(f"{theme}@{width} {route}: literal backtick in body")
                    report.append({"route": route, "theme": theme, "width": width, **check})

                # Reset back to light before next route navigation
                if "dark" in themes and "light" in themes:
                    cur = page.evaluate(
                        "() => document.documentElement.getAttribute('data-theme') || 'light'"
                    )
                    if cur != "light":
                        page.get_by_test_id("toggle-theme-btn").click()
                        page.wait_for_timeout(80)

                if consoles or page_errs or failed_reqs or bad_resps:
                    failures.append(
                        f"@{width} {route}: console={consoles} page={page_errs} "
                        f"req={failed_reqs} resp={bad_resps}"
                    )
                detach()
            ctx.close()
        browser.close()

    print(
        json.dumps(
            {
                "base_url": clean_base,
                "checks": len(report),
                "passed": len(failures) == 0,
                "failures": failures,
            },
            indent=2,
        )
    )
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="https://vaanisetu.pages.dev")
    parser.add_argument("--allow-offline-backend", action="store_true")
    args = parser.parse_args()
    return run_audit(args.base_url, allow_offline_backend=args.allow_offline_backend)


if __name__ == "__main__":
    raise SystemExit(main())
