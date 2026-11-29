"""PyMongo Async client lifecycle management."""

import logging
from pymongo import AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase

from app.core.config import get_settings


logger = logging.getLogger(__name__)


class MongoManager:
    """Manages a single shared AsyncMongoClient and database handle."""

    client: AsyncMongoClient | None = None
    db: AsyncDatabase | None = None

    async def connect(self) -> AsyncDatabase:
        settings = get_settings()
        if self.client is None:
            self.client = AsyncMongoClient(
                settings.MONGODB_URI,
                serverSelectionTimeoutMS=5000,
                connectTimeoutMS=5000,
            )
            self.db = self.client[settings.MONGODB_DB_NAME]
            logger.info("Initialized PyMongo AsyncMongoClient for database '%s'", settings.MONGODB_DB_NAME)
        assert self.db is not None
        return self.db

    async def ping(self) -> bool:
        """Check MongoDB connectivity."""
        if self.client is None:
            return False
        try:
            await self.client.admin.command("ping")
            return True
        except Exception as exc:
            logger.warning("MongoDB ping failed: %s", type(exc).__name__)
            return False

    async def close(self) -> None:
        if self.client is not None:
            await self.client.close()
            self.client = None
            self.db = None
            logger.info("Closed PyMongo AsyncMongoClient")


mongo_manager = MongoManager()


async def get_database() -> AsyncDatabase:
    """FastAPI dependency returning the active AsyncDatabase."""
    if mongo_manager.db is None:
        return await mongo_manager.connect()
    return mongo_manager.db
