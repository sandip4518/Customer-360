"""SQLAlchemy 2.x ORM models package (16 MVP Core + 2 Phase 2 auth-lifecycle tables)."""

from app.models.audit import AuditLog
from app.models.campaigns import Campaign, CampaignAudienceMember, CampaignEvent
from app.models.commerce import Order, OrderItem, Transaction
from app.models.customer import (
    Customer,
    CustomerIdentifier,
    CustomerMergeHistory,
    IdentityMatchReview,
)
from app.models.experience import CustomerFeedback, Followup, Interaction
from app.models.identity import (
    Organization,
    OrganizationInvitation,
    OrganizationMembership,
    RefreshToken,
    Role,
    User,
    UserRole,
)
from app.models.ingestion import IngestionBatch, IngestionRecord, SourceSystem
from app.models.ml import (
    CustomerPrediction,
    CustomerSegment,
    CustomerSegmentMember,
    MLModel,
    MLMonitoringEvent,
)
from app.models.rate_limit import RateLimitBucket
from app.models.support_tickets import SupportTicket, SupportTicketEvent

__all__ = [
    "AuditLog",
    "Campaign",
    "CampaignAudienceMember",
    "CampaignEvent",
    "Customer",
    "CustomerFeedback",
    "CustomerIdentifier",
    "CustomerMergeHistory",
    "CustomerPrediction",
    "CustomerSegment",
    "CustomerSegmentMember",
    "Followup",
    "IdentityMatchReview",
    "IngestionBatch",
    "IngestionRecord",
    "Interaction",
    "MLModel",
    "MLMonitoringEvent",
    "Order",
    "OrderItem",
    "Organization",
    "OrganizationInvitation",
    "OrganizationMembership",
    "RateLimitBucket",
    "RefreshToken",
    "Role",
    "SourceSystem",
    "SupportTicket",
    "SupportTicketEvent",
    "Transaction",
    "User",
    "UserRole",
]
