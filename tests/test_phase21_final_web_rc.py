"""Phase 21 Final Web RC tests: Agent delete/dedup, Indian lexicon, Clause-1 split & v1.9.0."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from backend.agents.agent_store import SEEDED_TEMPLATE_IDS, AgentStore
from backend.api.preferences import PreferencesStore
from backend.api.ws_stream import create_app
from backend.pipeline.clause_chunker import split_streaming_clauses
from backend.pipeline.local_rtx_profile import build_mock_runtime
from backend.pipeline.register_agent import normalize_indian_asr_text
from backend.storage.sqlite_store import VaaniStateStore


def test_agent_dedup_and_delete_sqlite_persistence(tmp_path: Path) -> None:
    db_file = tmp_path / "vaani_phase21.db"
    st1 = VaaniStateStore(db_file)
    agents1 = AgentStore(state_store=st1)

    first = agents1.auto_build_agent(
        description="Lucknow hospital OPD appointment booking desk",
        language="hi",
    )
    second = agents1.auto_build_agent(
        description="  Lucknow   hospital OPD appointment booking desk ",
        language="hi",
    )
    assert first["agent_id"] == second["agent_id"]
    custom_rows = [a for a in agents1.list_agents() if a["agent_id"] not in SEEDED_TEMPLATE_IDS]
    assert len(custom_rows) == 1
    assert custom_rows[0]["is_template"] is False

    # Seed duplicate raw row directly in SQLite and verify startup deduplication clears it
    st1.save_agent({**first, "agent_id": "agent_dup_old", "updated_at": 1.0})
    agents_reloaded = AgentStore(state_store=VaaniStateStore(db_file))
    reloaded_ids = [a["agent_id"] for a in agents_reloaded.list_agents()]
    assert "agent_dup_old" not in reloaded_ids
    assert first["agent_id"] in reloaded_ids

    assert agents_reloaded.delete_agent(first["agent_id"]) is True
    assert first["agent_id"] not in {a["agent_id"] for a in agents_reloaded.list_agents()}


def test_agent_delete_endpoint_protects_seeded_templates_and_cors() -> None:
    app = create_app(runtime=build_mock_runtime())
    client = TestClient(app)

    cors_preflight = client.options(
        "/api/v1/agents/custom_id",
        headers={
            "Origin": "https://vaanisetu.pages.dev",
            "Access-Control-Request-Method": "DELETE",
        },
    )
    assert cors_preflight.status_code == 200
    assert "DELETE" in cors_preflight.headers.get("access-control-allow-methods", "")

    seeded = client.delete("/api/v1/agents/agent_hospital_opd")
    assert seeded.status_code == 400
    assert "cannot be deleted" in seeded.json()["detail"].lower()

    created = client.post(
        "/api/v1/agents/auto-build",
        json={"description": "Jaipur tourism helpline concierge", "language": "hi"},
    )
    assert created.status_code == 200
    aid = created.json()["agent"]["agent_id"]

    deleted = client.delete(f"/api/v1/agents/{aid}")
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True

    missing = client.delete(f"/api/v1/agents/{aid}")
    assert missing.status_code == 404


def test_indian_phonetic_normalizer_fixes_city_and_domain_slips() -> None:
    res = normalize_indian_asr_text(
        "confirmed my irctc ticket from Knpoor to Chenai and Banglore using upi",
        detected_lang="en",
    )
    assert "Kanpur" in res
    assert "Chennai" in res
    assert "Bengaluru" in res
    assert "UPI" in res
    assert "IRCTC" in res

    knpo_res = normalize_indian_asr_text(
        "confirmed my railway ticket from Knpo to Chennai",
        detected_lang="en",
    )
    assert "Kanpur" in knpo_res

    hi_untouched = normalize_indian_asr_text("नमस्ते कानपुर", detected_lang="hi")
    assert hi_untouched == "नमस्ते कानपुर"


def test_unpunctuated_clause_chunker_first_max_words_split() -> None:
    chunks = split_streaming_clauses(
        "hoshangabad mawat tirkaan ulloor kalai vadivam alad vinay",
        first_max_chars=12,
        next_max_chars=44,
        first_max_words=3,
    )
    assert len(chunks) >= 2
    assert len(chunks[0].split()) <= 3


def test_preferences_v2_schema_migrates_legacy_transcribe() -> None:
    st = VaaniStateStore(":memory:")
    st.put_preference(
        "returning_web",
        {
            "client_id": "returning_web",
            "default_output_lang": "ta",
            "asr_mode": "transcribe",
        },
    )
    prefs = PreferencesStore(state_store=st)
    migrated = prefs.get("returning_web")
    assert migrated["asr_mode"] == "translate"
    assert migrated["prefs_schema_version"] == 2
