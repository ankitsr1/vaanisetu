"""Cross-project Python package & Ollama audit for VaaniSetu Phase 14 Document AI."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
PROJECTS_ROOT = Path(r"D:\Projects")
OUTPUT_PATH = ROOT_DIR / "benchmarks" / "package_audit_report.json"
SUBPROCESS_FLAGS = 0x08000000 if os.name == "nt" else 0

TARGET_PACKAGES: tuple[str, ...] = (
    "pymupdf",
    "pypdf",
    "pillow",
    "opencv-python-headless",
    "opencv-python",
    "rapidocr-onnxruntime",
    "docling",
    "python-docx",
    "openpyxl",
    "python-pptx",
    "sentence-transformers",
    "lancedb",
    "bitsandbytes",
    "transformers",
    "torch",
    "ctranslate2",
    "onnxruntime",
    "paddleocr",
    "vllm",
    "openai",
    "httpx",
)


def _find_python_envs() -> list[tuple[str, Path]]:
    envs: list[tuple[str, Path]] = [("active_python", Path(sys.executable))]
    seen_resolved = {Path(sys.executable).resolve()}

    if PROJECTS_ROOT.is_dir():
        for proj in sorted(PROJECTS_ROOT.iterdir()):
            if not proj.is_dir():
                continue
            for venv_name in (".venv", "venv", "env", ".env"):
                for py_rel in (
                    Path("Scripts") / "python.exe",
                    Path("bin") / "python",
                    Path("python.exe"),
                ):
                    candidate = proj / venv_name / py_rel
                    if candidate.is_file():
                        resolved = candidate.resolve()
                        if resolved not in seen_resolved:
                            seen_resolved.add(resolved)
                            envs.append((f"{proj.name}/{venv_name}", candidate))
    return envs


def _probe_env(py_exe: Path) -> dict[str, Any]:
    probe_code = (
        "import json, importlib.metadata as m, sys; "
        f"pkgs = {list(TARGET_PACKAGES)!r}; "
        "found = {}; "
        "\nfor p in pkgs:\n"
        "  try:\n"
        "    found[p] = m.version(p)\n"
        "  except Exception:\n"
        "    pass\n"
        "print(json.dumps({'python': sys.version.split()[0], 'packages': found}))"
    )
    try:
        proc = subprocess.run(
            [str(py_exe), "-c", probe_code],
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=15,
            creationflags=SUBPROCESS_FLAGS,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            data = json.loads(proc.stdout.strip().splitlines()[-1])
            data["ok"] = True
            return data
        return {"ok": False, "error": proc.stderr.strip() or f"rc={proc.returncode}"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}


def _inspect_ollama() -> dict[str, Any]:
    exe_candidates = [
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe",
        Path("/usr/local/bin/ollama"),
    ]
    ollama_path = next((str(p) for p in exe_candidates if p.is_file()), "")
    manifests_dir = Path.home() / ".ollama" / "models" / "manifests"
    local_models: list[str] = []
    if manifests_dir.is_dir():
        for root, _, files in os.walk(manifests_dir):
            for fname in files:
                rel = Path(root, fname).relative_to(manifests_dir)
                parts = rel.parts
                if len(parts) >= 3:
                    local_models.append(f"{parts[-2]}:{parts[-1]}")
    return {
        "installed": bool(ollama_path),
        "executable": ollama_path,
        "pulled_models": sorted(set(local_models)),
    }


def main() -> int:
    envs = _find_python_envs()
    env_reports: dict[str, Any] = {}
    aggregated: dict[str, list[str]] = {pkg: [] for pkg in TARGET_PACKAGES}

    for label, py_exe in envs:
        res = _probe_env(py_exe)
        res["path"] = str(py_exe)
        env_reports[label] = res
        for pkg, ver in res.get("packages", {}).items():
            aggregated.setdefault(pkg, []).append(f"{label}=={ver}")

    recommendations = {
        "core_install_active": [
            "pymupdf",
            "pypdf",
            "opencv-python-headless",
            "rapidocr-onnxruntime",
            "python-docx",
            "openpyxl",
            "python-pptx",
            "httpx",
        ],
        "external_service_only": {
            "glm-ocr:q8_0": (
                "Ollama HTTP :11434/v1 (~1.8 GB VRAM; co-exists on 8 GB RTX 4060)"
            ),
            "PaddleOCR-VL-1.8": (
                "External vLLM :8001/v1 (avoid paddlepaddle Windows DLL clash with torch/ct2)"
            ),
        },
        "isolated_optional": {
            "docling": "Lazy import only; use pure-Python Office + PyMuPDF router when absent",
            "sentence-transformers / EVIE-4.5B": (
                "Keep outside live uvicorn S2S worker (8 GB VRAM budget)"
            ),
        },
    }

    report = {
        "projects_scanned_root": str(PROJECTS_ROOT),
        "envs_found": len(envs),
        "environments": env_reports,
        "package_presence": aggregated,
        "ollama": _inspect_ollama(),
        "recommendations": recommendations,
    }
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
