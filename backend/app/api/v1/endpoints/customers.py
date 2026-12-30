"""Organization-scoped unified customer profile, search, and merge endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_active_org_principal
from app.db.session import get_db
from app.schemas.customer import (
    CustomerAnonymizeRequest,
    CustomerAnonymizeResponse,
    CustomerCreateRequest,
    CustomerExportResponse,
    CustomerMergeHistoryResponse,
    CustomerMergeRequest,
    CustomerSourceResponse,
    CustomerSummaryResponse,
    CustomerUpdateRequest,
    PaginatedCustomersResponse,
    PaginatedHistoryResponse,
    PaginatedIdentifiersResponse,
    UnifiedCustomerProfileResponse,
)
from app.services.authorization import TenantPrincipal
from app.services.customer_history_service import query_customer_history
from app.services.identity_resolution.merge_service import merge_customers
from app.services.identity_resolution.profile_service import (
    create_customer,
    get_unified_customer_profile,
    list_customer_identifiers,
    list_customer_merge_history,
    list_customer_sources,
    search_customers,
    update_customer,
)
from app.services.privacy_service import anonymize_customer, export_customer_data

customers_router = APIRouter(prefix="/customers", tags=["Customers"])


@customers_router.get(
    "",
    response_model=PaginatedCustomersResponse,
    summary="List unified customers for the active organization",
)
def get_customers(
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    customer_status: Annotated[str | None, Query(alias="status")] = None,
    include_merged: Annotated[bool, Query()] = False,
    sort_by: Annotated[str, Query()] = "created_at",
    sort_order: Annotated[str, Query()] = "desc",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PaginatedCustomersResponse:
    result = search_customers(
        db,
        principal=principal,
        require_search_perm=False,
        status_filter=customer_status,
        include_merged=include_merged,
        sort_by=sort_by,
        sort_order=sort_order,
        page=page,
        page_size=page_size,
    )
    return PaginatedCustomersResponse(**result)


# NOTE: Must be registered BEFORE /{customer_id} so FastAPI does not parse "search" as UUID.
@customers_router.get(
    "/search",
    response_model=PaginatedCustomersResponse,
    summary="Tenant-scoped parameterized search across unified customers and identifiers",
)
def get_search_customers(
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    q: Annotated[str | None, Query(max_length=200)] = None,
    full_name: Annotated[str | None, Query(max_length=200)] = None,
    email: Annotated[str | None, Query(max_length=255)] = None,
    phone: Annotated[str | None, Query(max_length=32)] = None,
    external_id: Annotated[str | None, Query(max_length=120)] = None,
    source_system_id: Annotated[uuid.UUID | None, Query()] = None,
    customer_status: Annotated[str | None, Query(alias="status")] = None,
    created_from: Annotated[datetime | None, Query()] = None,
    created_to: Annotated[datetime | None, Query()] = None,
    include_merged: Annotated[bool, Query()] = False,
    sort_by: Annotated[str, Query()] = "created_at",
    sort_order: Annotated[str, Query()] = "desc",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PaginatedCustomersResponse:
    result = search_customers(
        db,
        principal=principal,
        require_search_perm=True,
        q=q,
        full_name=full_name,
        email=email,
        phone=phone,
        external_id=external_id,
        source_system_id=source_system_id,
        status_filter=customer_status,
        created_from=created_from,
        created_to=created_to,
        include_merged=include_merged,
        sort_by=sort_by,
        sort_order=sort_order,
        page=page,
        page_size=page_size,
    )
    return PaginatedCustomersResponse(**result)


@customers_router.post(
    "",
    response_model=CustomerSummaryResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a unified customer profile",
)
def post_customer(
    payload: CustomerCreateRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> CustomerSummaryResponse:
    customer = create_customer(
        db,
        principal=principal,
        full_name=payload.full_name,
        first_name=payload.first_name,
        last_name=payload.last_name,
        primary_email=payload.primary_email,
        email_verified=payload.email_verified,
        primary_phone=payload.primary_phone,
        phone_verified=payload.phone_verified,
        country_code=payload.country_code,
        city=payload.city,
        metadata_json=payload.metadata_json,
    )
    return CustomerSummaryResponse.model_validate(customer)


@customers_router.get(
    "/{customer_id}",
    response_model=UnifiedCustomerProfileResponse,
    summary="Retrieve unified customer profile consolidated from existing tables",
)
def get_customer_profile(
    customer_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> UnifiedCustomerProfileResponse:
    profile = get_unified_customer_profile(db, principal=principal, customer_id=customer_id)
    return UnifiedCustomerProfileResponse(**profile)


@customers_router.patch(
    "/{customer_id}",
    response_model=CustomerSummaryResponse,
    summary="Update canonical customer attributes",
)
def patch_customer(
    customer_id: uuid.UUID,
    payload: CustomerUpdateRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> CustomerSummaryResponse:
    updates = payload.model_dump(exclude_unset=True)
    customer = update_customer(db, principal=principal, customer_id=customer_id, updates=updates)
    return CustomerSummaryResponse.model_validate(customer)


@customers_router.get(
    "/{customer_id}/identifiers",
    response_model=PaginatedIdentifiersResponse,
    summary="List linked identifiers and verification provenance for a customer",
)
def get_customer_identifiers(
    customer_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 50,
) -> PaginatedIdentifiersResponse:
    result = list_customer_identifiers(
        db, principal=principal, customer_id=customer_id, page=page, page_size=page_size
    )
    return PaginatedIdentifiersResponse(**result)


@customers_router.get(
    "/{customer_id}/history",
    response_model=PaginatedHistoryResponse,
    summary="List SQL-backed chronological customer provenance and CX history",
)
def get_customer_history(
    customer_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
    event_types: Annotated[str | None, Query(max_length=250)] = None,
    channel: Annotated[str | None, Query(max_length=40)] = None,
    date_from: Annotated[datetime | None, Query()] = None,
    date_to: Annotated[datetime | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PaginatedHistoryResponse:
    parsed_types = [t for t in event_types.split(",") if t.strip()] if event_types else None
    result = query_customer_history(
        db,
        principal=principal,
        customer_id=customer_id,
        event_types=parsed_types,
        channel=channel,
        date_from=date_from,
        date_to=date_to,
        page=page,
        page_size=page_size,
    )
    return PaginatedHistoryResponse(**result)


@customers_router.get(
    "/{customer_id}/sources",
    response_model=list[CustomerSourceResponse],
    summary="List source systems linked to this customer",
)
def get_customer_sources(
    customer_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> list[CustomerSourceResponse]:
    sources = list_customer_sources(db, principal=principal, customer_id=customer_id)
    return [CustomerSourceResponse.model_validate(s) for s in sources]


@customers_router.post(
    "/{customer_id}/merge",
    response_model=CustomerMergeHistoryResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Merge merged_customer_id into surviving customer_id (non-destructive, reversible)",
)
def post_merge_customer(
    customer_id: uuid.UUID,
    payload: CustomerMergeRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> CustomerMergeHistoryResponse:
    history = merge_customers(
        db,
        principal=principal,
        surviving_customer_id=customer_id,
        merged_customer_id=payload.merged_customer_id,
        reason=payload.reason,
        merge_strategy=payload.merge_strategy,
        field_overrides=payload.field_overrides,
    )
    return CustomerMergeHistoryResponse.model_validate(history)


@customers_router.get(
    "/{customer_id}/merge-history",
    response_model=list[CustomerMergeHistoryResponse],
    summary="List merge and reversal history involving this customer",
)
def get_customer_merge_history(
    customer_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> list[CustomerMergeHistoryResponse]:
    rows = list_customer_merge_history(db, principal=principal, customer_id=customer_id)
    return [CustomerMergeHistoryResponse.model_validate(r) for r in rows]


@customers_router.get(
    "/{customer_id}/export",
    response_model=CustomerExportResponse,
    summary="Export tenant-scoped customer personal and operational data (FR-049, org admin)",
)
def get_customer_export(
    customer_id: uuid.UUID,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> CustomerExportResponse:
    result = export_customer_data(db, principal=principal, customer_id=customer_id)
    return CustomerExportResponse(**result)


@customers_router.post(
    "/{customer_id}/anonymize",
    response_model=CustomerAnonymizeResponse,
    summary="Anonymize structured customer PII while preserving referential integrity (FR-049)",
)
def post_anonymize_customer(
    customer_id: uuid.UUID,
    payload: CustomerAnonymizeRequest,
    principal: Annotated[TenantPrincipal, Depends(get_active_org_principal)],
    db: Annotated[Session, Depends(get_db)],
) -> CustomerAnonymizeResponse:
    result = anonymize_customer(
        db, principal=principal, customer_id=customer_id, reason=payload.reason
    )
    return CustomerAnonymizeResponse(**result)
