"""Versioned API v1 router aggregator."""

from __future__ import annotations

from fastapi import APIRouter

from app.analytics.api.router import analytics_router
from app.api.v1.endpoints.auth import auth_router
from app.api.v1.endpoints.campaigns import campaigns_router, customer_campaigns_router
from app.api.v1.endpoints.customer_merges import customer_merges_router
from app.api.v1.endpoints.customers import customers_router
from app.api.v1.endpoints.experience import (
    customer_interactions_router,
    feedback_router,
    followups_router,
    interactions_router,
)
from app.api.v1.endpoints.identity_reviews import identity_reviews_router
from app.api.v1.endpoints.ingestion import ingestion_router
from app.api.v1.endpoints.ml import ml_router
from app.api.v1.endpoints.ml_monitoring import ml_monitoring_router
from app.api.v1.endpoints.organizations import invitations_router, organizations_router
from app.api.v1.endpoints.segments import segments_router
from app.api.v1.endpoints.source_systems import source_systems_router
from app.api.v1.endpoints.support_tickets import (
    customer_support_tickets_router,
    support_tickets_router,
)

api_v1_router = APIRouter()
api_v1_router.include_router(auth_router)
api_v1_router.include_router(organizations_router)
api_v1_router.include_router(invitations_router)
api_v1_router.include_router(source_systems_router)
api_v1_router.include_router(ingestion_router)
api_v1_router.include_router(customers_router)
api_v1_router.include_router(identity_reviews_router)
api_v1_router.include_router(customer_merges_router)
api_v1_router.include_router(analytics_router)
api_v1_router.include_router(ml_router)
api_v1_router.include_router(ml_monitoring_router)
api_v1_router.include_router(segments_router)
api_v1_router.include_router(interactions_router)
api_v1_router.include_router(customer_interactions_router)
api_v1_router.include_router(followups_router)
api_v1_router.include_router(feedback_router)
api_v1_router.include_router(support_tickets_router)
api_v1_router.include_router(customer_support_tickets_router)
api_v1_router.include_router(campaigns_router)
api_v1_router.include_router(customer_campaigns_router)
