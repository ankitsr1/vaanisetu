"""Blueprint architecture, compressed verifier, SQLite checkpoint, and OCR graph tests."""

from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

from backend.agents.graph_engine import AgentGraphRunner, GraphStepResult
from backend.pipeline.document_ai import DocumentAIProcessor
from backend.pipeline.ocr_decision_gate import OcrPipelineGraph
from backend.storage.sqlite_store import VaaniStateStore
from scripts.generate_code_graph import analyze_codebase, render_architecture_markdown
from scripts.verify_all import MAX_ERR_LINES, build_gates_for_scope, run_gate

ROOT = Path(__file__).resolve().parents[1]


def test_agents_and_architecture_md_are_synced_and_cache_friendly() -> None:
    agents_txt = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    arch_txt = (ROOT / "ARCHITECTURE.md").read_text(encoding="utf-8")
    assert "VaaniSetu Engineering Constitution" in agents_txt
    assert "scripts/verify_all.py" in agents_txt
    assert "Zero-Laptop-Storage" in agents_txt
    assert "generated_at" not in arch_txt

    graph = analyze_codebase(ROOT)
    expected_arch = render_architecture_markdown(graph)
    assert arch_txt == expected_arch


def test_verify_all_fail_fast_truncation_and_scope_ordering(tmp_path: Path) -> None:
    fail_script = tmp_path / "noisy_fail.py"
    fail_script.write_text(
        "import sys\nfor i in range(80):\n    print(f'line-{i}')\nsys.exit(2)\n",
        encoding="utf-8",
    )
    res = run_gate("noisy", [sys.executable, str(fail_script)], tmp_path)
    assert res.passed is False
    assert res.exit_code == 2
    tail_lines = res.tail.splitlines()
    assert len(tail_lines) == MAX_ERR_LINES
    assert tail_lines[-1] == "line-79"

    fast_names = [name for name, _cmd, _cwd in build_gates_for_scope("fast")]
    assert fast_names == ["py-ruff", "ast-graph", "no-torch", "web-typecheck", "web-eslint"]


def test_sqlite_pipeline_checkpoint_and_agent_graph_callback(tmp_path: Path) -> None:
    store = VaaniStateStore(tmp_path / "checkpoints.db")
    try:
        for i in range(5):
            store.save_pipeline_checkpoint(
                f"cp_{i}",
                graph_kind="vaani_verify_ocr_dag",
                node_id="slot_b_verify",
                attempt=i + 1,
                status="completed",
                meta={"page": i + 1},
                max_rows=3,
            )
        # Capped at max_rows=3 LRU rows
        retained = [store.get_pipeline_checkpoint(f"cp_{i}") for i in range(5)]
        assert sum(1 for item in retained if item is not None) == 3
        latest = store.get_pipeline_checkpoint("cp_4")
        assert latest is not None
        assert latest["node_id"] == "slot_b_verify"
        assert latest["meta"]["page"] == 5

        events: list[GraphStepResult] = []
        sample_graph = {
            "entry_node_id": "greet",
            "max_turns": 4,
            "nodes": [
                {
                    "node_id": "greet",
                    "kind": "disclosure",
                    "disclosure_text": "VaaniSetu AI helpline recorded.",
                    "transitions": [{"target_node_id": "done", "condition": "always"}],
                },
                {"node_id": "done", "kind": "end", "prompt_template": "Goodbye."},
            ],
        }
        runner = AgentGraphRunner(sample_graph, checkpoint_cb=events.append)
        step1 = runner.step("hello")
        assert step1.node_id == "greet"
        assert len(events) == 1
        assert events[0].next_node_id == "done"
    finally:
        store.close()


def test_ocr_pipeline_graph_bounds_retries_and_runs_in_doc_ai(tmp_path: Path) -> None:
    store = VaaniStateStore(tmp_path / "ocr_dag.db")
    try:
        def _cb(node: str, attempt: int, status: str, meta: dict[str, object]) -> None:
            store.save_pipeline_checkpoint(
                f"ocr_case:{node}",
                graph_kind="vaani_verify_ocr_dag",
                node_id=node,
                attempt=attempt,
                status=status,
                meta=meta,
            )

        dag = OcrPipelineGraph(checkpoint_cb=_cb)
        dag.transition("pre_ocr_triage", meta={"rot": 0})
        dag.transition("primary_ocr")
        dag.transition("slot_b_verify")
        dag.transition("tier2_tile_recovery")
        dag.transition("tier2_tile_recovery")
        with pytest.raises(RuntimeError, match="retry limit"):
            dag.transition("tier2_tile_recovery")
        with pytest.raises(RuntimeError, match="Illegal OCR graph transition"):
            dag.transition("primary_ocr")
        dag.transition("finalized")
        trace = dag.trace_summary()
        assert trace["bounded"] is True
        assert trace["terminal_node"] == "finalized"
        assert store.get_pipeline_checkpoint("ocr_case:finalized") is not None
    finally:
        store.close()

    # Live DocumentAIProcessor run includes deterministic pipeline_graph trace
    img = Image.new("RGB", (600, 320), (246, 248, 252))
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=20)
    draw.text((28, 40), "INCOME TAX DEPARTMENT PAN ABCDE1234F", fill=(15, 23, 42), font=font)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    img.close()

    proc = DocumentAIProcessor(vlm_caller=lambda *_a, **_k: {"text": "", "vlm_fields": {}})
    result = proc.process_document(
        data=buf.getvalue(),
        filename="pan_sample.png",
        target_lang="hi",
        translate=False,
    )
    graph_meta = result.image_quality["pipeline_graph"]
    assert graph_meta["bounded"] is True
    assert graph_meta["terminal_node"] == "finalized"
    assert graph_meta["nodes"][0] == "start"
