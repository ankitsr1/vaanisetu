"""Publish exported CTranslate2 INT8 packs & manifest to Hugging Face Hub CDN."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

from backend.storage.hf_store import DEFAULT_HF_PACK_REPO, HuggingFacePackStore
from edge_export.build_pack_manifest import build_default_manifest

MT_CT2_SLUGS: tuple[tuple[str, str], ...] = (
    ("mt-ct2-indic-indic-320m-int8", "indictrans2-indic-indic-dist-320M"),
    ("mt-ct2-en-indic-200m-int8", "indictrans2-en-indic-dist-200M"),
    ("mt-ct2-indic-en-200m-int8", "indictrans2-indic-en-dist-200M"),
)


def publish_packs_to_hf(
    *,
    drive_root: Path,
    manifest_path: Path,
    repo_id: str = DEFAULT_HF_PACK_REPO,
    private: bool = False,
    dry_run: bool = False,
    store: HuggingFacePackStore | None = None,
) -> dict[str, Any]:
    """Upload exported CT2 INT8 pack directories and updated manifest JSON to HF Hub."""
    pack_store = store or HuggingFacePackStore(repo_id=repo_id, private=private)
    edge_dir = drive_root / "edge_packs"
    mt_dir = edge_dir / "mt_ct2_int8"

    uploaded: list[dict[str, Any]] = []
    for pack_id, slug in MT_CT2_SLUGS:
        local_dir = mt_dir / slug
        remote_path = f"mt_ct2_int8/{slug}.tar"
        cdn_url = pack_store.get_download_url(remote_path, repo_id=repo_id)
        if dry_run:
            exists = local_dir.is_dir() and (local_dir / "model.bin").is_file()
            uploaded.append(
                {
                    "pack_id": pack_id,
                    "local_dir": str(local_dir),
                    "exists": exists,
                    "remote_path": remote_path,
                    "download_url": cdn_url,
                    "dry_run": True,
                }
            )
            continue

        artifact = pack_store.upload_pack(
            local_dir, remote_path, pack_id=pack_id, repo_id=repo_id
        )
        uploaded.append(
            {
                "pack_id": artifact.pack_id,
                "remote_path": artifact.remote_path,
                "download_url": artifact.download_url,
                "size_bytes": artifact.size_bytes,
                "sha256": artifact.sha256,
            }
        )

    manifest = build_default_manifest(
        edge_packs_dir=edge_dir if edge_dir.is_dir() else None,
        hf_pack_repo=repo_id,
    )
    if not dry_run:
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        m_art = pack_store.upload_pack(
            manifest_path,
            "phase3_pack_manifest.json",
            pack_id="manifest",
            repo_id=repo_id,
        )
        uploaded.append(
            {
                "pack_id": "manifest",
                "remote_path": m_art.remote_path,
                "download_url": m_art.download_url,
                "size_bytes": m_art.size_bytes,
                "sha256": m_art.sha256,
            }
        )

    return {
        "repo_id": repo_id,
        "dry_run": dry_run,
        "uploaded": uploaded,
        "manifest_count": len(manifest["packs"]),
    }


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint to publish exported packs to ankitsrhbtu/vaanisetu-edge-packs."""
    parser = argparse.ArgumentParser(
        description="Publish VaaniSetu Edge packs to Hugging Face Hub."
    )
    parser.add_argument(
        "--drive-root",
        type=Path,
        default=Path("/content/drive/MyDrive/VaaniSetu_S2S"),
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=Path("benchmarks/phase3_pack_manifest.json"),
    )
    parser.add_argument(
        "--repo-id",
        default=os.environ.get("HF_PACK_REPO", DEFAULT_HF_PACK_REPO),
    )
    parser.add_argument("--private", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    result = publish_packs_to_hf(
        drive_root=args.drive_root,
        manifest_path=args.manifest,
        repo_id=args.repo_id,
        private=args.private,
        dry_run=args.dry_run,
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
