"""Resume management service with private storage isolation and PDF validation."""

import hashlib
from pathlib import Path
from bson import ObjectId
from fastapi import status
from pymongo.asynchronous.database import AsyncDatabase

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.db import collections
from app.db.repositories.base import serialize_id, utc_now
from app.models.resumes import ResumeListResponse, ResumeOut
from app.services.storage import LocalPrivateResumeStorage, ResumeStorageAdapter, get_resume_storage


def _to_resume_out(doc: dict) -> ResumeOut:
    serialized = serialize_id(doc)
    assert serialized is not None
    return ResumeOut(
        id=serialized["id"],
        filename=serialized["filename"],
        content_type=serialized["content_type"],
        size_bytes=serialized["size_bytes"],
        sha256=serialized["sha256"],
        is_default=bool(serialized.get("is_default", False)),
        storage_backend=serialized.get("storage_backend", "local"),
        created_at=serialized["created_at"],
        updated_at=serialized["updated_at"],
    )


class ResumesService:
    """Manages PDF validation, private storage, default selection, and deletion."""

    def __init__(self, db: AsyncDatabase, storage: ResumeStorageAdapter | None = None) -> None:
        self.db = db
        self.resumes = db[collections.RESUMES]
        self.audit_logs = db[collections.AUDIT_LOGS]
        self.storage = storage or get_resume_storage()

    @staticmethod
    def _validate_pdf(filename: str, content_type: str | None, raw_bytes: bytes) -> str:
        settings = get_settings()
        safe_name = Path(filename or "resume.pdf").name
        if not safe_name.lower().endswith(".pdf"):
            raise AppError(
                "Only .pdf resume files are accepted.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="invalid_file_extension",
            )
        if content_type and content_type.lower() not in (
            "application/pdf",
            "application/octet-stream",
            "application/x-pdf",
        ):
            raise AppError(
                "Invalid MIME type. Expected application/pdf.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="invalid_content_type",
            )
        if not raw_bytes:
            raise AppError(
                "Uploaded PDF file is empty.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="empty_file",
            )
        if len(raw_bytes) > settings.MAX_RESUME_UPLOAD_BYTES:
            raise AppError(
                f"Resume exceeds maximum allowed size of {settings.MAX_RESUME_UPLOAD_BYTES // (1024 * 1024)} MB.",
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                code="file_too_large",
            )
        if not raw_bytes.startswith(b"%PDF-"):
            raise AppError(
                "File content does not match a valid PDF document (%PDF- header missing).",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="invalid_pdf_magic_bytes",
            )
        return safe_name

    async def list_resumes(self, *, owner_id: str) -> ResumeListResponse:
        docs = (
            await self.resumes.find({"owner_id": owner_id})
            .sort("created_at", -1)
            .to_list(length=100)
        )
        items = [_to_resume_out(doc) for doc in docs]
        default_id = next((item.id for item in items if item.is_default), None)
        return ResumeListResponse(items=items, default_resume_id=default_id)

    async def upload_resume(
        self,
        *,
        owner_id: str,
        owner_email: str,
        filename: str,
        content_type: str | None,
        raw_bytes: bytes,
        set_as_default: bool = False,
    ) -> ResumeOut:
        safe_name = self._validate_pdf(filename, content_type, raw_bytes)
        sha256 = hashlib.sha256(raw_bytes).hexdigest()

        existing = await self.resumes.find_one({"owner_id": owner_id, "sha256": sha256})
        if existing:
            raise AppError(
                f"This exact PDF is already uploaded as '{existing['filename']}'.",
                status_code=status.HTTP_409_CONFLICT,
                code="duplicate_resume",
            )

        existing_count = await self.resumes.count_documents({"owner_id": owner_id})
        should_be_default = set_as_default or (existing_count == 0)
        if should_be_default:
            await self.resumes.update_many(
                {"owner_id": owner_id, "is_default": True},
                {"$set": {"is_default": False}},
            )

        storage_key = LocalPrivateResumeStorage.generate_storage_key()
        await self.storage.save(storage_key, raw_bytes, "application/pdf")

        settings = get_settings()
        now = utc_now()
        doc = {
            "owner_id": owner_id,
            "filename": safe_name,
            "storage_backend": settings.RESUME_STORAGE_BACKEND,
            "storage_key": storage_key,
            "content_type": "application/pdf",
            "size_bytes": len(raw_bytes),
            "sha256": sha256,
            "is_default": should_be_default,
            "created_at": now,
            "updated_at": now,
        }
        res = await self.resumes.insert_one(doc)
        doc["_id"] = res.inserted_id

        await self.audit_logs.insert_one(
            {
                "action": "resume_upload",
                "actor": owner_email,
                "title": f"Uploaded resume '{safe_name}'",
                "description": f"Size: {len(raw_bytes)} bytes | Default: {should_be_default}",
                "created_at": now,
            }
        )
        return _to_resume_out(doc)

    async def set_default_resume(self, *, owner_id: str, resume_id: str) -> ResumeOut:
        if not ObjectId.is_valid(resume_id):
            raise AppError("Invalid resume ID.", status_code=status.HTTP_400_BAD_REQUEST, code="invalid_id")

        target = await self.resumes.find_one({"_id": ObjectId(resume_id), "owner_id": owner_id})
        if not target:
            raise AppError("Resume not found.", status_code=status.HTTP_404_NOT_FOUND, code="not_found")

        now = utc_now()
        await self.resumes.update_many(
            {"owner_id": owner_id, "is_default": True},
            {"$set": {"is_default": False, "updated_at": now}},
        )
        await self.resumes.update_one(
            {"_id": ObjectId(resume_id), "owner_id": owner_id},
            {"$set": {"is_default": True, "updated_at": now}},
        )
        updated = await self.resumes.find_one({"_id": ObjectId(resume_id), "owner_id": owner_id})
        assert updated is not None
        return _to_resume_out(updated)

    async def get_resume_bytes(self, *, owner_id: str, resume_id: str) -> tuple[ResumeOut, bytes]:
        if not ObjectId.is_valid(resume_id):
            raise AppError("Invalid resume ID.", status_code=status.HTTP_400_BAD_REQUEST, code="invalid_id")
        doc = await self.resumes.find_one({"_id": ObjectId(resume_id), "owner_id": owner_id})
        if not doc:
            raise AppError("Resume not found.", status_code=status.HTTP_404_NOT_FOUND, code="not_found")

        data = await self.storage.read(doc["storage_key"])
        return _to_resume_out(doc), data

    async def delete_resume(self, *, owner_id: str, resume_id: str) -> None:
        if not ObjectId.is_valid(resume_id):
            raise AppError("Invalid resume ID.", status_code=status.HTTP_400_BAD_REQUEST, code="invalid_id")
        doc = await self.resumes.find_one({"_id": ObjectId(resume_id), "owner_id": owner_id})
        if not doc:
            raise AppError("Resume not found.", status_code=status.HTTP_404_NOT_FOUND, code="not_found")

        await self.storage.delete(doc["storage_key"])
        await self.resumes.delete_one({"_id": ObjectId(resume_id), "owner_id": owner_id})

        if doc.get("is_default"):
            remaining = (
                await self.resumes.find({"owner_id": owner_id})
                .sort("created_at", -1)
                .limit(1)
                .to_list(length=1)
            )
            if remaining:
                await self.resumes.update_one(
                    {"_id": remaining[0]["_id"]},
                    {"$set": {"is_default": True, "updated_at": utc_now()}},
                )
