"""Unit tests for Phase 8 Stage 5 campaign DTO validation & immutability rules."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from app.schemas.campaigns import (
    CampaignAudienceSnapshotRequest,
    CampaignCreateRequest,
    CampaignEventCreateRequest,
    CampaignUpdateRequest,
)


@pytest.mark.unit
def test_campaign_create_valid_and_rejections() -> None:
    now = datetime.now(tz=UTC)
    ok = CampaignCreateRequest(
        name="  Spring Win-Back  ",
        campaign_type="email",
        objective="win_back",
        start_at=now,
        end_at=now + timedelta(days=7),
    )
    assert ok.name == "Spring Win-Back"

    # end_at before start_at rejected.
    with pytest.raises(ValidationError):
        CampaignCreateRequest(
            name="Bad Dates",
            start_at=now,
            end_at=now - timedelta(days=1),
        )

    # Half-specified source reference rejected.
    with pytest.raises(ValidationError):
        CampaignCreateRequest(name="Half Source", source_system_id=uuid.uuid4())
    with pytest.raises(ValidationError):
        CampaignCreateRequest(name="Half Source", source_record_id="EXT-1")

    # Unknown extra field rejected.
    with pytest.raises(ValidationError):
        CampaignCreateRequest(name="Extra", status="active")  # type: ignore[call-arg]

    # Naive timestamp rejected.
    with pytest.raises(ValidationError):
        CampaignCreateRequest(name="Naive Date", start_at=datetime(2026, 1, 1, 12, 0))


@pytest.mark.unit
def test_campaign_update_forbids_immutable_fields() -> None:
    for bad in (
        {"status": "active"},
        {"campaign_code": "CMP-999999"},
        {"organization_id": str(uuid.uuid4())},
    ):
        with pytest.raises(ValidationError):
            CampaignUpdateRequest(**bad)  # type: ignore[arg-type]


@pytest.mark.unit
def test_audience_snapshot_mutual_exclusion() -> None:
    seg_id = uuid.uuid4()
    cid = uuid.uuid4()

    assert (
        CampaignAudienceSnapshotRequest(
            source_type="segment_snapshot", source_segment_id=seg_id
        ).source_segment_id
        == seg_id
    )
    assert CampaignAudienceSnapshotRequest(
        source_type="static_list", customer_ids=[cid]
    ).customer_ids == [cid]

    with pytest.raises(ValidationError):
        CampaignAudienceSnapshotRequest(source_type="segment_snapshot")
    with pytest.raises(ValidationError):
        CampaignAudienceSnapshotRequest(
            source_type="segment_snapshot", source_segment_id=seg_id, customer_ids=[cid]
        )
    with pytest.raises(ValidationError):
        CampaignAudienceSnapshotRequest(source_type="static_list", customer_ids=[])
    with pytest.raises(ValidationError):
        CampaignAudienceSnapshotRequest(
            source_type="static_list", source_segment_id=seg_id, customer_ids=[cid]
        )


@pytest.mark.unit
def test_campaign_event_dto_rejects_bad_type_and_naive_ts() -> None:
    with pytest.raises(ValidationError):
        CampaignEventCreateRequest(
            event_type="purchased",  # type: ignore[arg-type]
            occurred_at=datetime.now(tz=UTC),
        )
    with pytest.raises(ValidationError):
        CampaignEventCreateRequest(
            event_type="clicked",
            occurred_at=datetime(2026, 1, 1, 10, 0),
        )
