"""Codebase Dependency Graph & Circular-Import Detector for VaaniSetu.

Parses Python AST imports (`backend/`, `harness/`, `scripts/`, `edge_export/`) and
Dart package-relative imports (`app_mobile_web/lib/`) without executing user code,
computes fan-in / fan-out blast radius, detects circular dependencies, and writes
`benchmarks/codebase_graph.json`.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
PY_SCAN_DIRS = ("backend", "harness", "scripts", "edge_export")
DART_SCAN_DIR = Path("app_mobile_web/lib")
DEFAULT_OUT_PATH = ROOT_DIR / "benchmarks" / "codebase_graph.json"
DEFAULT_ARCH_MD_PATH = ROOT_DIR / "ARCHITECTURE.md"

_DART_IMPORT_RE = re.compile(
    r"""^\s*(?:import|export|part)\s+['"]([^'"]+)['"]([^;]*)""",
    re.MULTILINE,
)


def _py_module_name(path: Path, repo_root: Path) -> str:
    rel = path.relative_to(repo_root).with_suffix("")
    parts = list(rel.parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _resolve_py_imports(source: str, module_name: str, known_modules: set[str]) -> list[str]:
    tree = ast.parse(source, filename=module_name)
    deps: set[str] = set()
    pkg_parts = module_name.split(".")[:-1]

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                target = alias.name
                while target:
                    if target in known_modules and target != module_name:
                        deps.add(target)
                        break
                    if "." not in target:
                        break
                    target = target.rsplit(".", 1)[0]
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level > 0:
                up = pkg_parts[: max(0, len(pkg_parts) - (node.level - 1))]
                full_base = ".".join([*up, base] if base else up)
            else:
                full_base = base
            candidates = [full_base]
            if full_base:
                candidates.extend(f"{full_base}.{alias.name}" for alias in node.names)
            for cand in candidates:
                probe = cand
                while probe:
                    if probe in known_modules and probe != module_name:
                        deps.add(probe)
                        break
                    if "." not in probe:
                        break
                    probe = probe.rsplit(".", 1)[0]
    return sorted(deps)


def _tarjan_cycles(nodes: list[str], edges: dict[str, list[str]]) -> list[list[str]]:
    index = 0
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    cycles: list[list[str]] = []

    def strongconnect(v: str) -> None:
        nonlocal index
        indices[v] = index
        lowlink[v] = index
        index += 1
        stack.append(v)
        on_stack.add(v)

        for w in edges.get(v, []):
            if w not in indices:
                strongconnect(w)
                lowlink[v] = min(lowlink[v], lowlink[w])
            elif w in on_stack:
                lowlink[v] = min(lowlink[v], indices[w])

        if lowlink[v] == indices[v]:
            scc: list[str] = []
            while True:
                w = stack.pop()
                on_stack.remove(w)
                scc.append(w)
                if w == v:
                    break
            if len(scc) > 1 or (scc and scc[0] in edges.get(scc[0], [])):
                cycles.append(sorted(scc))

    for n in sorted(nodes):
        if n not in indices:
            strongconnect(n)
    return cycles


def analyze_codebase(repo_root: Path = ROOT_DIR) -> dict[str, Any]:
    """Build full Python + Dart dependency graph, cycles, and blast-radius telemetry."""
    py_files: list[Path] = []
    for folder in PY_SCAN_DIRS:
        base = repo_root / folder
        if base.is_dir():
            py_files.extend(
                p for p in sorted(base.rglob("*.py")) if "__pycache__" not in p.parts
            )

    py_modules: dict[str, Path] = {_py_module_name(p, repo_root): p for p in py_files}
    known_py = set(py_modules.keys())
    py_edges: dict[str, list[str]] = {}
    py_reverse: dict[str, list[str]] = defaultdict(list)

    for mod, path in py_modules.items():
        src = path.read_text(encoding="utf-8")
        deps = _resolve_py_imports(src, mod, known_py)
        py_edges[mod] = deps
        for dep in deps:
            py_reverse[dep].append(mod)

    py_cycles = _tarjan_cycles(list(py_modules.keys()), py_edges)

    # Identify unreferenced backend modules (ignoring package __init__ & app entrypoints)
    entrypoint_allow = {
        "backend",
        "backend.app",
        "backend.api",
        "backend.core",
        "backend.edge",
        "backend.pipeline",
        "backend.security",
        "backend.storage",
        "backend.agents",
        "backend.pipeline.local_rtx_profile",
    }
    unreferenced_backend = sorted(
        mod
        for mod in py_modules
        if mod.startswith("backend.")
        and not py_reverse.get(mod)
        and mod not in entrypoint_allow
        and py_modules[mod].name != "__init__.py"
    )

    dart_root = repo_root / DART_SCAN_DIR
    dart_files: list[Path] = sorted(dart_root.rglob("*.dart")) if dart_root.is_dir() else []
    dart_nodes = {p.relative_to(dart_root).as_posix(): p for p in dart_files}
    dart_edges: dict[str, list[str]] = {}
    dart_reverse: dict[str, list[str]] = defaultdict(list)

    for rel, path in dart_nodes.items():
        src = path.read_text(encoding="utf-8")
        deps: set[str] = set()
        for target, tail in _DART_IMPORT_RE.findall(src):
            if target.startswith(("dart:", "package:")) or "if (" in tail or "if(" in tail:
                continue
            resolved = (path.parent / target).resolve()
            try:
                rel_dep = resolved.relative_to(dart_root.resolve()).as_posix()
                if rel_dep in dart_nodes and rel_dep != rel:
                    deps.add(rel_dep)
            except ValueError:
                continue
        dart_edges[rel] = sorted(deps)
        for dep in deps:
            dart_reverse[dep].append(rel)

    dart_cycles = _tarjan_cycles(list(dart_nodes.keys()), dart_edges)

    top_fan_in = sorted(
        [
            {"module": mod, "fan_in": len(callers), "fan_out": len(py_edges.get(mod, []))}
            for mod, callers in py_reverse.items()
        ],
        key=lambda item: (-int(item["fan_in"]), str(item["module"])),
    )[:15]

    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "python": {
            "module_count": len(py_modules),
            "edge_count": sum(len(v) for v in py_edges.values()),
            "cycles": py_cycles,
            "cycle_count": len(py_cycles),
            "unreferenced_backend_modules": unreferenced_backend,
            "top_fan_in": top_fan_in,
            "edges": py_edges,
        },
        "dart": {
            "module_count": len(dart_nodes),
            "edge_count": sum(len(v) for v in dart_edges.values()),
            "cycles": dart_cycles,
            "cycle_count": len(dart_cycles),
            "edges": dart_edges,
        },
        "clean": len(py_cycles) == 0 and len(dart_cycles) == 0,
    }


def render_architecture_markdown(graph: dict[str, Any]) -> str:
    """Render deterministic, timestamp-free ARCHITECTURE.md from AST dependency telemetry."""
    py = graph["python"]
    dart = graph["dart"]
    edges: dict[str, list[str]] = py["edges"]
    layers: dict[str, list[str]] = defaultdict(list)
    for mod in sorted(edges):
        parts = mod.split(".")
        layer = ".".join(parts[:2]) if parts[0] == "backend" and len(parts) > 1 else parts[0]
        layers[layer].append(mod)

    lines = [
        "# ARCHITECTURE.md — VaaniSetu Dependency & Module Map",
        "",
        "Auto-generated deterministically from `scripts/generate_code_graph.py`.",
        "Timestamps are omitted intentionally so prompt prefix caches stay warm across turns.",
        "",
        "## AST Graph Health Summary",
        "",
        "| Plane | Modules | Directed Edges | Import Cycles | Status |",
        "| --- | ---: | ---: | ---: | --- |",
        (
            f"| Python (`backend/`, `harness/`, `scripts/`, `edge_export/`) "
            f"| {py['module_count']} | {py['edge_count']} | {py['cycle_count']} "
            f"| {'ACYCLIC' if py['cycle_count'] == 0 else 'CYCLES_DETECTED'} |"
        ),
        (
            f"| Dart (`app_mobile_web/lib/`, frozen mobile baseline) "
            f"| {dart['module_count']} | {dart['edge_count']} | {dart['cycle_count']} "
            f"| {'ACYCLIC' if dart['cycle_count'] == 0 else 'CYCLES_DETECTED'} |"
        ),
        "",
        "## Unreferenced Backend Modules",
        "",
    ]
    unref = py.get("unreferenced_backend_modules") or []
    lines.append(f"- `{', '.join(unref)}`" if unref else "- None (`0` orphaned backend modules).")
    lines.extend([
        "",
        "## Highest Fan-In Core Modules",
        "",
        "| Module | Fan-In Callers | Fan-Out Imports |",
        "| --- | ---: | ---: |",
    ])
    for item in py.get("top_fan_in", [])[:15]:
        lines.append(f"| `{item['module']}` | {item['fan_in']} | {item['fan_out']} |")

    lines.extend([
        "",
        "## Backend & Tooling Layer Inventory",
        "",
    ])
    for layer_name in sorted(layers):
        mods = layers[layer_name]
        lines.append(f"- **`{layer_name}` ({len(mods)}):** " + ", ".join(f"`{m}`" for m in mods))

    lines.extend([
        "",
        "## Web 3D & Blender `.glb` Optimization Policy",
        "",
        "- Keep tracked repo size `<= 15 MB` (`Gate 1`) and Smart Frame components `< 300` lines.",
        "- Compress any Blender Smart AI Frame `.glb` below `350 KB` before committing:",
        "  ```bash",
        "  npx @gltf-transform/cli optimize smart-frame-raw.glb \\",
        "    web_platform/public/models/smart-frame-opt.glb \\",
        "    --compress draco --texture-compress ktx2 --texture-size 1024",
        "  ```",
        "",
    ])
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate & audit VaaniSetu codebase graph.")
    parser.add_argument("--output", default=str(DEFAULT_OUT_PATH))
    parser.add_argument("--architecture", default=str(DEFAULT_ARCH_MD_PATH))
    parser.add_argument("--skip-arch", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)

    graph = analyze_codebase(ROOT_DIR)
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(graph, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    arch_written = ""
    if not args.skip_arch:
        arch_path = Path(args.architecture)
        arch_text = render_architecture_markdown(graph)
        if not arch_path.exists() or arch_path.read_text(encoding="utf-8") != arch_text:
            arch_path.write_text(arch_text, encoding="utf-8")
        arch_written = str(arch_path)
    summary = {
        "python_modules": graph["python"]["module_count"],
        "python_cycles": graph["python"]["cycle_count"],
        "dart_modules": graph["dart"]["module_count"],
        "dart_cycles": graph["dart"]["cycle_count"],
        "unreferenced_backend": graph["python"]["unreferenced_backend_modules"],
        "clean": graph["clean"],
        "output": str(out_path),
        "architecture": arch_written,
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0 if graph["clean"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
