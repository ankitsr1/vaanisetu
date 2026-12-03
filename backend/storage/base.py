"""Abstract storage contract for hosting and verifying downloadable edge packs."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

from edge_export.build_pack_manifest import verify_file_sha256


@dataclass(frozen=True)
class PackStoreArtifact:
    """Published pack object metadata returned by BasePackStore.upload_pack."""

    pack_id: str
    remote_path: str
    download_url: str
    size_bytes: int
    sha256: str
    provider: str


class BasePackStore(ABC):
    """Pluggable CDN/object store interface for VaaniSetu Edge packs & manifests."""

    provider_name: str = "base"

    @abstractmethod
    def get_download_url(self, remote_path: str, *, repo_id: str | None = None) -> str:
        """Return an HTTPS CDN download URL for a pack object or upstream repo."""

    @abstractmethod
    def upload_pack(
        self,
        local_path: Path,
        remote_path: str,
        *,
        pack_id: str | None = None,
        repo_id: str | None = None,
    ) -> PackStoreArtifact:
        """Upload a verified file or directory archive to the remote store."""

    @abstractmethod
    def download_pack(
        self,
        remote_path: str,
        dest_path: Path,
        *,
        expected_sha256: str | None = None,
        repo_id: str | None = None,
    ) -> Path:
        """Download a pack artifact locally and verify its SHA-256 if provided."""

    def verify_sha256(self, file_path: Path, expected_sha256: str) -> None:
        """Verify local file SHA-256 digest; deletes file on mismatch if corrupt."""
        try:
            verify_file_sha256(file_path, expected_sha256)
        except ValueError:
            file_path.unlink(missing_ok=True)
            raise
