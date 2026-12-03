"""Seed VaaniSetu 17+ GB non-symlink model weights cleanly into Google Cloud Storage.

Designed to run inside a Cloud Run Job (Google Cloud backbone) so 0 MB traverses
developer laptops, or with `--dry-run` locally to inspect the upload plan.
"""

from __future__ import annotations

import argparse
import base64
import fnmatch
import hashlib
import json
import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from huggingface_hub import HfApi, hf_hub_download


@dataclass(frozen=True)
class ModelSeedSpec:
    """Repository specification for read-only Cloud Run GCS volume seeding."""

    repo_id: str
    slug: str
    ignore_patterns: tuple[str, ...]


SEED_MODEL_SPECS: tuple[ModelSeedSpec, ...] = (
    ModelSeedSpec(
        repo_id="bodhan-ai/indic-transcribe-core",
        slug="indic-transcribe-core",
        ignore_patterns=("nemo/*", "pytorch_model.bin", "*.png", ".gitattributes"),
    ),
    ModelSeedSpec(
        repo_id="ai4bharat/indictrans2-indic-indic-1B",
        slug="indictrans2-indic-indic-1B",
        ignore_patterns=("nemo/*", "pytorch_model.bin", "*.png", ".gitattributes"),
    ),
    ModelSeedSpec(
        repo_id="ai4bharat/indictrans2-en-indic-dist-200M",
        slug="indictrans2-en-indic-dist-200M",
        ignore_patterns=("nemo/*", "pytorch_model.bin", "*.png", ".gitattributes"),
    ),
    ModelSeedSpec(
        repo_id="ai4bharat/indictrans2-indic-en-dist-200M",
        slug="indictrans2-indic-en-dist-200M",
        ignore_patterns=("nemo/*", "pytorch_model.bin", "*.png", ".gitattributes"),
    ),
    ModelSeedSpec(
        repo_id="bodhan-ai/indic-speak",
        slug="indic-speak",
        ignore_patterns=("nemo/*", "pytorch_model.bin", "*.png", ".gitattributes"),
    ),
)


def should_ignore_repo_file(rel_path: str, ignore_patterns: tuple[str, ...]) -> bool:
    """Return True if a repository file matches any ignored glob pattern."""
    clean = rel_path.lstrip("/")
    return any(fnmatch.fnmatch(clean, pat) for pat in ignore_patterns)


def _file_md5_b64(path: Path) -> str:
    h = hashlib.md5()  # noqa: S324
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return base64.b64encode(h.digest()).decode("ascii")


def plan_gcs_seed(
    *,
    bucket_name: str,
    prefix: str = "models",
    token: str | None = None,
    api: Any | None = None,
) -> list[dict[str, Any]]:
    """Build exact HF-to-GCS transfer plan without writing local files."""
    hf = api or HfApi()
    resolved_tok = token or os.environ.get("HF_TOKEN") or None
    clean_prefix = prefix.strip("/")
    plan: list[dict[str, Any]] = []

    for spec in SEED_MODEL_SPECS:
        info = hf.repo_info(spec.repo_id, files_metadata=True, token=resolved_tok)
        for sib in info.siblings or []:
            rfile = str(sib.rfilename)
            if should_ignore_repo_file(rfile, spec.ignore_patterns):
                continue
            blob_name = (
                f"{clean_prefix}/{spec.slug}/{rfile}" if clean_prefix else f"{spec.slug}/{rfile}"
            )
            plan.append(
                {
                    "repo_id": spec.repo_id,
                    "slug": spec.slug,
                    "filename": rfile,
                    "gcs_uri": f"gs://{bucket_name}/{blob_name}",
                    "blob_name": blob_name,
                    "size_bytes": int(sib.size or 0),
                }
            )
    return plan


def seed_gcs_models(
    *,
    bucket_name: str,
    prefix: str = "models",
    token: str | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Stream each required model file into GCS one by one, skipping existing matches."""
    resolved_tok = token or os.environ.get("HF_TOKEN") or None
    plan = plan_gcs_seed(bucket_name=bucket_name, prefix=prefix, token=resolved_tok)
    total_bytes = sum(item["size_bytes"] for item in plan)

    if dry_run:
        return {
            "bucket": bucket_name,
            "prefix": prefix.strip("/"),
            "dry_run": True,
            "file_count": len(plan),
            "total_gb": round(total_bytes / (1024**3), 3),
            "uploaded": 0,
            "skipped": 0,
        }

    from google.cloud import storage  # type: ignore[import-not-found]  # noqa: PLC0415

    client = storage.Client()
    bucket = client.bucket(bucket_name)

    uploaded = 0
    skipped = 0
    with tempfile.TemporaryDirectory(prefix="vaanisetu_gcs_seed_") as tmp_str:
        tmp_dir = Path(tmp_str)
        cache_dir = tmp_dir / "hf_cache"
        dl_dir = tmp_dir / "dl"
        cache_dir.mkdir(parents=True, exist_ok=True)
        dl_dir.mkdir(parents=True, exist_ok=True)

        for item in plan:
            blob = bucket.blob(item["blob_name"])
            if blob.exists() and item["size_bytes"] > 0:
                blob.reload()
                if blob.size == item["size_bytes"]:
                    skipped += 1
                    continue

            local_path = Path(
                hf_hub_download(
                    repo_id=item["repo_id"],
                    filename=item["filename"],
                    repo_type="model",
                    cache_dir=str(cache_dir),
                    local_dir=str(dl_dir),
                    token=resolved_tok,
                )
            )
            try:
                expected_md5 = _file_md5_b64(local_path)
                blob.md5_hash = expected_md5
                blob.upload_from_filename(str(local_path), timeout=900)
                uploaded += 1
            finally:
                if local_path.is_file():
                    local_path.unlink()
                shutil.rmtree(cache_dir, ignore_errors=True)
                cache_dir.mkdir(parents=True, exist_ok=True)

    return {
        "bucket": bucket_name,
        "prefix": prefix.strip("/"),
        "dry_run": False,
        "file_count": len(plan),
        "total_gb": round(total_bytes / (1024**3), 3),
        "uploaded": uploaded,
        "skipped": skipped,
    }


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for seeding VaaniSetu models into Google Cloud Storage."""
    parser = argparse.ArgumentParser(
        description="Seed VaaniSetu non-symlink Hugging Face weights into a GCS bucket."
    )
    parser.add_argument("--bucket", required=True, help="Target GCS bucket name (without gs://)")
    parser.add_argument("--prefix", default="models", help="Destination key prefix inside bucket")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    summary = seed_gcs_models(
        bucket_name=args.bucket,
        prefix=args.prefix,
        dry_run=args.dry_run,
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
