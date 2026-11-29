"""Private resume file storage abstraction and local filesystem adapter."""

from abc import ABC, abstractmethod
from pathlib import Path
import re
from uuid import uuid4

from fastapi import status

from app.core.config import get_settings
from app.core.exceptions import AppError


_SAFE_STORAGE_KEY_RE = re.compile(r"^[a-f0-9]{32}\.pdf$")


class ResumeStorageAdapter(ABC):
    """Provider-independent interface for private resume PDF storage."""

    @abstractmethod
    async def save(self, storage_key: str, data: bytes, content_type: str = "application/pdf") -> None:
        """Persist PDF bytes under an opaque storage key."""

    @abstractmethod
    async def read(self, storage_key: str) -> bytes:
        """Read PDF bytes for an authorized user."""

    @abstractmethod
    async def delete(self, storage_key: str) -> None:
        """Delete PDF bytes if present."""


class LocalPrivateResumeStorage(ResumeStorageAdapter):
    """Private local filesystem storage adapter with strict path-traversal protection."""

    def __init__(self, base_dir: str) -> None:
        self.base_dir = Path(base_dir).resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _resolve_safe_path(self, storage_key: str) -> Path:
        if not _SAFE_STORAGE_KEY_RE.match(storage_key):
            raise AppError(
                "Invalid storage key format.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="invalid_storage_key",
            )
        candidate = (self.base_dir / storage_key).resolve()
        if candidate.parent != self.base_dir:
            raise AppError(
                "Invalid storage path.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="path_traversal_blocked",
            )
        return candidate

    @staticmethod
    def generate_storage_key() -> str:
        """Generate an unpredictable UUID-based PDF storage key."""
        return f"{uuid4().hex}.pdf"

    async def save(self, storage_key: str, data: bytes, content_type: str = "application/pdf") -> None:
        target = self._resolve_safe_path(storage_key)
        target.write_bytes(data)

    async def read(self, storage_key: str) -> bytes:
        target = self._resolve_safe_path(storage_key)
        if not target.is_file():
            raise AppError(
                "Resume file could not be found in private storage.",
                status_code=status.HTTP_404_NOT_FOUND,
                code="resume_file_missing",
            )
        return target.read_bytes()

    async def delete(self, storage_key: str) -> None:
        target = self._resolve_safe_path(storage_key)
        if target.is_file():
            target.unlink()


def get_resume_storage() -> ResumeStorageAdapter:
    """Return the configured private resume storage adapter."""
    settings = get_settings()
    if settings.RESUME_STORAGE_BACKEND == "local":
        return LocalPrivateResumeStorage(settings.RESUME_LOCAL_DIR)
    raise AppError(
        f"Storage backend '{settings.RESUME_STORAGE_BACKEND}' is not yet enabled in this phase.",
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        code="storage_backend_unavailable",
    )
