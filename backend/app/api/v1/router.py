"""Aggregated v1 API router."""

from fastapi import APIRouter

from app.api.v1 import ai, applications, auth, campaigns, companies, dashboard, gmail, health, inbox, resumes, settings, whatsapp


api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(dashboard.router)
api_router.include_router(companies.router)
api_router.include_router(resumes.router)
api_router.include_router(campaigns.router)
api_router.include_router(applications.router)
api_router.include_router(gmail.router)
api_router.include_router(inbox.router)
api_router.include_router(whatsapp.router)
api_router.include_router(ai.router)
api_router.include_router(settings.router)
