"""Primary zero-cost Edge Pack CDN store backed by Hugging Face Hub."""

from __future__ import annotations

import os
import tarfile
import tempfile
from pathlib import Path
from typing import Any

from backend.storage.base import BasePackStore, PackStoreArtifact
from edge_export.verify_edge_asr import sha256_file
from scripts.run_s2s_benchmark import _is_valid_hf_token, load_dotenv_file

DEFAULT_HF_PACK_REPO = "ankitsrhbtu/vaanisetu-edge-packs"
CANONICAL_HF_PACK_REPO = DEFAULT_HF_PACK_REPO
LEGACY_HF_PACK_REPO = "ankitsrhbtu/bhashasetu-edge-packs"
HF_RESOLVE_BASE = "https://huggingface.co"


def _resolve_read_and_write_tokens(
    *,
    read_token: str | None = None,
    write_token: str | None = None,
    dotenv_path: Path | None = None,
) -> tuple[str | None, str | None]:
    env_file = dotenv_path or (Path(__file__).resolve().parents[2] / ".env")
    loaded = load_dotenv_file(env_file) if env_file.is_file() else {}

    def _pick(*candidates: str | None) -> str | None:
        for cand in candidates:
            if cand and _is_valid_hf_token(cand):
                return cand.strip()
        return None

    r_tok = _pick(read_token, os.environ.get("HF_TOKEN"), loaded.get("HF_TOKEN"))
    w_tok = _pick(
        write_token,
        os.environ.get("HF_WRITE_TOKEN"),
        loaded.get("HF_WRITE_TOKEN"),
        r_tok,
    )
    return r_tok, w_tok


class HuggingFacePackStore(BasePackStore):
    """Serve & publish CTranslate2 INT8 packs and manifests via Hugging Face Hub CDN."""

    provider_name = "huggingface_hub"

    def __init__(
        self,
        *,
        repo_id: str | None = None,
        read_token: str | None = None,
        write_token: str | None = None,
        api: Any | None = None,
        private: bool = False,
        dotenv_path: Path | None = None,
    ) -> None:
        r_tok, w_tok = _resolve_read_and_write_tokens(
            read_token=read_token, write_token=write_token, dotenv_path=dotenv_path
        )
        self.repo_id = (
            repo_id
            or os.environ.get("HF_PACK_REPO", "").strip()
            or DEFAULT_HF_PACK_REPO
        )
        self._read_token = r_tok
        self._write_token = w_tok
        self._api = api
        self.private = private

    def _get_api(self) -> Any:
        if self._api is not None:
            return self._api
        from huggingface_hub import HfApi  # noqa: PLC0415

        self._api = HfApi(token=self._write_token or self._read_token)
        return self._api

    def get_download_url(self, remote_path: str, *, repo_id: str | None = None) -> str:
        """Build direct Hugging Face Hub HTTPS resolve URL."""
        target_repo = (repo_id or self.repo_id).strip("/")
        clean_path = remote_path.lstrip("/")
        return f"{HF_RESOLVE_BASE}/{target_repo}/resolve/main/{clean_path}"

    def _assert_write_capability(self, api: Any, token: str | None) -> str:
        if not token:
            raise PermissionError(
                "No valid HF write token configured. Add "
                "HF_WRITE_TOKEN=<write_or_fine_grained_token> "
                "to .env before uploading custom packs to Hugging Face Hub."
            )
        if hasattr(api, "whoami"):
            info = api.whoami(token=token)
            tok = info.get("auth", {}).get("accessToken", {}) if isinstance(info, dict) else {}
            role = tok.get("role") if isinstance(tok, dict) else None
            if role == "read":
                raise PermissionError(
                    "Configured Hugging Face token has 'read' role only and cannot upload packs. "
                    "Create a write or repo-write token and set HF_WRITE_TOKEN in .env."
                )
            if role == "fineGrained":
                fg = tok.get("fineGrained") or {}
                scoped = fg.get("scoped") or []
                perms = {
                    str(perm)
                    for item in scoped
                    if isinstance(item, dict)
                    for perm in (item.get("permissions") or [])
                }
                if not perms.intersection({"repo.write", "repo.content.write"}):
                    raise PermissionError(
                        "Configured fine-grained HF token lacks 'repo.write' permission. "
                        "Enable repo.write on ankitsrhbtu or add HF_WRITE_TOKEN to .env."
                    )
        return token

    def upload_pack(
        self,
        local_path: Path,
        remote_path: str,
        *,
        pack_id: str | None = None,
        repo_id: str | None = None,
    ) -> PackStoreArtifact:
        """Upload a file or directory (.tar bundled cleanly on temp disk) to HF Hub."""
        target_repo = (repo_id or self.repo_id).strip("/")
        api = self._get_api()
        token = self._assert_write_capability(api, self._write_token)

        clean_remote = remote_path.lstrip("/")
        if hasattr(api, "create_repo"):
            api.create_repo(
                repo_id=target_repo,
                repo_type="model",
                private=self.private,
                exist_ok=True,
                token=token,
            )

        if local_path.is_dir():
            if not clean_remote.endswith(".tar"):
                clean_remote = f"{clean_remote}.tar"
            with tempfile.TemporaryDirectory(prefix="hf_pack_tar_") as td:
                tar_path = Path(td) / Path(clean_remote).name
                with tarfile.open(tar_path, "w") as tf:
                    for file_item in sorted(local_path.rglob("*")):
                        if file_item.is_file():
                            tf.add(file_item, arcname=file_item.relative_to(local_path).as_posix())
                size_bytes = tar_path.stat().st_size
                digest = sha256_file(tar_path)
                api.upload_file(
                    path_or_fileobj=str(tar_path),
                    path_in_repo=clean_remote,
                    repo_id=target_repo,
                    repo_type="model",
                    token=token,
                )
        else:
            if not local_path.is_file():
                raise FileNotFoundError(f"Pack artifact not found: {local_path}")
            size_bytes = local_path.stat().st_size
            digest = sha256_file(local_path)
            api.upload_file(
                path_or_fileobj=str(local_path),
                path_in_repo=clean_remote,
                repo_id=target_repo,
                repo_type="model",
                token=token,
            )

        return PackStoreArtifact(
            pack_id=pack_id or Path(clean_remote).stem,
            remote_path=clean_remote,
            download_url=self.get_download_url(clean_remote, repo_id=target_repo),
            size_bytes=size_bytes,
            sha256=digest,
            provider=self.provider_name,
        )

    def download_pack(
        self,
        remote_path: str,
        dest_path: Path,
        *,
        expected_sha256: str | None = None,
        repo_id: str | None = None,
    ) -> Path:
        """Download a pack file from HF Hub CDN and enforce SHA-256 verification."""
        target_repo = (repo_id or self.repo_id).strip("/")
        clean_remote = remote_path.lstrip("/")
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        api = self._get_api()
        downloaded = Path(
            api.hf_hub_download(
                repo_id=target_repo,
                filename=clean_remote,
                repo_type="model",
                local_dir=str(dest_path.parent),
                token=self._read_token,
            )
        )
        if downloaded.resolve() != dest_path.resolve():
            dest_path.write_bytes(downloaded.read_bytes())
        if expected_sha256:
            self.verify_sha256(dest_path, expected_sha256)
        return dest_path
