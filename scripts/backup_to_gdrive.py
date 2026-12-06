"""Resumable, quota-safe 5 TB Google Drive cold archival pipeline for models & datasets.

Hard Google Drive Invariants Enforced in Code:
1. Zero POSIX symlinks / Zero FUSE corruption: always stage via local SSD (/tmp)
   before atomic copy to Drive; package model trees & audio streams as uncompressed .tar bundles.
2. Zero loose .wav files on Drive: stream Hugging Face datasets into 500 MB - 1 GB
   WebDataset .tar shards (<sample_id>.<ext> + <sample_id>.json).
3. 750 GB / 24h upload quota guard: persist bytes uploaded in backup_state.json and stop
   cleanly before --max-gb-per-run (default 600 GB).
4. License & SHA-256 enforcement: refuse CC-BY-NC-4.0 assets unless --allow-research-only
   is explicitly passed, and record SHA-256 + repo revision in backup_manifest.json.
"""

from __future__ import annotations

import argparse
import io
import json
import shutil
import tarfile
import tempfile
import urllib.request
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from backend.core.hometown_resolver import HometownResolver
from backend.pipeline.interfaces import validate_model_license
from edge_export.verify_edge_asr import sha256_file
from scripts.run_s2s_benchmark import configure_hf_cache_env, resolve_hf_token

DEFAULT_DRIVE_ROOT = Path("/content/drive/MyDrive/VaaniSetu_S2S")
DEFAULT_MAX_GB_PER_RUN = 600.0
DEFAULT_SHARD_MB = 512.0


@dataclass(frozen=True)
class ModelArchiveSpec:
    """Metadata descriptor for one base Cloud or quantized Edge model archive."""

    key: str
    repo_id: str
    category: str
    license: str
    estimated_gb: float
    allow_patterns: tuple[str, ...] = ()
    ignore_patterns: tuple[str, ...] = ("*.msgpack", "*.h5", "*.ot")
    local_drive_subdir: str | None = None
    direct_urls: tuple[str, ...] = ()


@dataclass(frozen=True)
class DatasetArchiveSpec:
    """Metadata descriptor for one Hugging Face speech/translation dataset."""

    key: str
    repo_id: str
    splits: tuple[str, ...]
    license: str
    audio_column: str | None
    estimated_gb_per_lang: float
    include_by_default: bool = True


MODEL_ARCHIVE_SPECS: tuple[ModelArchiveSpec, ...] = (
    ModelArchiveSpec(
        key="cloud-asr-indic-transcribe-core",
        repo_id="bodhan-ai/indic-transcribe-core",
        category="cloud_base",
        license="Indic Open Model License v1.0",
        estimated_gb=4.7,
        ignore_patterns=("nemo/*", "*.msgpack"),
        local_drive_subdir="models/indic-transcribe-core",
    ),
    ModelArchiveSpec(
        key="cloud-mt-indic-indic-1B",
        repo_id="ai4bharat/indictrans2-indic-indic-1B",
        category="cloud_base",
        license="MIT",
        estimated_gb=4.9,
        ignore_patterns=("pytorch_model.bin", "*.png"),
        local_drive_subdir="models/indictrans2-indic-indic-1B",
    ),
    ModelArchiveSpec(
        key="cloud-mt-en-indic-dist-200M",
        repo_id="ai4bharat/indictrans2-en-indic-dist-200M",
        category="cloud_base",
        license="MIT",
        estimated_gb=1.1,
        ignore_patterns=("pytorch_model.bin", "*.png"),
        local_drive_subdir="models/indictrans2-en-indic-dist-200M",
    ),
    ModelArchiveSpec(
        key="cloud-mt-indic-en-dist-200M",
        repo_id="ai4bharat/indictrans2-indic-en-dist-200M",
        category="cloud_base",
        license="MIT",
        estimated_gb=0.9,
        ignore_patterns=("pytorch_model.bin", "*.png"),
        local_drive_subdir="models/indictrans2-indic-en-dist-200M",
    ),
    ModelArchiveSpec(
        key="cloud-tts-indic-speak",
        repo_id="bodhan-ai/indic-speak",
        category="cloud_base",
        license="Indic Open Model License v1.0",
        estimated_gb=6.8,
        ignore_patterns=("*.msgpack",),
        local_drive_subdir="models/indic-speak",
    ),
    ModelArchiveSpec(
        key="cloud-punct-cadence-fast",
        repo_id="ai4bharat/Cadence-Fast",
        category="cloud_base",
        license="MIT",
        estimated_gb=0.6,
    ),
    ModelArchiveSpec(
        key="vad-silero-vad",
        repo_id="snakers4/silero-vad",
        category="shared_vad",
        license="MIT",
        estimated_gb=0.02,
        direct_urls=(
            "https://raw.githubusercontent.com/snakers4/silero-vad/master/"
            "src/silero_vad/data/silero_vad.onnx",
            "https://raw.githubusercontent.com/snakers4/silero-vad/master/"
            "src/silero_vad/data/silero_vad.jit",
            "https://raw.githubusercontent.com/snakers4/silero-vad/master/LICENSE",
        ),
    ),
    ModelArchiveSpec(
        key="edge-mt-ct2-indic-indic-320M",
        repo_id="ai4bharat/indictrans2-indic-indic-dist-320M",
        category="edge_quantized",
        license="MIT",
        estimated_gb=0.33,
        local_drive_subdir="edge_packs/mt_ct2_int8/indictrans2-indic-indic-dist-320M",
    ),
    ModelArchiveSpec(
        key="edge-mt-ct2-en-indic-200M",
        repo_id="ai4bharat/indictrans2-en-indic-dist-200M",
        category="edge_quantized",
        license="MIT",
        estimated_gb=0.22,
        local_drive_subdir="edge_packs/mt_ct2_int8/indictrans2-en-indic-dist-200M",
    ),
    ModelArchiveSpec(
        key="edge-mt-ct2-indic-en-200M",
        repo_id="ai4bharat/indictrans2-indic-en-dist-200M",
        category="edge_quantized",
        license="MIT",
        estimated_gb=0.22,
        local_drive_subdir="edge_packs/mt_ct2_int8/indictrans2-indic-en-dist-200M",
    ),
    ModelArchiveSpec(
        key="edge-asr-sherpa-indicconformer",
        repo_id="NiranjanYadavIN/indicconformer-sherpa-onnx",
        category="edge_quantized",
        license="MIT",
        estimated_gb=2.1,
    ),
    ModelArchiveSpec(
        key="edge-tts-mithi-v1-flash",
        repo_id="Oomni/mithi-v1-flash",
        category="edge_quantized",
        license="Apache-2.0",
        estimated_gb=0.21,
        ignore_patterns=("assets/*", "*.mp4"),
        local_drive_subdir="edge_packs/tts/mithi-v1-flash",
    ),
    ModelArchiveSpec(
        key="edge-asr-indic-transcribe-core-int8",
        repo_id="Thunai-edge/indic-transcribe-core-int8",
        category="edge_quantized",
        license="Indic Open Model License v1.0",
        estimated_gb=1.5,
    ),
    ModelArchiveSpec(
        key="edge-tts-indic-speak-int8-onnx",
        repo_id="adidsh/indic-speak-int8-onnx",
        category="edge_quantized",
        license="Indic Open Model License v1.0",
        estimated_gb=2.48,
    ),
)

DATASET_ARCHIVE_SPECS: tuple[DatasetArchiveSpec, ...] = (
    DatasetArchiveSpec(
        key="indicvoices",
        repo_id="ai4bharat/IndicVoices",
        splits=("valid", "train"),
        license="CC-BY-4.0",
        audio_column="audio_filepath",
        estimated_gb_per_lang=22.0,
    ),
    DatasetArchiveSpec(
        key="indicvoices_r",
        repo_id="ai4bharat/indicvoices_r",
        splits=("train",),
        license="CC-BY-4.0",
        audio_column="audio",
        estimated_gb_per_lang=14.0,
    ),
    DatasetArchiveSpec(
        key="in22_conv",
        repo_id="ai4bharat/IN22-Conv",
        splits=("test",),
        license="CC-BY-4.0",
        audio_column=None,
        estimated_gb_per_lang=0.01,
    ),
    DatasetArchiveSpec(
        key="indicvoices_st",
        repo_id="ai4bharat/IndicVoices-ST",
        splits=("train",),
        license="CC-BY-4.0",
        audio_column="audio",
        estimated_gb_per_lang=18.0,
        include_by_default=False,
    ),
)


class DailyQuotaExceededError(RuntimeError):
    """Raised cleanly when cumulative bytes would cross --max-gb-per-run safety limit."""


def enforce_archive_license(
    license_id: str, asset_name: str, *, allow_research_only: bool = False
) -> None:
    """Refuse non-commercial assets unless user explicitly requests research-only backup."""
    norm = license_id.strip().upper()
    if "CC-BY-NC" in norm and allow_research_only:
        return
    validate_model_license(license_id, asset_name)


def resolve_archive_languages(
    langs_arg: str, *, resolver: HometownResolver | None = None
) -> list[str]:
    """Resolve CLI language flag ('all22' or comma codes) to IndicVoices config names."""
    shared_resolver = resolver or HometownResolver()
    all_langs = shared_resolver.list_languages()
    code_to_cfg = {lang.code.lower(): lang.indicvoices_config for lang in all_langs}
    name_to_cfg = {lang.name.lower(): lang.indicvoices_config for lang in all_langs}
    cfg_set = {lang.indicvoices_config.lower(): lang.indicvoices_config for lang in all_langs}

    raw = langs_arg.strip()
    if raw.lower() in {"all22", "all23", "all"}:
        # Preserve official 22 scheduled Indian languages + optional en only if 'all23'
        return [
            lang.indicvoices_config
            for lang in all_langs
            if raw.lower() == "all23" or lang.code.lower() != "en"
        ]

    resolved: list[str] = []
    for part in raw.split(","):
        item = part.strip().lower()
        if not item:
            continue
        if item in code_to_cfg:
            resolved.append(code_to_cfg[item])
        elif item in name_to_cfg:
            resolved.append(name_to_cfg[item])
        elif item in cfg_set:
            resolved.append(cfg_set[item])
        else:
            raise ValueError(f"Unsupported archive language identifier: {part!r}")
    return resolved


def load_backup_state(state_path: Path, *, today_utc: str | None = None) -> dict[str, Any]:
    """Load resumable backup state and reset daily counter on UTC date rollover."""
    today = today_utc or datetime.now(tz=UTC).strftime("%Y-%m-%d")
    if state_path.is_file():
        state = json.loads(state_path.read_text(encoding="utf-8"))
    else:
        state = {"completed": {}, "quota_date_utc": today, "bytes_uploaded_today": 0}
    if state.get("quota_date_utc") != today:
        state["quota_date_utc"] = today
        state["bytes_uploaded_today"] = 0
    state.setdefault("completed", {})
    return state


def save_backup_state(state_path: Path, state: dict[str, Any]) -> None:
    """Persist resumable state cleanly to disk/Drive."""
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")


def load_backup_manifest(manifest_path: Path) -> dict[str, Any]:
    """Load or initialize backup_manifest.json."""
    if manifest_path.is_file():
        return json.loads(manifest_path.read_text(encoding="utf-8"))
    return {
        "schema_version": "1.0.0",
        "updated_at": datetime.now(tz=UTC).isoformat(),
        "entries": [],
    }


def upsert_manifest_entry(manifest: dict[str, Any], entry: dict[str, Any]) -> None:
    """Update existing archive record by archive_key or append new entry."""
    entries = [
        e for e in manifest.get("entries", []) if e.get("archive_key") != entry["archive_key"]
    ]
    entries.append(entry)
    entries.sort(key=lambda item: str(item["archive_key"]))
    manifest["entries"] = entries
    manifest["updated_at"] = datetime.now(tz=UTC).isoformat()


def _copy_tar_respecting_quota(
    *,
    local_tar_path: Path,
    drive_dest_path: Path,
    state: dict[str, Any],
    max_bytes_per_run: int,
) -> int:
    """Copy local SSD .tar archive to Drive after verifying daily upload quota headroom."""
    size_bytes = local_tar_path.stat().st_size
    projected = int(state.get("bytes_uploaded_today", 0)) + size_bytes
    if projected > max_bytes_per_run:
        raise DailyQuotaExceededError(
            f"Stopping before crossing daily cap: uploaded={state.get('bytes_uploaded_today', 0)}"
            f" + next={size_bytes} > limit={max_bytes_per_run} bytes."
        )
    drive_dest_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_dest = drive_dest_path.with_suffix(".tar.part")
    shutil.copy2(local_tar_path, tmp_dest)
    tmp_dest.replace(drive_dest_path)
    state["bytes_uploaded_today"] = projected
    return size_bytes


def pack_directory_to_tar(src_dir: Path, tar_path: Path) -> tuple[int, str]:
    """Archive src_dir cleanly onto local SSD as an uncompressed .tar without symlinks."""
    tar_path.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(tar_path, "w", dereference=True) as tf:
        for file_path in sorted(src_dir.rglob("*")):
            if file_path.is_file():
                tf.add(file_path, arcname=file_path.relative_to(src_dir).as_posix())
    return tar_path.stat().st_size, sha256_file(tar_path)


def pack_samples_into_webdataset_shards(
    *,
    samples: Iterable[dict[str, Any]],
    shards_dest_dir: Path,
    shard_prefix: str,
    shard_target_bytes: int,
    state: dict[str, Any],
    max_bytes_per_run: int,
) -> list[dict[str, Any]]:
    """Stream sample dicts ({id, audio_bytes, audio_ext, metadata}) into .tar WebDataset shards.

    Strictly avoids loose .wav files: audio + metadata pairs are written to local /tmp SSD
    .tar archives and moved atomically to Drive once shard_target_bytes is reached.
    """
    archived_shards: list[dict[str, Any]] = []
    shard_idx = 0

    with tempfile.TemporaryDirectory(prefix="wds_shard_") as td:
        tmp_dir = Path(td)
        cur_tar_path: Path | None = None
        cur_tf: tarfile.TarFile | None = None
        cur_bytes = 0
        cur_count = 0

        def _open_shard(idx: int) -> None:
            nonlocal cur_tar_path, cur_tf, cur_bytes, cur_count
            cur_tar_path = tmp_dir / f"{shard_prefix}-{idx:05d}.tar"
            cur_tf = tarfile.open(cur_tar_path, "w")  # noqa: SIM115
            cur_bytes = 0
            cur_count = 0

        def _flush_shard() -> None:
            nonlocal cur_tar_path, cur_tf, shard_idx
            if cur_tf is None or cur_tar_path is None:
                return
            cur_tf.close()
            cur_tf = None
            if cur_count == 0:
                cur_tar_path.unlink(missing_ok=True)
                cur_tar_path = None
                return

            digest = sha256_file(cur_tar_path)
            dest_name = cur_tar_path.name
            drive_path = shards_dest_dir / dest_name
            archive_key = f"dataset:{shard_prefix}:{shard_idx:05d}"
            if archive_key not in state.get("completed", {}):
                copied_bytes = _copy_tar_respecting_quota(
                    local_tar_path=cur_tar_path,
                    drive_dest_path=drive_path,
                    state=state,
                    max_bytes_per_run=max_bytes_per_run,
                )
                state["completed"][archive_key] = {
                    "sha256": digest,
                    "size_bytes": copied_bytes,
                    "path": str(drive_path),
                    "sample_count": cur_count,
                }
                archived_shards.append(
                    {
                        "archive_key": archive_key,
                        "path": str(drive_path),
                        "size_bytes": copied_bytes,
                        "sha256": digest,
                        "sample_count": cur_count,
                    }
                )
            cur_tar_path.unlink(missing_ok=True)
            cur_tar_path = None
            shard_idx += 1

        _open_shard(shard_idx)
        for idx, sample in enumerate(samples):
            sid = str(sample.get("id") or f"sample_{idx:08d}").replace("/", "_")
            audio_bytes = sample.get("audio_bytes")
            audio_ext = str(sample.get("audio_ext") or "wav").lstrip(".")
            meta_bytes = json.dumps(
                sample.get("metadata", {}), ensure_ascii=False, sort_keys=True
            ).encode("utf-8")

            assert cur_tf is not None
            if audio_bytes:
                a_info = tarfile.TarInfo(name=f"{sid}.{audio_ext}")
                a_info.size = len(audio_bytes)
                cur_tf.addfile(a_info, io.BytesIO(audio_bytes))
                cur_bytes += len(audio_bytes)

            m_info = tarfile.TarInfo(name=f"{sid}.json")
            m_info.size = len(meta_bytes)
            cur_tf.addfile(m_info, io.BytesIO(meta_bytes))
            cur_bytes += len(meta_bytes)
            cur_count += 1

            if cur_bytes >= shard_target_bytes:
                _flush_shard()
                _open_shard(shard_idx)

        _flush_shard()

    return archived_shards


def verify_backup_manifest(manifest_path: Path) -> dict[str, Any]:
    """Re-verify SHA-256 checksums for every file recorded in backup_manifest.json."""
    manifest = load_backup_manifest(manifest_path)
    entries = manifest.get("entries", [])
    checked = 0
    failures: list[str] = []
    for entry in entries:
        target = Path(str(entry["archive_path"]))
        expected = str(entry["sha256"])
        checked += 1
        if not target.is_file():
            failures.append(f"Missing archive file: {target}")
            continue
        actual = sha256_file(target)
        if actual.lower() != expected.lower():
            failures.append(f"SHA-256 mismatch for {target}: expected {expected}, got {actual}")
    return {
        "checked": checked,
        "failed": len(failures),
        "failures": failures,
        "all_verified": len(failures) == 0,
    }


def _iter_hf_dataset_samples(
    spec: DatasetArchiveSpec, lang_cfg: str, split: str, token: str | None
) -> Iterable[dict[str, Any]]:
    from datasets import Audio, load_dataset  # noqa: PLC0415

    ds = load_dataset(
        spec.repo_id,
        lang_cfg if spec.repo_id != "ai4bharat/IN22-Conv" else "default",
        split=split,
        streaming=True,
        token=token,
    )
    if spec.audio_column:
        ds = ds.cast_column(spec.audio_column, Audio(decode=False))

    for idx, row in enumerate(ds):
        audio_bytes: bytes | None = None
        audio_ext = "wav"
        meta: dict[str, Any] = {}
        for k, v in row.items():
            if k == spec.audio_column and isinstance(v, dict):
                raw = v.get("bytes")
                path_hint = str(v.get("path") or "")
                if raw is None and path_hint and Path(path_hint).is_file():
                    raw = Path(path_hint).read_bytes()
                if path_hint and "." in Path(path_hint).name:
                    audio_ext = Path(path_hint).suffix.lstrip(".").lower() or "wav"
                audio_bytes = raw if isinstance(raw, (bytes, bytearray)) else None
            else:
                meta[k] = v
        yield {
            "id": f"{spec.key}_{lang_cfg}_{split}_{idx:08d}",
            "audio_bytes": audio_bytes,
            "audio_ext": audio_ext,
            "metadata": meta,
        }


def run_backup(
    *,
    drive_root: Path = DEFAULT_DRIVE_ROOT,
    target: str = "models",
    langs_arg: str = "hi,ta,te,bn,mr",
    include_st: bool = False,
    max_gb_per_run: float = DEFAULT_MAX_GB_PER_RUN,
    shard_mb: float = DEFAULT_SHARD_MB,
    allow_research_only: bool = False,
    verify_only: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Execute resumable archival backup (or dry-run plan / SHA-256 verification)."""
    archive_root = drive_root / "archive"
    state_path = archive_root / "backup_state.json"
    manifest_path = archive_root / "backup_manifest.json"
    max_bytes_per_run = int(max_gb_per_run * 1024 * 1024 * 1024)
    shard_bytes = max(1, int(shard_mb * 1024 * 1024))

    if verify_only:
        return {"mode": "verify_only", **verify_backup_manifest(manifest_path)}

    selected_langs = resolve_archive_languages(langs_arg)
    selected_datasets = [
        d
        for d in DATASET_ARCHIVE_SPECS
        if d.include_by_default or (include_st and d.key == "indicvoices_st")
    ]
    for m in MODEL_ARCHIVE_SPECS:
        enforce_archive_license(m.license, m.repo_id, allow_research_only=allow_research_only)
    for d in selected_datasets:
        enforce_archive_license(d.license, d.repo_id, allow_research_only=allow_research_only)

    if dry_run:
        est_models_gb = (
            round(sum(m.estimated_gb for m in MODEL_ARCHIVE_SPECS), 2)
            if target in {"models", "all"}
            else 0.0
        )
        est_datasets_gb = (
            round(
                sum(d.estimated_gb_per_lang * len(selected_langs) for d in selected_datasets), 2
            )
            if target in {"datasets", "all"}
            else 0.0
        )
        return {
            "mode": "dry_run",
            "archive_root": str(archive_root),
            "target": target,
            "max_gb_per_run": max_gb_per_run,
            "shard_mb": shard_mb,
            "zero_symlinks": True,
            "zero_loose_wavs": True,
            "models_count": len(MODEL_ARCHIVE_SPECS) if target in {"models", "all"} else 0,
            "datasets": (
                [d.repo_id for d in selected_datasets]
                if target in {"datasets", "all"}
                else []
            ),
            "languages": selected_langs if target in {"datasets", "all"} else [],
            "estimated_models_gb": est_models_gb,
            "estimated_datasets_gb": est_datasets_gb,
            "estimated_total_gb": round(est_models_gb + est_datasets_gb, 2),
        }

    configure_hf_cache_env(drive_root)
    token = resolve_hf_token()
    state = load_backup_state(state_path)
    manifest = load_backup_manifest(manifest_path)

    from huggingface_hub import HfApi, snapshot_download  # noqa: PLC0415

    api = HfApi(token=token)
    archived_now: list[dict[str, Any]] = []
    quota_stopped = False

    try:
        if target in {"models", "all"}:
            for spec in MODEL_ARCHIVE_SPECS:
                archive_key = f"model:{spec.key}"
                if archive_key in state["completed"]:
                    print(f"[backup] Skipping completed {spec.key}", flush=True)
                    continue
                print(f"[backup] Staging {spec.key} ({spec.repo_id})...", flush=True)
                with tempfile.TemporaryDirectory(prefix=f"arch_{spec.key}_") as td:
                    tmp_root = Path(td)
                    src_dir = tmp_root / spec.key
                    existing_local = (
                        drive_root / spec.local_drive_subdir if spec.local_drive_subdir else None
                    )
                    has_local = (
                        existing_local is not None
                        and existing_local.is_dir()
                        and any(
                            p.is_file() and not p.name.startswith(".")
                            for p in existing_local.iterdir()
                        )
                    )
                    if spec.direct_urls:
                        src_dir.mkdir(parents=True, exist_ok=True)
                        for raw_url in spec.direct_urls:
                            if not raw_url.startswith("https://"):
                                raise ValueError(f"Non-HTTPS archive URL blocked: {raw_url!r}")
                            out_file = src_dir / Path(raw_url).name
                            with urllib.request.urlopen(raw_url, timeout=60) as resp:
                                out_file.write_bytes(resp.read())
                        revision = "github_master"
                    elif has_local and existing_local is not None:
                        shutil.copytree(
                            existing_local,
                            src_dir,
                            ignore=shutil.ignore_patterns(
                                ".cache", ".huggingface", "*.lock", "nemo", "assets", "*.mp4"
                            ),
                        )
                        revision = "local_drive_export"
                    else:
                        snapshot_download(
                            spec.repo_id,
                            local_dir=str(src_dir),
                            allow_patterns=list(spec.allow_patterns) or None,
                            ignore_patterns=list(spec.ignore_patterns) or None,
                            token=token,
                        )
                        try:
                            revision = str(api.model_info(spec.repo_id).sha or "main")
                        except (OSError, RuntimeError, ValueError):
                            revision = "main"

                    tar_path = tmp_root / f"{spec.key}.tar"
                    size_b, digest = pack_directory_to_tar(src_dir, tar_path)
                    drive_tar = archive_root / "models" / spec.category / f"{spec.key}.tar"
                    _copy_tar_respecting_quota(
                        local_tar_path=tar_path,
                        drive_dest_path=drive_tar,
                        state=state,
                        max_bytes_per_run=max_bytes_per_run,
                    )
                    print(
                        f"[backup] Archived {spec.key} -> {drive_tar.name} "
                        f"({size_b / (1024 * 1024):.1f} MB sha256={digest[:12]}...)",
                        flush=True,
                    )
                    entry = {
                        "archive_key": archive_key,
                        "kind": "model",
                        "repo_id": spec.repo_id,
                        "license": spec.license,
                        "revision": revision,
                        "archive_path": str(drive_tar),
                        "size_bytes": size_b,
                        "sha256": digest,
                    }
                    upsert_manifest_entry(manifest, entry)
                    state["completed"][archive_key] = entry
                    archived_now.append(entry)
                    save_backup_state(state_path, state)
                    manifest_path.write_text(
                        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
                    )

        if target in {"datasets", "all"}:
            for ds_spec in selected_datasets:
                langs_to_run = (
                    ["all"] if ds_spec.repo_id == "ai4bharat/IN22-Conv" else selected_langs
                )
                for lang_cfg in langs_to_run:
                    for split in ds_spec.splits:
                        shards_dir = archive_root / "datasets" / ds_spec.key / lang_cfg / split
                        prefix = f"{ds_spec.key}-{lang_cfg}-{split}"
                        new_shards = pack_samples_into_webdataset_shards(
                            samples=_iter_hf_dataset_samples(ds_spec, lang_cfg, split, token),
                            shards_dest_dir=shards_dir,
                            shard_prefix=prefix,
                            shard_target_bytes=shard_bytes,
                            state=state,
                            max_bytes_per_run=max_bytes_per_run,
                        )
                        for shard in new_shards:
                            entry = {
                                "archive_key": shard["archive_key"],
                                "kind": "dataset_shard",
                                "repo_id": ds_spec.repo_id,
                                "license": ds_spec.license,
                                "revision": f"{lang_cfg}/{split}",
                                "archive_path": shard["path"],
                                "size_bytes": shard["size_bytes"],
                                "sha256": shard["sha256"],
                            }
                            upsert_manifest_entry(manifest, entry)
                            archived_now.append(entry)
                        save_backup_state(state_path, state)
                        manifest_path.write_text(
                            json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
                        )
    except DailyQuotaExceededError:
        quota_stopped = True
        save_backup_state(state_path, state)
        manifest_path.write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
        )

    return {
        "mode": "backup",
        "archive_root": str(archive_root),
        "archived_count": len(archived_now),
        "bytes_uploaded_today": state["bytes_uploaded_today"],
        "stopped_for_daily_quota": quota_stopped,
        "manifest_path": str(manifest_path),
    }


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for quota-safe 5 TB Google Drive cold archival backup."""
    parser = argparse.ArgumentParser(description="VaaniSetu 5 TB Google Drive cold archival tool.")
    parser.add_argument("--drive-root", type=Path, default=DEFAULT_DRIVE_ROOT)
    parser.add_argument(
        "--target", choices=("models", "datasets", "all"), default="models"
    )
    parser.add_argument("--langs", default="hi,ta,te,bn,mr")
    parser.add_argument("--include-st", action="store_true")
    parser.add_argument("--max-gb-per-run", type=float, default=DEFAULT_MAX_GB_PER_RUN)
    parser.add_argument("--shard-mb", type=float, default=DEFAULT_SHARD_MB)
    parser.add_argument("--allow-research-only", action="store_true")
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    result = run_backup(
        drive_root=args.drive_root,
        target=args.target,
        langs_arg=args.langs,
        include_st=args.include_st,
        max_gb_per_run=args.max_gb_per_run,
        shard_mb=args.shard_mb,
        allow_research_only=args.allow_research_only,
        verify_only=args.verify_only,
        dry_run=args.dry_run,
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


def _ensure_dataclass_export() -> type[ModelArchiveSpec]:
    _ = asdict
    return ModelArchiveSpec


if __name__ == "__main__":
    raise SystemExit(main())
