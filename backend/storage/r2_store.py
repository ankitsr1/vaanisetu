"""Optional Cloudflare R2 pack store adapter (disabled unless R2 env vars exist)."""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from backend.storage.base import BasePackStore, PackStoreArtifact
from backend.storage.hf_store import HuggingFacePackStore
from edge_export.verify_edge_asr import sha256_file

REQUIRED_R2_ENV_VARS: tuple[str, ...] = (
    "R2_ACCOUNT_ID",
    "R2_ACCESS_KEY_ID",
    "R2_SECRET_ACCESS_KEY",
    "R2_BUCKET",
)


def is_r2_configured(env: Mapping[str, str] | None = None) -> bool:
    """Return True only when all 4 Cloudflare R2 credentials are present and non-empty."""
    source = env if env is not None else os.environ
    return all(bool(str(source.get(key, "")).strip()) for key in REQUIRED_R2_ENV_VARS)


class R2PackStore(BasePackStore):
    """Optional S3-compatible Cloudflare R2 pack adapter for future use."""

    provider_name = "cloudflare_r2"

    def __init__(
        self,
        *,
        account_id: str | None = None,
        access_key_id: str | None = None,
        secret_access_key: str | None = None,
        bucket: str | None = None,
        public_base_url: str | None = None,
        s3_client: Any | None = None,
    ) -> None:
        self.account_id = (account_id or os.environ.get("R2_ACCOUNT_ID", "")).strip()
        self.access_key_id = (access_key_id or os.environ.get("R2_ACCESS_KEY_ID", "")).strip()
        self.secret_access_key = (
            secret_access_key or os.environ.get("R2_SECRET_ACCESS_KEY", "")
        ).strip()
        self.bucket = (bucket or os.environ.get("R2_BUCKET", "")).strip()
        self.public_base_url = (
            public_base_url or os.environ.get("R2_PUBLIC_BASE_URL", "")
        ).strip()
        if not all((self.account_id, self.access_key_id, self.secret_access_key, self.bucket)):
            raise RuntimeError(
                "Cloudflare R2 is not configured. Set R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, "
                "R2_SECRET_ACCESS_KEY, and R2_BUCKET in .env or use HuggingFacePackStore."
            )
        self._s3 = s3_client

    def _get_s3(self) -> Any:
        if self._s3 is not None:
            return self._s3
        import boto3  # type: ignore[import-not-found]  # noqa: PLC0415

        self._s3 = boto3.client(
            "s3",
            endpoint_url=f"https://{self.account_id}.r2.cloudflarestorage.com",
            aws_access_key_id=self.access_key_id,
            aws_secret_access_key=self.secret_access_key,
            region_name="auto",
        )
        return self._s3

    def get_download_url(self, remote_path: str, *, repo_id: str | None = None) -> str:
        """Build public HTTPS R2 custom domain / r2.dev CDN URL."""
        _ = repo_id
        clean_path = remote_path.lstrip("/")
        if self.public_base_url:
            return f"{self.public_base_url.rstrip('/')}/{clean_path}"
        return f"https://{self.bucket}.{self.account_id}.r2.cloudflarestorage.com/{clean_path}"

    def upload_pack(
        self,
        local_path: Path,
        remote_path: str,
        *,
        pack_id: str | None = None,
        repo_id: str | None = None,
    ) -> PackStoreArtifact:
        """Upload pack artifact bytes to R2 bucket."""
        _ = repo_id
        if not local_path.is_file():
            raise FileNotFoundError(f"Expected file artifact for R2 upload: {local_path}")
        clean_path = remote_path.lstrip("/")
        client = self._get_s3()
        client.upload_file(str(local_path), self.bucket, clean_path)
        return PackStoreArtifact(
            pack_id=pack_id or local_path.stem,
            remote_path=clean_path,
            download_url=self.get_download_url(clean_path),
            size_bytes=local_path.stat().st_size,
            sha256=sha256_file(local_path),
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
        """Download pack from R2 and verify SHA-256 digest if provided."""
        _ = repo_id
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        clean_path = remote_path.lstrip("/")
        client = self._get_s3()
        client.download_file(self.bucket, clean_path, str(dest_path))
        if expected_sha256:
            self.verify_sha256(dest_path, expected_sha256)
        return dest_path


def resolve_pack_store(*, repo_id: str | None = None) -> BasePackStore:
    """Return R2PackStore only if R2 env vars exist; otherwise default to HuggingFacePackStore."""
    if is_r2_configured():
        return R2PackStore()
    return HuggingFacePackStore(repo_id=repo_id)
