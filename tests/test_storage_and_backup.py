"""Tests for Step 0 HF Hub / R2 stores, 5 TB Drive archival backup, and router parity."""

from __future__ import annotations

import hashlib
import json
import tarfile
from pathlib import Path
from typing import Any

import pytest

from backend.api.pack_catalog import PackCatalog
from backend.edge.hardware_router import DeviceTelemetry, HardwareRouter
from backend.storage.hf_store import HuggingFacePackStore
from backend.storage.r2_store import R2PackStore, is_r2_configured, resolve_pack_store
from edge_export.verify_edge_asr import sha256_file
from scripts.backup_to_gdrive import (
    DailyQuotaExceededError,
    enforce_archive_license,
    load_backup_state,
    pack_samples_into_webdataset_shards,
    resolve_archive_languages,
    run_backup,
    save_backup_state,
    verify_backup_manifest,
)
from scripts.publish_packs_to_hf import MT_CT2_SLUGS, publish_packs_to_hf


class _FakeHfApi:
    def __init__(self, role: str = "write") -> None:
        self.role = role
        self.repos: list[tuple[str, bool]] = []
        self.uploads: dict[str, bytes] = {}

    def whoami(self, token: str | None = None) -> dict[str, Any]:
        _ = token
        if self.role == "fineGrained_ro":
            return {
                "auth": {
                    "accessToken": {
                        "role": "fineGrained",
                        "fineGrained": {
                            "scoped": [{"permissions": ["repo.content.read", "repo.access.read"]}]
                        },
                    }
                }
            }
        if self.role == "fineGrained_rw":
            return {
                "auth": {
                    "accessToken": {
                        "role": "fineGrained",
                        "fineGrained": {"scoped": [{"permissions": ["repo.write"]}]},
                    }
                }
            }
        return {"auth": {"accessToken": {"role": self.role}}}

    def create_repo(
        self,
        *,
        repo_id: str,
        repo_type: str = "model",
        private: bool = False,
        exist_ok: bool = True,
        token: str | None = None,
    ) -> None:
        _ = repo_type, exist_ok, token
        self.repos.append((repo_id, private))

    def upload_file(
        self,
        *,
        path_or_fileobj: str,
        path_in_repo: str,
        repo_id: str,
        repo_type: str = "model",
        token: str | None = None,
    ) -> None:
        _ = repo_id, repo_type, token
        self.uploads[path_in_repo] = Path(path_or_fileobj).read_bytes()

    def hf_hub_download(
        self,
        *,
        repo_id: str,
        filename: str,
        repo_type: str = "model",
        local_dir: str,
        token: str | None = None,
    ) -> str:
        _ = repo_id, repo_type, token
        target = Path(local_dir) / Path(filename).name
        target.write_bytes(self.uploads[filename])
        return str(target)


class _FakeS3:
    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}

    def upload_file(self, filename: str, bucket: str, key: str) -> None:
        self.objects[(bucket, key)] = Path(filename).read_bytes()

    def download_file(self, bucket: str, key: str, filename: str) -> None:
        Path(filename).write_bytes(self.objects[(bucket, key)])


def test_hf_pack_store_urls_upload_guard_and_sha256_verify(tmp_path: Path) -> None:
    read_only_store = HuggingFacePackStore(
        repo_id="ankitsrhbtu/bhashasetu-edge-packs",
        read_token="hf_" + "readOnlyTokenValue123456",
        api=_FakeHfApi(role="read"),
    )
    sample_file = tmp_path / "model.bin"
    sample_file.write_bytes(b"ct2-int8-binary")

    assert (
        read_only_store.get_download_url("mt_ct2_int8/indic.tar")
        == "https://huggingface.co/ankitsrhbtu/bhashasetu-edge-packs/resolve/main/mt_ct2_int8/indic.tar"
    )
    with pytest.raises(PermissionError, match="read"):
        read_only_store.upload_pack(sample_file, "mt_ct2_int8/model.bin")

    fg_ro_store = HuggingFacePackStore(
        repo_id="ankitsrhbtu/bhashasetu-edge-packs",
        read_token="hf_" + "fgReadOnlyTokenValue123456",
        api=_FakeHfApi(role="fineGrained_ro"),
    )
    with pytest.raises(PermissionError, match=r"repo\.write"):
        fg_ro_store.upload_pack(sample_file, "mt_ct2_int8/model.bin")

    fg_rw_store = HuggingFacePackStore(
        repo_id="ankitsrhbtu/bhashasetu-edge-packs",
        write_token="hf_" + "fgWriteTokenValue123456",
        api=_FakeHfApi(role="fineGrained_rw"),
    )
    fg_art = fg_rw_store.upload_pack(sample_file, "mt_ct2_int8/fg_model.bin")
    assert fg_art.remote_path == "mt_ct2_int8/fg_model.bin"

    fake_api = _FakeHfApi(role="write")
    write_store = HuggingFacePackStore(
        repo_id="ankitsrhbtu/bhashasetu-edge-packs",
        read_token="hf_" + "readOnlyTokenValue123456",
        write_token="hf_" + "writeTokenValue123456",
        api=fake_api,
    )
    pack_dir = tmp_path / "dist-200M"
    pack_dir.mkdir()
    (pack_dir / "model.bin").write_bytes(b"quantized-weights")
    (pack_dir / "config.json").write_text("{}", encoding="utf-8")

    artifact = write_store.upload_pack(pack_dir, "mt_ct2_int8/dist-200M")
    assert artifact.remote_path == "mt_ct2_int8/dist-200M.tar"
    assert artifact.download_url.startswith(
        "https://huggingface.co/ankitsrhbtu/bhashasetu-edge-packs/resolve/main/"
    )

    dl_good = tmp_path / "dl" / "dist-200M.tar"
    write_store.download_pack(artifact.remote_path, dl_good, expected_sha256=artifact.sha256)
    assert dl_good.is_file()

    bad_sha = hashlib.sha256(b"other").hexdigest()
    dl_bad = tmp_path / "dl" / "corrupt.tar"
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        write_store.download_pack(artifact.remote_path, dl_bad, expected_sha256=bad_sha)
    assert not dl_bad.exists()


def test_r2_optional_adapter_disabled_unless_env_complete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for var in (
        "R2_ACCOUNT_ID",
        "R2_ACCESS_KEY_ID",
        "R2_SECRET_ACCESS_KEY",
        "R2_BUCKET",
        "R2_PUBLIC_BASE_URL",
    ):
        monkeypatch.delenv(var, raising=False)

    assert is_r2_configured() is False
    assert isinstance(resolve_pack_store(), HuggingFacePackStore)

    with pytest.raises(RuntimeError, match="Cloudflare R2 is not configured"):
        R2PackStore()

    s3 = _FakeS3()
    r2 = R2PackStore(
        account_id="acc123",
        access_key_id="ak",
        secret_access_key="sk",
        bucket="bhasha-packs",
        public_base_url="https://cdn.bhashasetu.example.com",
        s3_client=s3,
    )
    f = tmp_path / "pack.tar"
    f.write_bytes(b"r2-payload")
    art = r2.upload_pack(f, "packs/pack.tar")
    assert art.download_url == "https://cdn.bhashasetu.example.com/packs/pack.tar"
    dest = tmp_path / "out.tar"
    r2.download_pack("packs/pack.tar", dest, expected_sha256=sha256_file(f))
    assert dest.read_bytes() == b"r2-payload"

    monkeypatch.setenv("R2_ACCOUNT_ID", "acc123")
    monkeypatch.setenv("R2_ACCESS_KEY_ID", "ak")
    monkeypatch.setenv("R2_SECRET_ACCESS_KEY", "sk")
    monkeypatch.setenv("R2_BUCKET", "bhasha-packs")
    assert is_r2_configured() is True
    assert isinstance(resolve_pack_store(), R2PackStore)


def test_publish_packs_to_hf_dry_run_and_catalog_cdn_urls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for var in ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET"):
        monkeypatch.delenv(var, raising=False)

    fake_api = _FakeHfApi(role="write")
    store = HuggingFacePackStore(
        repo_id="ankitsrhbtu/bhashasetu-edge-packs",
        write_token="hf_" + "writeTokenValue123456",
        api=fake_api,
    )
    res = publish_packs_to_hf(
        drive_root=tmp_path,
        manifest_path=tmp_path / "manifest.json",
        repo_id="ankitsrhbtu/bhashasetu-edge-packs",
        dry_run=True,
        store=store,
    )
    assert res["dry_run"] is True
    assert len(res["uploaded"]) == len(MT_CT2_SLUGS)

    catalog = PackCatalog()
    mt_packs = catalog.list_packs(role="mt")
    assert all(
        "ankitsrhbtu/vaanisetu-edge-packs/resolve/main/" in p["download_url"]
        for p in mt_packs
    )


def test_backup_to_gdrive_webdataset_shards_quota_resumability_and_verify(tmp_path: Path) -> None:
    dry = run_backup(
        drive_root=tmp_path,
        target="all",
        langs_arg="all22",
        max_gb_per_run=600.0,
        dry_run=True,
    )
    assert dry["mode"] == "dry_run"
    assert dry["zero_symlinks"] is True
    assert dry["zero_loose_wavs"] is True
    assert len(dry["languages"]) == 22

    # License block unless explicitly overridden
    with pytest.raises(PermissionError, match="Blocked non-commercial license"):
        enforce_archive_license("CC-BY-NC-4.0", "some/model")
    enforce_archive_license("CC-BY-NC-4.0", "some/model", allow_research_only=True)

    assert resolve_archive_languages("hi,ta,te") == ["hindi", "tamil", "telugu"]

    # Pack samples into WebDataset .tar shards with zero loose .wav files on Drive
    state_path = tmp_path / "archive" / "backup_state.json"
    state = load_backup_state(state_path, today_utc="2026-12-02")
    shards_dir = tmp_path / "archive" / "datasets" / "indicvoices" / "hindi" / "valid"
    samples = [
        {
            "id": f"s{i}",
            "audio_bytes": b"RIFF" + b"\x00" * 400,
            "audio_ext": "wav",
            "metadata": {"i": i},
        }
        for i in range(6)
    ]
    archived = pack_samples_into_webdataset_shards(
        samples=samples,
        shards_dest_dir=shards_dir,
        shard_prefix="indicvoices-hindi-valid",
        shard_target_bytes=900,
        state=state,
        max_bytes_per_run=1_000_000,
    )
    assert len(archived) >= 2
    save_backup_state(state_path, state)
    assert list(shards_dir.glob("*.wav")) == []
    tar_files = sorted(shards_dir.glob("*.tar"))
    assert len(tar_files) == len(archived)
    with tarfile.open(tar_files[0], "r") as tf:
        names = tf.getnames()
        assert any(n.endswith(".wav") for n in names)
        assert any(n.endswith(".json") for n in names)

    # Verify manifest catches tampering and passes clean
    manifest_path = tmp_path / "archive" / "backup_manifest.json"
    manifest_payload = {
        "schema_version": "1.0.0",
        "updated_at": "2026-12-02T00:00:00Z",
        "entries": [
            {
                "archive_key": item["archive_key"],
                "archive_path": item["path"],
                "sha256": item["sha256"],
            }
            for item in archived
        ],
    }
    manifest_path.write_text(json.dumps(manifest_payload), encoding="utf-8")
    ok_check = verify_backup_manifest(manifest_path)
    assert ok_check["all_verified"] is True

    # Enforce daily quota stop cleanly
    with pytest.raises(DailyQuotaExceededError, match="Stopping before crossing daily cap"):
        pack_samples_into_webdataset_shards(
            samples=samples,
            shards_dest_dir=shards_dir,
            shard_prefix="indicvoices-tamil-valid",
            shard_target_bytes=900,
            state=state,
            max_bytes_per_run=state["bytes_uploaded_today"] + 10,
        )

    # Resumable state skips previously completed shards without duplicating bytes
    prev_bytes = state["bytes_uploaded_today"]
    resumed = pack_samples_into_webdataset_shards(
        samples=samples,
        shards_dest_dir=shards_dir,
        shard_prefix="indicvoices-hindi-valid",
        shard_target_bytes=900,
        state=state,
        max_bytes_per_run=1_000_000,
    )
    assert resumed == []
    assert state["bytes_uploaded_today"] == prev_bytes

    # Tamper detection on --verify-only
    tar_files[0].write_bytes(b"corrupted-shard")
    bad_check = run_backup(drive_root=tmp_path, verify_only=True)
    assert bad_check["all_verified"] is False
    assert bad_check["failed"] == 1


def test_hardware_router_matches_canonical_cross_language_vectors() -> None:
    vectors_path = (
        Path(__file__).resolve().parents[1] / "data" / "hardware_router_test_vectors.json"
    )
    payload = json.loads(vectors_path.read_text(encoding="utf-8"))
    vectors = payload["vectors"]
    assert len(vectors) >= 15

    router = HardwareRouter()
    for vec in vectors:
        t_raw = vec["telemetry"]
        telemetry = DeviceTelemetry(
            total_ram_gb=float(t_raw["total_ram_gb"]),
            free_ram_gb=float(t_raw["free_ram_gb"]),
            free_storage_gb=float(t_raw["free_storage_gb"]),
            network_rtt_ms=t_raw.get("network_rtt_ms"),
            is_offline=bool(t_raw["is_offline"]),
            ws_disconnected=bool(t_raw["ws_disconnected"]),
            downloaded_packs=tuple(t_raw["downloaded_packs"]),
            target_lang=str(t_raw["target_lang"]),
            battery_percent=float(t_raw["battery_percent"]),
            thermal_throttled=bool(t_raw["thermal_throttled"]),
            prefer_edge=bool(t_raw["prefer_edge"]),
            offline_privacy_only=bool(t_raw.get("offline_privacy_only", False)),
        )
        decision = router.select_tier(telemetry)
        exp = vec["expected"]
        assert decision.tier.value == exp["tier"], vec["name"]
        assert decision.asr_backend == exp["asr_backend"], vec["name"]
        assert decision.tts_backend == exp["tts_backend"], vec["name"]
        assert decision.failover_active is exp["failover_active"], vec["name"]
        assert decision.edge_ready is exp["edge_ready"], vec["name"]


def test_flutter_assets_match_canonical_data_and_pwa_headers() -> None:
    root = Path(__file__).resolve().parents[1]
    assert (root / "app_mobile_web" / "assets" / "hometown_to_lang_india.json").read_bytes() == (
        root / "data" / "hometown_to_lang_india.json"
    ).read_bytes()
    assert (
        root / "app_mobile_web" / "assets" / "hardware_router_test_vectors.json"
    ).read_bytes() == (root / "data" / "hardware_router_test_vectors.json").read_bytes()

    web_dir = root / "app_mobile_web" / "web"
    headers = (web_dir / "_headers").read_text(encoding="utf-8")
    assert "application/wasm" in headers
    assert "microphone=(self)" in headers
    assert (web_dir / "manifest.json").is_file()
    assert (web_dir / "index.html").is_file()
    assert (root / "deploy" / "cloudflared-config.example.yml").is_file()

