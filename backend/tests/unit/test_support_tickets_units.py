"""Unit tests for Phase 8 Stage 4 support ticket schemas and transition invariants."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.schemas.support_tickets import (
    SupportTicketCreateRequest,
    SupportTicketResolveRequest,
    SupportTicketStatusRequest,
    SupportTicketUpdateRequest,
)
from app.services.support_ticket_service import (
    CLOSABLE_FROM,
    OPERATIONAL_TRANSITIONS,
    REOPENABLE_FROM,
    RESOLVABLE_FROM,
)


@pytest.mark.unit
def test_support_ticket_schemas_forbid_extra_and_status_on_patch() -> None:
    cid = uuid.uuid4()
    aware = datetime(2026, 6, 1, 14, 0, tzinfo=timezone(timedelta(hours=2)))
    dto = SupportTicketCreateRequest(
        customer_id=cid,
        subject="  Billing discrepancy  ",
        channel="  Email ",
        opened_at=aware,
    )
    assert dto.subject == "Billing discrepancy"
    assert dto.channel == "email"
    assert dto.opened_at is not None and dto.opened_at.utcoffset() == timedelta(0)

    # Naive timestamp rejected
    with pytest.raises(ValidationError):
        SupportTicketCreateRequest(
            customer_id=cid,
            subject="Naive timestamp",
            opened_at=datetime(2026, 6, 1, 10, 0),
        )

    # Client-supplied organization_id rejected
    with pytest.raises(ValidationError):
        SupportTicketCreateRequest(
            customer_id=cid,
            subject="Cross org attempt",
            organization_id=uuid.uuid4(),  # type: ignore[call-arg]
        )

    # Generic PATCH forbids status and assigned_to_user_id
    with pytest.raises(ValidationError):
        SupportTicketUpdateRequest(status="closed")  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        SupportTicketUpdateRequest(assigned_to_user_id=uuid.uuid4())  # type: ignore[call-arg]

    # Operational status endpoint rejects resolved/closed bypass
    with pytest.raises(ValidationError):
        SupportTicketStatusRequest(status="resolved")  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        SupportTicketStatusRequest(status="closed")  # type: ignore[arg-type]

    # Blank resolution summary rejected
    with pytest.raises(ValidationError):
        SupportTicketResolveRequest(resolution_summary="  ")


@pytest.mark.unit
def test_support_ticket_transition_matrix_invariants() -> None:
    assert OPERATIONAL_TRANSITIONS["open"] == frozenset({"in_progress", "pending"})
    assert OPERATIONAL_TRANSITIONS["in_progress"] == frozenset({"open", "pending"})
    assert OPERATIONAL_TRANSITIONS["pending"] == frozenset({"open", "in_progress"})
    assert OPERATIONAL_TRANSITIONS["resolved"] == frozenset()
    assert OPERATIONAL_TRANSITIONS["closed"] == frozenset()
    assert "closed" not in RESOLVABLE_FROM
    assert "resolved" not in RESOLVABLE_FROM
    assert frozenset({"resolved"}) == REOPENABLE_FROM
    assert frozenset({"resolved"}) == CLOSABLE_FROM
    # Sanity check timezone import stays used
    assert datetime.now(tz=UTC).tzinfo is not None
