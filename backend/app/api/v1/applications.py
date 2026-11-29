"""Authenticated Application Tracker APIs (status kept separate from email delivery)."""

from typing import Any
from bson import ObjectId
from fastapi import APIRouter, Depends, Query, status
from pydantic import Field
from pymongo.asynchronous.database import AsyncDatabase

from app.api.deps import get_current_user
from app.core.constants import ApplicationStatus
from app.core.exceptions import AppError
from app.db import collections
from app.db.client import get_database
from app.db.repositories.base import serialize_id, utc_now
from app.models.auth import UserPublic
from app.models.common import AppBaseModel


router = APIRouter(prefix="/applications", tags=["Applications"])


class ApplicationItemOut(AppBaseModel):
    id: str
    company_id: str
    company_name: str
    contact_id: str
    contact_email: str
    status: ApplicationStatus
    delivery_status: str | None = None
    notes: str | None = None
    sent_at: Any | None = None
    received_at: Any | None = None
    last_status_change_at: Any | None = None


class ApplicationUpdateRequest(AppBaseModel):
    status: ApplicationStatus | None = None
    notes: str | None = Field(default=None, max_length=1000)


@router.get("", response_model=list[ApplicationItemOut])
async def list_applications(
    q: str = Query(default="", max_length=200),
    status_filter: str = Query(default="", alias="status"),
    _: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> list[ApplicationItemOut]:
    """List all tracked internship applications with company, contact, and separate delivery status."""
    query: dict[str, Any] = {}
    if status_filter.strip():
        query["status"] = status_filter.strip()

    apps = await db[collections.APPLICATIONS].find(query).sort("updated_at", -1).to_list(length=500)
    results: list[ApplicationItemOut] = []
    search_lower = q.strip().lower()

    for doc in apps:
        serialized = serialize_id(doc)
        assert serialized is not None
        comp_name = "Unknown Company"
        if ObjectId.is_valid(serialized["company_id"]):
            comp = await db[collections.COMPANIES].find_one({"_id": ObjectId(serialized["company_id"])})
            if comp:
                comp_name = comp["name"]
        contact_email = ""
        if ObjectId.is_valid(serialized["contact_id"]):
            cont = await db[collections.CONTACTS].find_one({"_id": ObjectId(serialized["contact_id"])})
            if cont:
                contact_email = cont["email"]

        if search_lower and search_lower not in comp_name.lower() and search_lower not in contact_email.lower():
            continue

        log_doc = await db[collections.EMAIL_LOGS].find_one(
            {"company_id": serialized["company_id"], "contact_id": serialized["contact_id"]}
        )
        results.append(
            ApplicationItemOut(
                id=serialized["id"],
                company_id=serialized["company_id"],
                company_name=comp_name,
                contact_id=serialized["contact_id"],
                contact_email=contact_email,
                status=ApplicationStatus(serialized["status"]),
                delivery_status=log_doc.get("delivery_status") if log_doc else None,
                notes=serialized.get("notes"),
                sent_at=(log_doc.get("sent_at") if log_doc else None) or serialized.get("sent_at"),
                received_at=serialized.get("received_at"),
                last_status_change_at=serialized.get("last_status_change_at"),
            )
        )
    return results


@router.patch("/{application_id}", response_model=ApplicationItemOut)
async def update_application(
    application_id: str,
    payload: ApplicationUpdateRequest,
    current_user: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> ApplicationItemOut:
    """Update application progress status or notes."""
    if not ObjectId.is_valid(application_id):
        raise AppError("Invalid application ID.", status_code=status.HTTP_400_BAD_REQUEST, code="invalid_id")
    existing = await db[collections.APPLICATIONS].find_one({"_id": ObjectId(application_id)})
    if not existing:
        raise AppError("Application not found.", status_code=status.HTTP_404_NOT_FOUND, code="not_found")

    now = utc_now()
    updates: dict[str, Any] = {"updated_at": now}
    data = payload.model_dump(exclude_unset=True)
    if "status" in data and data["status"] is not None:
        updates["status"] = data["status"].value
        updates["last_status_change_at"] = now
    if "notes" in data:
        updates["notes"] = data["notes"]

    await db[collections.APPLICATIONS].update_one({"_id": ObjectId(application_id)}, {"$set": updates})
    await db[collections.AUDIT_LOGS].insert_one(
        {
            "action": "application_updated",
            "actor": current_user.email,
            "title": f"Updated application {application_id}",
            "description": f"Status: {updates.get('status', existing.get('status'))}",
            "created_at": now,
        }
    )

    items = await list_applications(q="", status_filter="", _=current_user, db=db)
    for item in items:
        if item.id == application_id:
            return item
    raise AppError("Application not found.", status_code=status.HTTP_404_NOT_FOUND, code="not_found")
