"""Customer merge reversal API endpoints (`/api/v1/customer-merges`)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.dependencies import get_active_org_principal
from app.db.session import get_db
from app.schemas.customer import CustomerMergeHistoryResponse, MergeReverseRequest
from app.services.authorization import TenantPrincipal
from app.services.identity_resolution.merge_service import reverse_merge

customer_merges_router = APIRouter(prefix="/customer-merges", tags=["Customer Merges"])


@customer_merges_router.post(
    "/{merge_id}/reverse",
    response_model=CustomerMergeHistoryResponse,
    summary="Safely and selectively reverse a previously executed customer merge",
)
def post_reverse_merge(
    merge_id: uuid.UUID,
    payload: MergeReverseRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> CustomerMergeHistoryResponse:
    history = reverse_merge(
        db,
        principal=principal,
        merge_id=merge_id,
        reason=payload.reason,
    )
    return CustomerMergeHistoryResponse.model_validate(history)
