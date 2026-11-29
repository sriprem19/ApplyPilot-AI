"""Companies, contacts, and browser CSV preview/import service."""

import csv
import io
import re
from typing import Any

from bson import ObjectId
from email_validator import EmailNotValidError, validate_email
from fastapi import status
from pymongo.asynchronous.database import AsyncDatabase

from app.core.constants import ApplicationStatus
from app.core.exceptions import AppError
from app.db import collections
from app.db.repositories.base import serialize_id, utc_now
from app.models.companies import (
    CompanyCreateRequest,
    CompanyListResponse,
    CompanyUpdateRequest,
    CompanyWithContactsOut,
    ContactCreateRequest,
    ContactOut,
    ContactUpdateRequest,
    CsvConfirmRequest,
    CsvConfirmResponse,
    CsvIssueItem,
    CsvPreviewResponse,
    CsvValidContactItem,
)


def normalize_company_name(name: str) -> str:
    """Normalize company name for case-insensitive duplicate matching."""
    return re.sub(r"\s+", " ", name.strip().lower())


def decode_csv_bytes(raw_bytes: bytes) -> tuple[str, str]:
    """Detect CSV encoding cleanly across UTF-8, Windows-1252, and Latin-1."""
    if not raw_bytes or not raw_bytes.strip():
        raise AppError(
            "Uploaded CSV file is empty.",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="empty_csv",
        )
    if b"\x00" in raw_bytes[:1024]:
        raise AppError(
            "Uploaded file appears to be binary rather than a text CSV.",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="invalid_csv_content",
        )

    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw_bytes.decode(encoding), encoding
        except UnicodeDecodeError:
            continue

    raise AppError(
        "Unable to decode CSV file encoding.",
        status_code=status.HTTP_400_BAD_REQUEST,
        code="csv_encoding_error",
    )


def _pick_column(row: dict[str, str], *candidates: str) -> str:
    lowered = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k is not None}
    for cand in candidates:
        if cand in lowered and lowered[cand]:
            return lowered[cand]
    return ""


def _split_emails(raw_value: str) -> list[str]:
    parts = re.split(r"[;,\n\r]+", raw_value)
    return [p.strip() for p in parts if p.strip()]


class CompaniesService:
    """Business logic for companies, contacts, and browser CSV import."""

    def __init__(self, db: AsyncDatabase) -> None:
        self.db = db
        self.companies = db[collections.COMPANIES]
        self.contacts = db[collections.CONTACTS]
        self.applications = db[collections.APPLICATIONS]
        self.audit_logs = db[collections.AUDIT_LOGS]

    async def preview_csv(self, *, filename: str, raw_bytes: bytes) -> CsvPreviewResponse:
        text, encoding = decode_csv_bytes(raw_bytes)
        reader = csv.DictReader(io.StringIO(text))
        if not reader.fieldnames:
            raise AppError(
                "CSV file is missing a header row.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="missing_csv_headers",
            )

        normalized_headers = {h.strip().lower() for h in reader.fieldnames if h}
        has_company_col = any(
            c in normalized_headers for c in ("company name", "company", "organization")
        )
        has_email_col = any(
            c in normalized_headers
            for c in ("public recruitment email", "email", "hr email", "recruitment email", "contact email")
        )
        if not has_company_col or not has_email_col:
            raise AppError(
                "CSV must contain company name and email columns (e.g., 'Company Name' and 'Public Recruitment Email').",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="invalid_csv_columns",
            )

        existing_emails: set[str] = set()
        async for doc in self.contacts.find({}, {"email": 1}):
            if doc.get("email"):
                existing_emails.add(str(doc["email"]).lower())

        existing_companies: set[str] = set()
        async for doc in self.companies.find({}, {"normalized_name": 1}):
            if doc.get("normalized_name"):
                existing_companies.add(str(doc["normalized_name"]))

        seen_in_csv: set[str] = set()
        new_company_names: set[str] = set()
        valid_contacts: list[CsvValidContactItem] = []
        invalid_records: list[CsvIssueItem] = []
        duplicate_records: list[CsvIssueItem] = []

        total_rows = 0
        for idx, row in enumerate(reader, start=2):
            if not any((v or "").strip() for v in row.values()):
                continue
            total_rows += 1

            company_name = _pick_column(row, "company name", "company", "organization")
            raw_email_cell = _pick_column(
                row,
                "public recruitment email",
                "email",
                "hr email",
                "recruitment email",
                "contact email",
            )
            industry = _pick_column(row, "industry / focus", "industry", "focus") or None
            location = (
                _pick_column(
                    row,
                    "hyderabad location / role evidence",
                    "location",
                    "city",
                )
                or "Hyderabad, India"
            )
            contact_name = _pick_column(row, "contact name", "hr name", "name") or None
            contact_role = _pick_column(row, "role", "title") or None
            contact_type = _pick_column(row, "contact type") or None
            website = _pick_column(row, "official website", "website", "url") or None
            careers_url = (
                _pick_column(row, "official careers / hiring source", "careers url", "careers")
                or None
            )
            verification_evidence = (
                _pick_column(row, "verification evidence", "verification") or None
            )
            contact_category = _pick_column(row, "contact category", "category") or None

            if not company_name:
                invalid_records.append(
                    CsvIssueItem(
                        row_number=idx,
                        company_name="",
                        raw_email=raw_email_cell,
                        reason="Missing company name.",
                    )
                )
                continue

            emails = _split_emails(raw_email_cell)
            if not emails:
                invalid_records.append(
                    CsvIssueItem(
                        row_number=idx,
                        company_name=company_name,
                        raw_email="",
                        reason="Missing email address.",
                    )
                )
                continue

            norm_company = normalize_company_name(company_name)
            company_exists = norm_company in existing_companies

            for candidate_email in emails:
                try:
                    validated = validate_email(candidate_email, check_deliverability=False)
                    clean_email = validated.normalized.lower()
                except EmailNotValidError as exc:
                    invalid_records.append(
                        CsvIssueItem(
                            row_number=idx,
                            company_name=company_name,
                            raw_email=candidate_email,
                            reason=f"Invalid email syntax: {exc}",
                        )
                    )
                    continue

                if clean_email in existing_emails:
                    duplicate_records.append(
                        CsvIssueItem(
                            row_number=idx,
                            company_name=company_name,
                            raw_email=clean_email,
                            reason="Already exists in database.",
                        )
                    )
                    continue

                if clean_email in seen_in_csv:
                    duplicate_records.append(
                        CsvIssueItem(
                            row_number=idx,
                            company_name=company_name,
                            raw_email=clean_email,
                            reason="Duplicate email within uploaded CSV.",
                        )
                    )
                    continue

                seen_in_csv.add(clean_email)
                if not company_exists:
                    new_company_names.add(norm_company)

                valid_contacts.append(
                    CsvValidContactItem(
                        row_number=idx,
                        company_name=company_name,
                        industry=industry,
                        location=location,
                        email=clean_email,
                        contact_name=contact_name,
                        contact_role=contact_role,
                        contact_type=contact_type,
                        website=website,
                        careers_url=careers_url,
                        verification_evidence=verification_evidence,
                        contact_category=contact_category,
                        company_exists=company_exists,
                    )
                )

        if total_rows == 0:
            raise AppError(
                "CSV file contains headers but no data rows.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="no_csv_rows",
            )

        return CsvPreviewResponse(
            filename=filename,
            detected_encoding=encoding,
            total_rows=total_rows,
            valid_count=len(valid_contacts),
            invalid_count=len(invalid_records),
            duplicate_count=len(duplicate_records),
            companies_to_create=len(new_company_names),
            valid_contacts=valid_contacts,
            invalid_records=invalid_records,
            duplicate_records=duplicate_records,
        )

    async def confirm_csv_import(
        self, *, payload: CsvConfirmRequest, user_email: str
    ) -> CsvConfirmResponse:
        now = utc_now()
        companies_created = 0
        companies_matched = 0
        contacts_created = 0
        duplicates_skipped = 0
        invalid_skipped = 0
        applications_initialized = 0

        company_cache: dict[str, ObjectId] = {}
        matched_company_ids: set[str] = set()

        for item in payload.contacts:
            try:
                clean_email = validate_email(item.email, check_deliverability=False).normalized.lower()
            except EmailNotValidError:
                invalid_skipped += 1
                continue

            if await self.contacts.find_one({"email": clean_email}):
                duplicates_skipped += 1
                continue

            norm_name = normalize_company_name(item.company_name)
            if not norm_name:
                invalid_skipped += 1
                continue

            company_oid = company_cache.get(norm_name)
            if company_oid is None:
                existing_company = await self.companies.find_one({"normalized_name": norm_name})
                if existing_company:
                    company_oid = existing_company["_id"]
                    if str(company_oid) not in matched_company_ids:
                        companies_matched += 1
                        matched_company_ids.add(str(company_oid))
                else:
                    res = await self.companies.insert_one(
                        {
                            "name": item.company_name.strip(),
                            "normalized_name": norm_name,
                            "industry": item.industry,
                            "location": item.location or "Hyderabad, India",
                            "website": item.website,
                            "careers_url": item.careers_url,
                            "notes": None,
                            "created_at": now,
                            "updated_at": now,
                        }
                    )
                    company_oid = res.inserted_id
                    companies_created += 1
                company_cache[norm_name] = company_oid

            contact_res = await self.contacts.insert_one(
                {
                    "company_id": str(company_oid),
                    "name": item.contact_name,
                    "role": item.contact_role,
                    "email": clean_email,
                    "phone": None,
                    "source": f"csv:{payload.filename}",
                    "contact_type": item.contact_type,
                    "contact_category": item.contact_category,
                    "verification_evidence": item.verification_evidence,
                    "careers_url": item.careers_url,
                    "created_at": now,
                    "updated_at": now,
                }
            )
            contacts_created += 1

            # Initialize application record in Not Applied state if absent
            existing_app = await self.applications.find_one(
                {"company_id": str(company_oid), "contact_id": str(contact_res.inserted_id)}
            )
            if not existing_app:
                await self.applications.insert_one(
                    {
                        "company_id": str(company_oid),
                        "contact_id": str(contact_res.inserted_id),
                        "status": ApplicationStatus.NOT_APPLIED.value,
                        "notes": None,
                        "last_status_change_at": now,
                        "created_at": now,
                        "updated_at": now,
                    }
                )
                applications_initialized += 1

        if contacts_created > 0 or companies_created > 0:
            await self.audit_logs.insert_one(
                {
                    "action": "csv_import",
                    "actor": user_email,
                    "title": f"Imported {contacts_created} contacts from CSV",
                    "description": (
                        f"File: {payload.filename} | New companies: {companies_created}, "
                        f"Matched: {companies_matched}, Contacts: {contacts_created}"
                    ),
                    "created_at": now,
                }
            )

        return CsvConfirmResponse(
            companies_created=companies_created,
            companies_matched=companies_matched,
            contacts_created=contacts_created,
            duplicates_skipped=duplicates_skipped,
            invalid_skipped=invalid_skipped,
            applications_initialized=applications_initialized,
        )

    async def list_companies(
        self, *, search: str = "", industry: str = ""
    ) -> CompanyListResponse:
        query: dict[str, Any] = {}
        if search.strip():
            escaped = re.escape(search.strip())
            # Also match companies whose contacts match the search email
            matching_contact_company_ids = [
                doc["company_id"]
                async for doc in self.contacts.find(
                    {"email": {"$regex": escaped, "$options": "i"}}, {"company_id": 1}
                )
                if doc.get("company_id")
            ]
            or_clauses: list[dict[str, Any]] = [
                {"name": {"$regex": escaped, "$options": "i"}},
                {"industry": {"$regex": escaped, "$options": "i"}},
                {"location": {"$regex": escaped, "$options": "i"}},
            ]
            valid_oids = [ObjectId(cid) for cid in matching_contact_company_ids if ObjectId.is_valid(cid)]
            if valid_oids:
                or_clauses.append({"_id": {"$in": valid_oids}})
            query["$or"] = or_clauses

        if industry.strip():
            query["industry"] = {"$regex": re.escape(industry.strip()), "$options": "i"}

        company_docs = await self.companies.find(query).sort("name", 1).to_list(length=500)
        all_contacts = await self.contacts.find({}).sort("created_at", 1).to_list(length=2000)

        contacts_by_company: dict[str, list[ContactOut]] = {}
        for cdoc in all_contacts:
            serialized = serialize_id(cdoc)
            assert serialized is not None
            cid = serialized["company_id"]
            contacts_by_company.setdefault(cid, []).append(ContactOut(**serialized))

        items: list[CompanyWithContactsOut] = []
        for comp in company_docs:
            serialized = serialize_id(comp)
            assert serialized is not None
            cid = serialized["id"]
            items.append(
                CompanyWithContactsOut(
                    **serialized,
                    contacts=contacts_by_company.get(cid, []),
                )
            )

        total_companies = await self.companies.count_documents({})
        total_contacts = await self.contacts.count_documents({})
        return CompanyListResponse(
            items=items,
            total_companies=total_companies,
            total_contacts=total_contacts,
        )

    async def create_company(self, payload: CompanyCreateRequest) -> CompanyWithContactsOut:
        norm = normalize_company_name(payload.name)
        if await self.companies.find_one({"normalized_name": norm}):
            raise AppError(
                f"Company '{payload.name}' already exists.",
                status_code=status.HTTP_409_CONFLICT,
                code="duplicate_company",
            )

        if payload.initial_contact_email:
            if await self.contacts.find_one({"email": payload.initial_contact_email.lower()}):
                raise AppError(
                    f"Contact email '{payload.initial_contact_email}' already exists.",
                    status_code=status.HTTP_409_CONFLICT,
                    code="duplicate_contact",
                )

        now = utc_now()
        comp_doc = {
            "name": payload.name.strip(),
            "normalized_name": norm,
            "industry": payload.industry,
            "location": payload.location,
            "website": payload.website,
            "careers_url": payload.careers_url,
            "notes": payload.notes,
            "created_at": now,
            "updated_at": now,
        }
        res = await self.companies.insert_one(comp_doc)
        comp_doc["_id"] = res.inserted_id
        comp_serialized = serialize_id(comp_doc)
        assert comp_serialized is not None

        contacts: list[ContactOut] = []
        if payload.initial_contact_email:
            contact_out = await self.add_contact(
                company_id=comp_serialized["id"],
                payload=ContactCreateRequest(
                    email=payload.initial_contact_email,
                    name=payload.initial_contact_name,
                    role=payload.initial_contact_role,
                    source="manual",
                ),
            )
            contacts.append(contact_out)

        return CompanyWithContactsOut(**comp_serialized, contacts=contacts)

    async def update_company(
        self, company_id: str, payload: CompanyUpdateRequest
    ) -> CompanyWithContactsOut:
        if not ObjectId.is_valid(company_id):
            raise AppError("Invalid company ID.", status_code=status.HTTP_400_BAD_REQUEST, code="invalid_id")
        existing = await self.companies.find_one({"_id": ObjectId(company_id)})
        if not existing:
            raise AppError("Company not found.", status_code=status.HTTP_404_NOT_FOUND, code="not_found")

        updates: dict[str, Any] = {"updated_at": utc_now()}
        data = payload.model_dump(exclude_unset=True)
        if "name" in data and data["name"]:
            norm = normalize_company_name(data["name"])
            conflict = await self.companies.find_one(
                {"normalized_name": norm, "_id": {"$ne": ObjectId(company_id)}}
            )
            if conflict:
                raise AppError("Another company with this name already exists.", status_code=status.HTTP_409_CONFLICT, code="duplicate_company")
            updates["name"] = data["name"].strip()
            updates["normalized_name"] = norm
        for field in ("industry", "location", "website", "careers_url", "notes"):
            if field in data:
                updates[field] = data[field]

        await self.companies.update_one({"_id": ObjectId(company_id)}, {"$set": updates})
        updated = await self.companies.find_one({"_id": ObjectId(company_id)})
        serialized = serialize_id(updated)
        assert serialized is not None
        cdocs = await self.contacts.find({"company_id": company_id}).to_list(length=100)
        contacts = [ContactOut(**serialize_id(c)) for c in cdocs if c]  # type: ignore[arg-type]
        return CompanyWithContactsOut(**serialized, contacts=contacts)

    async def delete_company(self, company_id: str) -> None:
        if not ObjectId.is_valid(company_id):
            raise AppError("Invalid company ID.", status_code=status.HTTP_400_BAD_REQUEST, code="invalid_id")
        res = await self.companies.delete_one({"_id": ObjectId(company_id)})
        if res.deleted_count == 0:
            raise AppError("Company not found.", status_code=status.HTTP_404_NOT_FOUND, code="not_found")
        await self.contacts.delete_many({"company_id": company_id})
        await self.applications.delete_many({"company_id": company_id})

    async def add_contact(self, company_id: str, payload: ContactCreateRequest) -> ContactOut:
        if not ObjectId.is_valid(company_id):
            raise AppError("Invalid company ID.", status_code=status.HTTP_400_BAD_REQUEST, code="invalid_id")
        if not await self.companies.find_one({"_id": ObjectId(company_id)}):
            raise AppError("Company not found.", status_code=status.HTTP_404_NOT_FOUND, code="not_found")

        clean_email = payload.email.lower()
        if await self.contacts.find_one({"email": clean_email}):
            raise AppError(
                f"Contact email '{clean_email}' already exists.",
                status_code=status.HTTP_409_CONFLICT,
                code="duplicate_contact",
            )

        now = utc_now()
        doc = {
            "company_id": company_id,
            "name": payload.name,
            "role": payload.role,
            "email": clean_email,
            "phone": payload.phone,
            "source": payload.source or "manual",
            "contact_type": payload.contact_type,
            "contact_category": payload.contact_category,
            "verification_evidence": payload.verification_evidence,
            "careers_url": payload.careers_url,
            "created_at": now,
            "updated_at": now,
        }
        res = await self.contacts.insert_one(doc)
        doc["_id"] = res.inserted_id

        await self.applications.insert_one(
            {
                "company_id": company_id,
                "contact_id": str(res.inserted_id),
                "status": ApplicationStatus.NOT_APPLIED.value,
                "notes": None,
                "last_status_change_at": now,
                "created_at": now,
                "updated_at": now,
            }
        )
        serialized = serialize_id(doc)
        assert serialized is not None
        return ContactOut(**serialized)

    async def update_contact(self, contact_id: str, payload: ContactUpdateRequest) -> ContactOut:
        if not ObjectId.is_valid(contact_id):
            raise AppError("Invalid contact ID.", status_code=status.HTTP_400_BAD_REQUEST, code="invalid_id")
        existing = await self.contacts.find_one({"_id": ObjectId(contact_id)})
        if not existing:
            raise AppError("Contact not found.", status_code=status.HTTP_404_NOT_FOUND, code="not_found")

        updates: dict[str, Any] = {"updated_at": utc_now()}
        data = payload.model_dump(exclude_unset=True)
        if "email" in data and data["email"]:
            clean_email = str(data["email"]).lower()
            conflict = await self.contacts.find_one(
                {"email": clean_email, "_id": {"$ne": ObjectId(contact_id)}}
            )
            if conflict:
                raise AppError("Another contact already uses this email.", status_code=status.HTTP_409_CONFLICT, code="duplicate_contact")
            updates["email"] = clean_email
        for field in ("name", "role", "phone", "contact_type", "contact_category", "verification_evidence"):
            if field in data:
                updates[field] = data[field]

        await self.contacts.update_one({"_id": ObjectId(contact_id)}, {"$set": updates})
        updated = await self.contacts.find_one({"_id": ObjectId(contact_id)})
        serialized = serialize_id(updated)
        assert serialized is not None
        return ContactOut(**serialized)

    async def delete_contact(self, contact_id: str) -> None:
        if not ObjectId.is_valid(contact_id):
            raise AppError("Invalid contact ID.", status_code=status.HTTP_400_BAD_REQUEST, code="invalid_id")
        res = await self.contacts.delete_one({"_id": ObjectId(contact_id)})
        if res.deleted_count == 0:
            raise AppError("Contact not found.", status_code=status.HTTP_404_NOT_FOUND, code="not_found")
        await self.applications.delete_many({"contact_id": contact_id})
