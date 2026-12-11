"""Phase 29 tests: Edge SEO middleware, Worker failover SSRF, RAM Bridge Rooms & Gate 21."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from backend.api.bridge_rooms import MAX_ROOM_SEATS, BridgeRoomRegistry
from backend.api.ws_stream import create_app
from backend.pipeline.local_rtx_profile import build_mock_runtime
from backend.security.guard import SecurityPolicy
from harness.vaanisetu_eval_harness import VaaniSetuEvalHarness

ROOT_DIR = Path(__file__).resolve().parents[1]
ORIGIN_HEADER = {"Origin": "https://vaanisetu.pages.dev"}


def _node_run(script: str) -> dict[str, Any]:
    node_bin = shutil.which("node")
    assert node_bin is not None, "Node.js 18+ required to verify Cloudflare Workers JS"
    kw: dict[str, Any] = {
        "capture_output": True,
        "text": True,
        "encoding": "utf-8",
        "stdin": subprocess.DEVNULL,
        "timeout": 20,
        "check": False,
    }
    if os.name == "nt":
        kw["creationflags"] = subprocess.CREATE_NO_WINDOW  # type: ignore[attr-defined]
    proc = subprocess.run([node_bin, "--input-type=module", "-e", script], **kw)  # noqa: S603
    assert proc.returncode == 0, proc.stderr + proc.stdout
    return json.loads(proc.stdout.strip())


def test_edge_middleware_rewrites_all_10_routes_and_bypasses_static_assets() -> None:
    mw_uri = (ROOT_DIR / "web_platform" / "functions" / "_middleware.js").as_uri()
    html_sample = (ROOT_DIR / "web_platform" / "index.html").read_text(encoding="utf-8")

    js_probe = (
        f"import {{ ROUTE_META, isHtmlRouteRequest, onRequest, normalizePathname }} "
        f"from {json.dumps(mw_uri)};"
        "class FakeHTMLRewriter {"
        "  constructor() { this.handlers = []; }"
        "  on(sel, h) { this.handlers.push([sel, h]); return this; }"
        "  async transform(resp) {"
        "    await resp.text();"
        "    const rec = {};"
        "    const setMeta = (key) => ({ setAttribute: (_k, v) => { rec[key] = v; } });"
        "    for (const [sel, h] of this.handlers) {"
        "      if (sel === 'title') h.element({ setInnerContent: (v) => { rec.title = v; } });"
        "      else if (sel === 'meta[name=\"description\"]') h.element(setMeta('desc'));"
        "      else if (sel === 'link[rel=\"canonical\"]') h.element(setMeta('canonical'));"
        "      else if (sel === 'meta[property=\"og:title\"]') h.element(setMeta('ogTitle'));"
        "      else if (sel === 'meta[property=\"og:description\"]') h.element(setMeta('ogD'));"
        "      else if (sel === 'meta[property=\"og:url\"]') h.element(setMeta('ogUrl'));"
        "      else if (sel === 'meta[name=\"twitter:title\"]') h.element(setMeta('twT'));"
        "      else if (sel === 'meta[name=\"twitter:description\"]') h.element(setMeta('twD'));"
        "      else if (sel === 'script[type=\"application/ld+json\"]') {"
        "        h.element({ setInnerContent: (v) => { rec.jsonLd = v; } });"
        "      } else if (sel === 'body') {"
        "        h.element({ append: (v) => { rec.noscript = v; } });"
        "      }"
        "    }"
        "    const ct = { 'content-type': 'text/html' };"
        "    return new Response(JSON.stringify(rec), { status: resp.status, headers: ct });"
        "  }"
        "}"
        "globalThis.HTMLRewriter = FakeHTMLRewriter;"
        f"const baseHtml = {json.dumps(html_sample)};"
        "const out = {};"
        "const htmlCt = { status: 200, headers: { 'content-type': 'text/html; charset=utf-8' } };"
        "for (const route of [...Object.keys(ROUTE_META), '/products/opd-prescription']) {"
        "  const res = await onRequest({"
        "    request: new Request('https://vaanisetu.pages.dev' + route),"
        "    next: async () => new Response(baseHtml, htmlCt),"
        "  });"
        "  out[route] = JSON.parse(await res.text());"
        "}"
        "const jsonCt = { status: 200, headers: { 'content-type': 'application/json' } };"
        "const jsonBypass = await onRequest({"
        "  request: new Request('https://vaanisetu.pages.dev/runtime-config.json'),"
        "  next: async () => new Response('{\"ok\":true}', jsonCt),"
        "});"
        "console.log(JSON.stringify({"
        "  routes: out,"
        "  jsonBypass: await jsonBypass.text(),"
        "  trailNorm: normalizePathname('/pricing/'),"
        "  bypassAsset: isHtmlRouteRequest('/assets/app.js'),"
        "}));"
    )

    data = _node_run(js_probe)
    routes = data["routes"]
    assert len(routes) == 12
    assert len({v["title"] for v in routes.values()}) == 12
    assert routes["/products/opd-prescription"]["canonical"].endswith("/products/opd-prescription")
    assert "Smart AI Frame" in routes["/products/smart-frame"]["title"]
    assert "5-Pillar Document AI Studio" in routes["/products/document-ai"]["title"]
    assert (
        routes["/products/document-ai"]["canonical"]
        == "https://vaanisetu.pages.dev/products/document-ai"
    )
    assert (
        routes["/products/voice-agents"]["ogUrl"]
        == "https://vaanisetu.pages.dev/products/voice-agents"
    )
    assert "Quantum Mind Network" in routes["/pricing"]["jsonLd"]
    assert "data-vaanisetu-edge-seo" in routes["/products/edge"]["noscript"]
    assert data["jsonBypass"] == '{"ok":true}'
    assert data["trailNorm"] == "/pricing"
    assert data["bypassAsset"] is False


def test_cf_worker_gateway_multi_origin_failover_and_ssrf_guard() -> None:
    worker_uri = (ROOT_DIR / "deploy" / "cf_worker_gateway" / "src" / "index.js").as_uri()
    js_probe = (
        f"import worker, {{ resolveUpstreamBase }} from {json.dumps(worker_uri)};"
        "const origFetch = globalThis.fetch;"
        "const seen = [];"
        "globalThis.fetch = async (url, init) => {"
        "  seen.push({ url, failoverHdr: init.headers.get('X-VaaniSetu-Failover') || '' });"
        "  if (url.startsWith('https://primary.trycloudflare.com')) {"
        "    return new Response('origin error', { status: 530 });"
        "  }"
        "  return new Response("
        "    JSON.stringify({ status: 'ok', from: 'fallback' }),"
        "    { status: 200, headers: { 'content-type': 'application/json' } }"
        "  );"
        "};"
        "const kv = {"
        "  get: async (k) => ("
        "    k === 'active_backend_ws' ? 'wss://primary.trycloudflare.com'"
        "    : (k === 'fallback_origin_url' ? 'https://cloudrun-l4.example.com' : null)"
        "  ),"
        "};"
        "const postUrl = 'https://vaanisetu-api.hukum-ki-tikki.workers.dev'"
        "  + '/api/v1/studio/translate-text';"
        "const postReq = new Request(postUrl, {"
        "  method: 'POST',"
        "  headers: { Origin: 'https://vaanisetu.pages.dev', 'Content-Type': 'application/json' },"
        "  body: JSON.stringify({ text: 'hello' }),"
        "});"
        "const resp = await worker.fetch(postReq, { VAANISETU_RUNTIME: kv });"
        "const body = await resp.json();"
        "const infoUrl = 'https://vaanisetu-api.hukum-ki-tikki.workers.dev/gateway/info';"
        "const infoResp = await worker.fetch(new Request(infoUrl), { VAANISETU_RUNTIME: kv });"
        "const info = await infoResp.json();"
        "globalThis.fetch = origFetch;"
        "console.log(JSON.stringify({"
        "  status: resp.status,"
        "  cors: resp.headers.get('Access-Control-Allow-Origin'),"
        "  body, seen, info,"
        "  blockedCgnat: resolveUpstreamBase('https://100.64.5.1', 'gw.workers.dev'),"
        "  blockedWorkers: resolveUpstreamBase('https://other.workers.dev', 'gw.workers.dev'),"
        "}));"
    )
    data = _node_run(js_probe)
    assert data["status"] == 200
    assert data["cors"] == "https://vaanisetu.pages.dev"
    assert data["body"] == {"status": "ok", "from": "fallback"}
    assert len(data["seen"]) == 2
    assert data["seen"][1]["url"].startswith("https://cloudrun-l4.example.com")
    assert data["seen"][1]["failoverHdr"] == "1"
    assert data["info"]["fallback_configured"] is True
    assert data["blockedCgnat"] == ""
    assert data["blockedWorkers"] == ""


def test_bridge_room_registry_limits_and_ttl_eviction() -> None:
    reg = BridgeRoomRegistry(max_rooms=2, ttl_sec=60.0, max_seats=MAX_ROOM_SEATS)
    r1 = reg.create_room(title="Room One")
    r2 = reg.create_room(title="Room Two")
    assert reg.normalize_code(r1.room_code.lower()) == r1.room_code
    r3 = reg.create_room(title="Room Three")
    assert reg.get_room(r1.room_code) is None  # LRU evicted when empty
    assert reg.get_room(r2.room_code) is not None
    assert reg.get_room(r3.room_code) is not None


def test_bridge_rooms_o1_group_dedup_voice_flush_seat_cap_and_zero_disk() -> None:
    app = create_app(
        runtime=build_mock_runtime(),
        security_policy=SecurityPolicy(api_key=""),
    )
    with TestClient(app) as client:
        # Reject unknown JSON keys
        bad = client.post(
            "/api/v1/rooms",
            json={"host_name": "Ankit", "extra_inject": 1},
            headers=ORIGIN_HEADER,
        )
        assert bad.status_code == 422

        # Reject untrusted origin
        evil = client.post(
            "/api/v1/rooms",
            json={"host_name": "Evil", "host_lang": "hi"},
            headers={"Origin": "https://evil.attacker.test"},
        )
        assert evil.status_code == 403

        created = client.post(
            "/api/v1/rooms",
            json={"host_name": "Dr. Sharma", "host_lang": "hi", "title": "Lucknow OPD"},
            headers=ORIGIN_HEADER,
        )
        assert created.status_code == 200
        room_data = created.json()
        code = room_data["room_code"]
        assert code.startswith("VS-")
        assert room_data["max_seats"] == 8
        assert room_data["zero_disk_audio"] is True

        # Connect 4 listeners: 2 Hindi + 1 Tamil + 1 Telugu -> only 3 unique languages
        with (
            client.websocket_connect(
                f"/api/v1/rooms/{code}/ws?name=Host&lang=hi", headers=ORIGIN_HEADER
            ) as w_hi1,
            client.websocket_connect(
                f"/api/v1/rooms/{code}/ws?name=Nurse&lang=hi", headers=ORIGIN_HEADER
            ) as w_hi2,
            client.websocket_connect(
                f"/api/v1/rooms/{code}/ws?name=Patient&lang=ta", headers=ORIGIN_HEADER
            ) as w_ta,
            client.websocket_connect(
                f"/api/v1/rooms/{code}/ws?name=Kin&lang=te", headers=ORIGIN_HEADER
            ) as w_te,
        ):
            for s in (w_hi1, w_hi2, w_ta, w_te):
                ready = s.receive_json()
                assert ready["type"] == "room_ready"

            status_resp = client.get(f"/api/v1/rooms/{code}")
            assert status_resp.status_code == 200
            assert status_resp.json()["seat_count"] == 4

            # Broadcast spoken PCM16 audio turn + flush
            w_hi1.send_bytes(b"\x00\x00" * 1600)
            w_hi1.send_json({"type": "flush", "src_lang": "hi", "speak": True})

            turns: dict[str, dict[str, Any]] = {}
            for key, sock in (("hi1", w_hi1), ("hi2", w_hi2), ("ta", w_ta), ("te", w_te)):
                for _ in range(8):
                    pkt = sock.receive_json()
                    if pkt.get("type") == "room_turn":
                        turns[key] = pkt
                        break

            assert len(turns) == 4
            assert turns["ta"]["target_lang"] == "ta"
            assert turns["te"]["target_lang"] == "te"
            assert len(turns["ta"]["audio_wav_b64"]) > 20
            dedup = turns["ta"]["group_dedup_metrics"]
            assert dedup["total_listeners"] == 4
            assert dedup["unique_target_langs"] == 3
            assert dedup["mt_calls_executed"] <= 3
            assert dedup["dedup_saved_calls"] == 1

            # Seats 5..8 allowed, 9th rejected with code 4008
            with (
                client.websocket_connect(
                    f"/api/v1/rooms/{code}/ws?name=S5&lang=mr", headers=ORIGIN_HEADER
                ),
                client.websocket_connect(
                    f"/api/v1/rooms/{code}/ws?name=S6&lang=bn", headers=ORIGIN_HEADER
                ),
                client.websocket_connect(
                    f"/api/v1/rooms/{code}/ws?name=S7&lang=kn", headers=ORIGIN_HEADER
                ),
                client.websocket_connect(
                    f"/api/v1/rooms/{code}/ws?name=S8&lang=ml", headers=ORIGIN_HEADER
                ),
            ):
                closed_code = 0
                try:
                    with client.websocket_connect(
                        f"/api/v1/rooms/{code}/ws?name=S9&lang=hi", headers=ORIGIN_HEADER
                    ) as w9:
                        _ = w9.receive_json()
                        _ = w9.receive_json()
                except Exception as exc:  # noqa: BLE001
                    closed_code = getattr(exc, "code", 0)
                assert closed_code == 4008

        health = client.get("/health").json()
        assert health["persistence"]["audio_bytes_persisted"] == 0


def test_gate_21_edge_seo_and_bridge_rooms(tmp_path: Path) -> None:
    harness = VaaniSetuEvalHarness(
        mode="local", check_links=False, skip_tests=True, output_dir=tmp_path
    )
    res = harness.gate_21_edge_seo_and_bridge_rooms()
    assert res.passed is True, res.details
