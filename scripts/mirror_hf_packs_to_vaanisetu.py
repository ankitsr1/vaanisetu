"""Zero-workspace-disk mirror utility from bhashasetu-edge-packs to vaanisetu-edge-packs.

Downloads one pack archive at a time into an isolated system temporary directory,
verifies byte length and Hugging Face LFS SHA-256 metadata, uploads directly to the
target repository via HuggingFacePackStore/HfApi, and deletes each temporary file
immediately so local laptop storage remains unaffected.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any

from huggingface_hub import HfApi, hf_hub_download

from backend.storage.hf_store import (
    CANONICAL_HF_PACK_REPO,
    HuggingFacePackStore,
    _resolve_read_and_write_tokens,
)
from edge_export.build_pack_manifest import validate_manifest_document

SOURCE_HF_REPO = "ankitsrhbtu/bhashasetu-edge-packs"
TARGET_HF_REPO = CANONICAL_HF_PACK_REPO

MODEL_CARD_README = """---
license: mit
tags:
  - vaanisetu
  - speech-to-speech
  - indictrans2
  - ctranslate2
  - int8
  - edge-ai
---

# VaaniSetu (वाणीसेतु · वाणीसेतुः) Edge Translation Packs

Official CTranslate2 INT8 quantized offline translation packs and SHA-256 manifests for
**VaaniSetu** (`https://vaanisetu.pages.dev`).

- **Organization:** [Quantum Mind Network](https://www.quantummindnetwork.com)
- **Principal Architect:** Ankit Srivastava (`ankit.srivastava@quantummindnetwork.com`)
- **Copyright:** © 2026 Quantum Mind Network

## Model Attributions & Licenses
- Built with **Indic-Transcribe-core** and **Indic-Speak** from **Bodhan AI / AI4Bharat**
  (*Indic Open Model License v1.0*).
- Includes **AI4Bharat IndicTrans2** distilled checkpoints (`indictrans2-indic-indic-dist-320M`,
  `indictrans2-en-indic-dist-200M`, `indictrans2-indic-en-dist-200M`) under the **MIT License**,
  quantized via CTranslate2 INT8.
- Tier 2 speech components credit **AI4Bharat IndicConformer** (`MIT`), **Oomni Mithi v1 Flash**
  (`Apache-2.0`), and **Silero VAD** (`MIT`).
"""

MIRROR_ARCHIVE_PATHS: tuple[str, ...] = (
    "mt_ct2_int8/indictrans2-indic-indic-dist-320M.tar",
    "mt_ct2_int8/indictrans2-en-indic-dist-200M.tar",
    "mt_ct2_int8/indictrans2-indic-en-dist-200M.tar",
)


def rewrite_manifest_for_repo(
    manifest: dict[str, Any],
    *,
    source_repo: str = SOURCE_HF_REPO,
    target_repo: str = TARGET_HF_REPO,
) -> dict[str, Any]:
    """Return a validated manifest with self-hosted pack URLs updated to target_repo."""
    updated_packs: list[dict[str, Any]] = []
    src_prefix = f"https://huggingface.co/{source_repo}/resolve/main/"
    dst_prefix = f"https://huggingface.co/{target_repo}/resolve/main/"
    for entry in manifest.get("packs", []):
        item = dict(entry)
        url = str(item.get("download_url", ""))
        if url.startswith(src_prefix):
            item["download_url"] = dst_prefix + url.removeprefix(src_prefix)
        updated_packs.append(item)
    rewritten = {**manifest, "packs": updated_packs}
    validate_manifest_document(rewritten)
    return rewritten


def _sha256_stream(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def mirror_hf_repo(
    *,
    source_repo: str = SOURCE_HF_REPO,
    target_repo: str = TARGET_HF_REPO,
    manifest_template_path: Path | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Stream-mirror CT2 packs, README model card, and manifest to vaanisetu-edge-packs."""
    read_tok, write_tok = _resolve_read_and_write_tokens()
    api = HfApi()

    if not dry_run:
        store = HuggingFacePackStore(
            repo_id=target_repo,
            read_token=read_tok,
            write_token=write_tok,
            api=api,
        )
        token = store._assert_write_capability(api, write_tok)
        api.create_repo(
            repo_id=target_repo,
            repo_type="model",
            private=False,
            exist_ok=True,
            token=token,
        )
    else:
        token = write_tok or read_tok

    src_info = api.repo_info(source_repo, files_metadata=True, token=read_tok)
    src_meta = {
        s.rfilename: {"size": s.size, "lfs": getattr(s, "lfs", None)}
        for s in (src_info.siblings or [])
    }

    mirrored: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="vaanisetu_hf_mirror_") as tmp_str:
        tmp_dir = Path(tmp_str)
        cache_dir = tmp_dir / "hf_cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        os.environ["HF_HUB_CACHE"] = str(cache_dir)

        for rel_path in MIRROR_ARCHIVE_PATHS:
            meta = src_meta.get(rel_path)
            if meta is None:
                raise FileNotFoundError(f"Missing {rel_path} in source repo {source_repo}")
            expected_size = meta["size"]
            expected_lfs_sha = (
                meta["lfs"].get("sha256")
                if isinstance(meta["lfs"], dict)
                else getattr(meta["lfs"], "sha256", None)
            )
            if dry_run:
                mirrored.append(
                    {
                        "path": rel_path,
                        "size_bytes": expected_size,
                        "lfs_sha256": expected_lfs_sha,
                        "dry_run": True,
                    }
                )
                continue

            local_copy = Path(
                hf_hub_download(
                    repo_id=source_repo,
                    filename=rel_path,
                    repo_type="model",
                    cache_dir=str(cache_dir),
                    local_dir=str(tmp_dir / "dl"),
                    token=read_tok,
                )
            )
            try:
                actual_size = local_copy.stat().st_size
                if expected_size and actual_size != expected_size:
                    raise ValueError(
                        f"Size mismatch for {rel_path}: expected {expected_size}, got {actual_size}"
                    )
                actual_sha = _sha256_stream(local_copy)
                if expected_lfs_sha and actual_sha != expected_lfs_sha:
                    raise ValueError(
                        f"LFS SHA-256 mismatch for {rel_path}: "
                        f"expected {expected_lfs_sha}, got {actual_sha}"
                    )
                api.upload_file(
                    path_or_fileobj=str(local_copy),
                    path_in_repo=rel_path,
                    repo_id=target_repo,
                    repo_type="model",
                    token=token,
                    commit_message=f"Mirror VaaniSetu CT2 INT8 pack {rel_path}",
                )
                mirrored.append(
                    {
                        "path": rel_path,
                        "size_bytes": actual_size,
                        "sha256": actual_sha,
                    }
                )
            finally:
                if local_copy.is_file():
                    local_copy.unlink()
                shutil.rmtree(cache_dir, ignore_errors=True)
                cache_dir.mkdir(parents=True, exist_ok=True)

        base_manifest_path = manifest_template_path or (
            Path(__file__).resolve().parents[1] / "benchmarks" / "phase3_pack_manifest.json"
        )
        manifest_obj = json.loads(base_manifest_path.read_text(encoding="utf-8"))
        rewritten = rewrite_manifest_for_repo(
            manifest_obj,
            source_repo=source_repo,
            target_repo=target_repo,
        )

        if not dry_run:
            readme_file = tmp_dir / "README.md"
            readme_file.write_text(MODEL_CARD_README, encoding="utf-8")
            api.upload_file(
                path_or_fileobj=str(readme_file),
                path_in_repo="README.md",
                repo_id=target_repo,
                repo_type="model",
                token=token,
                commit_message="Add VaaniSetu canonical model card and attributions",
            )

            manifest_file = tmp_dir / "phase3_pack_manifest.json"
            manifest_file.write_text(
                json.dumps(rewritten, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            api.upload_file(
                path_or_fileobj=str(manifest_file),
                path_in_repo="phase3_pack_manifest.json",
                repo_id=target_repo,
                repo_type="model",
                token=token,
                commit_message="Publish VaaniSetu v1.0.0 edge pack manifest",
            )

    return {
        "source_repo": source_repo,
        "target_repo": target_repo,
        "dry_run": dry_run,
        "mirrored_files": mirrored,
        "manifest_pack_count": len(rewritten.get("packs", [])),
    }


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint to mirror edge packs to ankitsrhbtu/vaanisetu-edge-packs."""
    parser = argparse.ArgumentParser(
        description="Mirror edge packs to ankitsrhbtu/vaanisetu-edge-packs"
    )
    parser.add_argument("--source-repo", default=SOURCE_HF_REPO)
    parser.add_argument("--target-repo", default=TARGET_HF_REPO)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    summary = mirror_hf_repo(
        source_repo=args.source_repo,
        target_repo=args.target_repo,
        dry_run=args.dry_run,
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
