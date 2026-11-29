"""User repository for single-user authentication."""

from typing import Any

from pymongo.asynchronous.database import AsyncDatabase

from app.db import collections
from app.db.repositories.base import BaseRepository, serialize_id, utc_now


class UserRepository(BaseRepository):
    """Data access for the users collection."""

    def __init__(self, db: AsyncDatabase) -> None:
        super().__init__(db, collections.USERS)

    async def get_by_email(self, email: str) -> dict[str, Any] | None:
        doc = await self.collection.find_one({"email": email.strip().lower()})
        return serialize_id(doc)

    async def any_user_exists(self) -> bool:
        return (await self.collection.count_documents({}, limit=1)) > 0

    async def create_user(self, *, email: str, full_name: str, password_hash: str) -> dict[str, Any]:
        now = utc_now()
        payload = {
            "email": email.strip().lower(),
            "full_name": full_name.strip(),
            "password_hash": password_hash,
            "is_active": True,
            "created_at": now,
            "updated_at": now,
        }
        result = await self.collection.insert_one(payload)
        payload["_id"] = result.inserted_id
        return serialize_id(payload)  # type: ignore[return-value]
