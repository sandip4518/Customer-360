"""Versioned API v1 router aggregator."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.endpoints.auth import auth_router
from app.api.v1.endpoints.ingestion import ingestion_router
from app.api.v1.endpoints.organizations import invitations_router, organizations_router
from app.api.v1.endpoints.source_systems import source_systems_router

api_v1_router = APIRouter()
api_v1_router.include_router(auth_router)
api_v1_router.include_router(organizations_router)
api_v1_router.include_router(invitations_router)
api_v1_router.include_router(source_systems_router)
api_v1_router.include_router(ingestion_router)
