"""Unit tests for Phase 8 Stage 3 schemas, NPS boundaries, and validation rules."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.schemas.experience import (
    FeedbackCreateRequest,
    FollowupCreateRequest,
    InteractionCreateRequest,
    classify_nps_score,
)


@pytest.mark.unit
@pytest.mark.parametrize(
    ("score", "expected"),
    [
        (Decimal("0"), "detractor"),
        (Decimal("6"), "detractor"),
        (Decimal("7"), "passive"),
        (Decimal("8"), "passive"),
        (Decimal("9"), "promoter"),
        (Decimal("10"), "promoter"),
    ],
)
def test_nps_boundaries(score: Decimal, expected: str) -> None:
    assert classify_nps_score(score) == expected


@pytest.mark.unit
@pytest.mark.parametrize(
    "bad_score",
    [Decimal("-1"), Decimal("11"), Decimal("8.5"), Decimal("6.1"), Decimal("10.01")],
)
def test_nps_invalid_scores_rejected(bad_score: Decimal) -> None:
    with pytest.raises(ValueError):
        classify_nps_score(bad_score)


@pytest.mark.unit
def test_feedback_schema_scales_and_missing_score() -> None:
    cid = uuid.uuid4()
    now = datetime.now(tz=UTC)

    # NPS defaults rating_scale to 0-10 and accepts missing score
    fb_empty_nps = FeedbackCreateRequest(customer_id=cid, feedback_type="nps", collected_at=now)
    assert fb_empty_nps.rating_scale == "0-10"
    assert fb_empty_nps.score is None

    # Valid non-NPS scales
    for scale, good, bad in [
        ("1-5", Decimal("5"), Decimal("0")),
        ("1-7", Decimal("7"), Decimal("8")),
        ("1-10", Decimal("10"), Decimal("0")),
    ]:
        ok = FeedbackCreateRequest(
            customer_id=cid,
            feedback_type="csat",
            rating_scale=scale,  # type: ignore[arg-type]
            score=good,
            collected_at=now,
        )
        assert ok.score == good
        with pytest.raises(ValidationError):
            FeedbackCreateRequest(
                customer_id=cid,
                feedback_type="csat",
                rating_scale=scale,  # type: ignore[arg-type]
                score=bad,
                collected_at=now,
            )

    # Score without scale fails for non-NPS
    with pytest.raises(ValidationError):
        FeedbackCreateRequest(
            customer_id=cid,
            feedback_type="review",
            score=Decimal("4"),
            collected_at=now,
        )

    # NPS with wrong scale fails
    with pytest.raises(ValidationError):
        FeedbackCreateRequest(
            customer_id=cid,
            feedback_type="nps",
            rating_scale="1-5",
            score=Decimal("5"),
            collected_at=now,
        )

    # Non-finite score rejected
    with pytest.raises(ValidationError):
        FeedbackCreateRequest(
            customer_id=cid,
            feedback_type="nps",
            score=Decimal("NaN"),
            collected_at=now,
        )

    # Unknown field rejected (extra="forbid")
    with pytest.raises(ValidationError):
        FeedbackCreateRequest(
            customer_id=cid,
            feedback_type="nps",
            collected_at=now,
            organization_id=uuid.uuid4(),  # type: ignore[call-arg]
        )


@pytest.mark.unit
def test_interaction_and_followup_schema_validation() -> None:
    cid = uuid.uuid4()
    aware_plus2 = datetime(2026, 5, 1, 12, 0, tzinfo=timezone(timedelta(hours=2)))
    inter = InteractionCreateRequest(
        customer_id=cid,
        interaction_type="call",
        occurred_at=aware_plus2,
        subject="  Intro call  ",
    )
    assert inter.occurred_at.utcoffset() == timedelta(0)
    assert inter.occurred_at.hour == 10
    assert inter.subject == "Intro call"

    # Naive timestamp rejected
    with pytest.raises(ValidationError):
        InteractionCreateRequest(
            customer_id=cid,
            interaction_type="call",
            occurred_at=datetime(2026, 5, 1, 12, 0),
        )

    # Unsupported interaction type rejected
    with pytest.raises(ValidationError):
        InteractionCreateRequest(
            customer_id=cid,
            interaction_type="sms_blast",  # type: ignore[arg-type]
            occurred_at=aware_plus2,
        )

    # Blank title rejected
    with pytest.raises(ValidationError):
        FollowupCreateRequest(customer_id=cid, title="  ", due_at=aware_plus2)
