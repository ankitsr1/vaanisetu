#!/usr/bin/env python3
"""Fail-fast, token-compressed verification harness wrapper for VaaniSetu loops."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
MAX_ERR_LINES = 35
SUBPROCESS_CREATION_FLAGS = (
    getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if os.name == "nt" else 0
)


@dataclass
class GateResult:
    name: str
    passed: bool
    exit_code: int
    duration_ms: float
    tail: str


def _resolve_exe(name: str) -> str:
    return shutil.which(name) or name


def run_gate(
    name: str,
    cmd: list[str],
    cwd: Path,
    *,
    timeout_sec: float = 360.0,
) -> GateResult:
    """Execute one verification gate without shell expansion and bound error output."""
    t0 = time.perf_counter()
    resolved_cmd = [_resolve_exe(cmd[0]), *cmd[1:]]
    kwargs: dict[str, Any] = {
        "cwd": str(cwd),
        "capture_output": True,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "stdin": subprocess.DEVNULL,
        "shell": False,
        "timeout": timeout_sec,
        "check": False,
    }
    if os.name == "nt":
        kwargs["creationflags"] = SUBPROCESS_CREATION_FLAGS

    try:
        proc = subprocess.run(resolved_cmd, **kwargs)  # noqa: S603
    except subprocess.TimeoutExpired:
        return GateResult(
            name=name,
            passed=False,
            exit_code=124,
            duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            tail=f"Gate '{name}' timed out after {timeout_sec}s.",
        )

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    if proc.returncode == 0:
        return GateResult(name=name, passed=True, exit_code=0, duration_ms=elapsed_ms, tail="")

    combined = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip().splitlines()
    return GateResult(
        name=name,
        passed=False,
        exit_code=int(proc.returncode),
        duration_ms=elapsed_ms,
        tail="\n".join(combined[-MAX_ERR_LINES:]),
    )


def build_gates_for_scope(
    scope: str,
    *,
    pytest_k: str = "",
) -> list[tuple[str, list[str], Path]]:
    """Build cost-ordered gate pipeline stopping at the first failure."""
    npm_exe = "npm.cmd" if os.name == "nt" else "npm"
    npx_exe = "npx.cmd" if os.name == "nt" else "npx"
    flutter_exe = "flutter.bat" if os.name == "nt" else "flutter"
    web_dir = ROOT / "web_platform"

    gates: list[tuple[str, list[str], Path]] = [
        (
            "py-ruff",
            [
                sys.executable,
                "-m",
                "ruff",
                "check",
                "backend",
                "scripts",
                "tests",
                "harness",
                "edge_export",
            ],
            ROOT,
        ),
        ("ast-graph", [sys.executable, "scripts/generate_code_graph.py", "--check"], ROOT),
        (
            "no-torch",
            [
                sys.executable,
                "-c",
                "import sys; sys.modules['torch']=None; import backend.app; print('NO_TORCH_OK')",
            ],
            ROOT,
        ),
    ]

    if scope in ("fast", "frontend", "all"):
        gates.extend(
            [
                ("web-typecheck", [npm_exe, "run", "typecheck"], web_dir),
                ("web-eslint", [npx_exe, "eslint", "src", "--max-warnings", "0"], web_dir),
            ]
        )

    if scope in ("frontend", "all"):
        gates.extend(
            [
                ("web-vitest", [npx_exe, "vitest", "run"], web_dir),
                ("web-build", [npm_exe, "run", "build"], web_dir),
                ("web-audit", [npm_exe, "audit", "--omit=dev"], web_dir),
            ]
        )

    if scope in ("backend", "all"):
        pytest_cmd = [sys.executable, "-m", "pytest", "-W", "error", "-q"]
        if pytest_k.strip():
            pytest_cmd.extend(["-k", pytest_k.strip()])
        gates.append(("py-pytest", pytest_cmd, ROOT))

    if scope == "all":
        gates.extend(
            [
                (
                    "harness-28",
                    [
                        sys.executable,
                        "-m",
                        "harness.vaanisetu_eval_harness",
                        "--mode",
                        "local",
                        "--check-links",
                        "--skip-tests",
                    ],
                    ROOT,
                ),
                ("flutter-analyze", [flutter_exe, "analyze", "app_mobile_web"], ROOT),
                ("node-mcp", ["node", "--check", "packages/vaanisetu-mcp/src/server.mjs"], ROOT),
                (
                    "node-worker",
                    ["node", "--check", "deploy/cf_worker_gateway/src/index.js"],
                    ROOT,
                ),
                (
                    "node-web-rc",
                    ["node", "--check", "web_platform/functions/runtime-config.json.js"],
                    ROOT,
                ),
                (
                    "node-mob-rc",
                    ["node", "--check", "app_mobile_web/functions/runtime-config.json.js"],
                    ROOT,
                ),
            ]
        )

    return gates


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Fail-fast compressed verification wrapper for VaaniSetu."
    )
    parser.add_argument(
        "--scope",
        choices=["fast", "backend", "frontend", "all"],
        default="fast",
    )
    parser.add_argument(
        "--pytest-k",
        default="",
        help="Optional -k expression for targeted pytest.",
    )
    parser.add_argument("--compact", action="store_true", help="Emit single-line JSON.")
    args = parser.parse_args(argv)

    t_all = time.perf_counter()
    results: list[GateResult] = []
    for name, cmd, cwd in build_gates_for_scope(args.scope, pytest_k=args.pytest_k):
        if not cwd.exists():
            continue
        res = run_gate(name, cmd, cwd)
        results.append(res)
        if not res.passed:
            break

    all_passed = all(r.passed for r in results)
    payload = {
        "status": "PASS" if all_passed else "FAIL",
        "scope": args.scope,
        "gates_run": len(results),
        "duration_ms": round((time.perf_counter() - t_all) * 1000.0, 2),
        "failed_gate": next((r.name for r in results if not r.passed), None),
        "failures": [asdict(r) for r in results if not r.passed],
    }
    print(json.dumps(payload, indent=None if args.compact else 2, ensure_ascii=False))
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
