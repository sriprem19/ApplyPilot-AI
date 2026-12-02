"""FastAPI application entrypoint and lifespan management."""

from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.constants import IMMUTABLE_EMAIL_TEMPLATE
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.db import collections
from app.db.client import mongo_manager
from app.db.indexes import ensure_indexes
from app.services.auth_service import AuthService
from app.services.campaigns_service import recover_interrupted_campaigns
from app.services.inbox_service import start_gmail_polling_loop
from app.services.whatsapp_service import recover_interrupted_notifications


logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Manage startup (MongoDB connection, indexes, template sync) and shutdown."""
    settings = get_settings()
    configure_logging(debug=settings.DEBUG)

    db = await mongo_manager.connect()
    if await mongo_manager.ping():
        await ensure_indexes(db)
        # Ensure immutable template record exists in email_templates collection
        await db[collections.EMAIL_TEMPLATES].update_one(
            {
                "key": IMMUTABLE_EMAIL_TEMPLATE["key"],
                "version": IMMUTABLE_EMAIL_TEMPLATE["version"],
            },
            {"$setOnInsert": dict(IMMUTABLE_EMAIL_TEMPLATE)},
            upsert=True,
        )
        await AuthService(db).bootstrap_from_env_if_configured()
        await recover_interrupted_campaigns(db)
        await recover_interrupted_notifications(db)
        poll_task = await start_gmail_polling_loop(db)
    else:
        poll_task = None
        logger.warning(
            "MongoDB is not reachable at startup. Health check will report 'degraded' until connected."
        )

    yield

    if poll_task is not None:
        poll_task.cancel()
    await mongo_manager.close()


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = get_settings()

    app = FastAPI(
        title=settings.APP_NAME,
        version="0.1.0",
        docs_url="/docs" if settings.APP_ENV != "production" else None,
        redoc_url="/redoc" if settings.APP_ENV != "production" else None,
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def add_security_headers(request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        return response

    # Keep CORSMiddleware outermost so even error responses include CORS headers
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    register_exception_handlers(app)
    app.include_router(api_router, prefix=settings.API_V1_PREFIX)
    return app


app = create_app()
