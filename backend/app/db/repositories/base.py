"""Base repository utilities for PyMongo Async collections."""

from datetime import UTC, datetime
from typing import Any

from bson import ObjectId
from pymongo.asynchronous.collection import AsyncCollection
from pymongo.asynchronous.database import AsyncDatabase


def utc_now() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(UTC)


def serialize_id(doc: dict[str, Any] | None) -> dict[str, Any] | None:
    """Convert MongoDB _id ObjectId to string id field."""
    if doc is None:
        return None
    result = dict(doc)
    if "_id" in result:
        result["id"] = str(result.pop("_id"))
    return result


class BaseRepository:
    """Reusable async CRUD helpers for a MongoDB collection."""

    def __init__(self, db: AsyncDatabase, collection_name: str) -> None:
        self.db = db
        self.collection: AsyncCollection = db[collection_name]

    async def count(self, filter_query: dict[str, Any] | None = None) -> int:
        return await self.collection.count_documents(filter_query or {})

    async def find_by_id(self, doc_id: str) -> dict[str, Any] | None:
        if not ObjectId.is_valid(doc_id):
            return None
        doc = await self.collection.find_one({"_id": ObjectId(doc_id)})
        return serialize_id(doc)
