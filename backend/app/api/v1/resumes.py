"""Authenticated Resume PDF upload, preview/download, default selection, and deletion APIs."""

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile, status
from pymongo.asynchronous.database import AsyncDatabase

from app.api.deps import get_current_user
from app.db.client import get_database
from app.models.auth import UserPublic
from app.models.resumes import ResumeListResponse, ResumeOut
from app.services.resumes_service import ResumesService


router = APIRouter(prefix="/resumes", tags=["Resumes"])


@router.get("", response_model=ResumeListResponse)
async def list_resumes(
    current_user: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> ResumeListResponse:
    """List the authenticated user's uploaded resumes."""
    return await ResumesService(db).list_resumes(owner_id=current_user.id)


@router.post("", response_model=ResumeOut, status_code=status.HTTP_201_CREATED)
async def upload_resume(
    file: UploadFile = File(...),
    set_as_default: bool = Form(default=False),
    current_user: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> ResumeOut:
    """Upload a PDF resume from the browser into private storage."""
    raw_bytes = await file.read()
    return await ResumesService(db).upload_resume(
        owner_id=current_user.id,
        owner_email=current_user.email,
        filename=file.filename or "resume.pdf",
        content_type=file.content_type,
        raw_bytes=raw_bytes,
        set_as_default=set_as_default,
    )


@router.post("/{resume_id}/default", response_model=ResumeOut)
async def set_default_resume(
    resume_id: str,
    current_user: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> ResumeOut:
    """Mark a resume as the default attachment for campaigns."""
    return await ResumesService(db).set_default_resume(
        owner_id=current_user.id,
        resume_id=resume_id,
    )


@router.get("/{resume_id}/download")
async def download_resume(
    resume_id: str,
    disposition: str = Query(default="inline", pattern="^(inline|attachment)$"),
    current_user: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> Response:
    """Securely stream the user's PDF resume (requires authentication)."""
    meta, data = await ResumesService(db).get_resume_bytes(
        owner_id=current_user.id,
        resume_id=resume_id,
    )
    safe_filename = meta.filename.replace('"', "")
    return Response(
        content=data,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'{disposition}; filename="{safe_filename}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


@router.delete("/{resume_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_resume(
    resume_id: str,
    current_user: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> None:
    """Delete a resume from private storage and MongoDB."""
    await ResumesService(db).delete_resume(
        owner_id=current_user.id,
        resume_id=resume_id,
    )
