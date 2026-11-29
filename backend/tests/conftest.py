"""Test fixtures including an in-memory async MongoDB stub for isolated unit/API tests."""

from collections.abc import AsyncIterator
from pathlib import Path
import re
from typing import Any

from bson import ObjectId
from httpx import ASGITransport, AsyncClient
import pytest

from app.api.v1 import health as health_module
from app.core.config import get_settings
from app.db.client import get_database
from app.main import create_app
from app.services.auth_service import login_rate_limiter


class _InsertOneResult:
    def __init__(self, inserted_id: ObjectId) -> None:
        self.inserted_id = inserted_id


class _UpdateResult:
    def __init__(self, matched_count: int, modified_count: int) -> None:
        self.matched_count = matched_count
        self.modified_count = modified_count


class _DeleteResult:
    def __init__(self, deleted_count: int) -> None:
        self.deleted_count = deleted_count


class _InMemoryCursor:
    def __init__(self, docs: list[dict[str, Any]], projection: dict[str, int] | None = None) -> None:
        self._docs = list(docs)
        self._projection = projection

    def sort(self, key: str, direction: int) -> "_InMemoryCursor":
        self._docs.sort(key=lambda d: d.get(key) or "", reverse=(direction < 0))
        return self

    def limit(self, count: int) -> "_InMemoryCursor":
        self._docs = self._docs[:count]
        return self

    def __aiter__(self) -> "_InMemoryCursor":
        self._idx = 0
        return self

    async def __anext__(self) -> dict[str, Any]:
        if self._idx >= len(self._docs):
            raise StopAsyncIteration
        doc = self._docs[self._idx]
        self._idx += 1
        return doc

    async def to_list(self, length: int | None = None) -> list[dict[str, Any]]:
        if length is None:
            return list(self._docs)
        return list(self._docs[:length])


class _InMemoryCollection:
    def __init__(self) -> None:
        self.docs: list[dict[str, Any]] = []

    def _match_condition(self, val: Any, cond: Any) -> bool:
        if isinstance(cond, dict):
            for op, target in cond.items():
                if op == "$ne":
                    if val == target:
                        return False
                elif op == "$in":
                    if val not in target:
                        return False
                elif op == "$regex":
                    flags = re.IGNORECASE if cond.get("$options") == "i" else 0
                    if not isinstance(val, str) or not re.search(target, val, flags):
                        return False
                elif op == "$options":
                    continue
            return True
        return val == cond

    def _matches(self, doc: dict[str, Any], query: dict[str, Any]) -> bool:
        for k, v in query.items():
            if k == "$or":
                if not any(self._matches(doc, sub) for sub in v):
                    return False
            elif not self._match_condition(doc.get(k), v):
                return False
        return True

    async def find_one(self, query: dict[str, Any]) -> dict[str, Any] | None:
        for doc in self.docs:
            if self._matches(doc, query):
                return dict(doc)
        return None

    async def count_documents(self, query: dict[str, Any], limit: int = 0) -> int:
        count = sum(1 for d in self.docs if self._matches(d, query))
        return min(count, limit) if limit > 0 else count

    async def insert_one(self, document: dict[str, Any]) -> _InsertOneResult:
        doc = dict(document)
        doc.setdefault("_id", ObjectId())
        self.docs.append(doc)
        return _InsertOneResult(doc["_id"])

    async def update_one(
        self, query: dict[str, Any], update: dict[str, Any], upsert: bool = False
    ) -> _UpdateResult:
        for doc in self.docs:
            if self._matches(doc, query):
                if "$set" in update:
                    doc.update(update["$set"])
                return _UpdateResult(1, 1)
        if upsert:
            new_doc = dict(query)
            if "$set" in update:
                new_doc.update(update["$set"])
            if "$setOnInsert" in update:
                new_doc.update(update["$setOnInsert"])
            new_doc.setdefault("_id", ObjectId())
            self.docs.append(new_doc)
            return _UpdateResult(0, 1)
        return _UpdateResult(0, 0)

    async def update_many(self, query: dict[str, Any], update: dict[str, Any]) -> _UpdateResult:
        count = 0
        for doc in self.docs:
            if self._matches(doc, query):
                if "$set" in update:
                    doc.update(update["$set"])
                count += 1
        return _UpdateResult(count, count)

    async def delete_one(self, query: dict[str, Any]) -> _DeleteResult:
        for idx, doc in enumerate(self.docs):
            if self._matches(doc, query):
                self.docs.pop(idx)
                return _DeleteResult(1)
        return _DeleteResult(0)

    async def delete_many(self, query: dict[str, Any]) -> _DeleteResult:
        before = len(self.docs)
        self.docs = [d for d in self.docs if not self._matches(d, query)]
        return _DeleteResult(before - len(self.docs))

    def find(self, query: dict[str, Any], projection: dict[str, int] | None = None) -> _InMemoryCursor:
        matched = [dict(d) for d in self.docs if self._matches(d, query)]
        return _InMemoryCursor(matched, projection=projection)


class InMemoryAsyncDatabase:
    """Minimal AsyncDatabase stand-in for isolated API tests."""

    def __init__(self) -> None:
        self._collections: dict[str, _InMemoryCollection] = {}

    def __getitem__(self, name: str) -> _InMemoryCollection:
        if name not in self._collections:
            self._collections[name] = _InMemoryCollection()
        return self._collections[name]


@pytest.fixture
def fake_db() -> InMemoryAsyncDatabase:
    return InMemoryAsyncDatabase()


@pytest.fixture
async def client(
    fake_db: InMemoryAsyncDatabase,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[AsyncClient]:
    """Provide an HTTPX AsyncClient wired to the FastAPI app with isolated temp storage."""
    settings = get_settings()
    monkeypatch.setattr(settings, "RESUME_LOCAL_DIR", str(tmp_path / "resumes"))

    app = create_app()

    async def _override_db() -> InMemoryAsyncDatabase:
        return fake_db

    async def _fake_ping() -> bool:
        return True

    app.dependency_overrides[get_database] = _override_db
    monkeypatch.setattr(health_module.mongo_manager, "ping", _fake_ping)
    login_rate_limiter._attempts.clear()

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as async_client:
        yield async_client
