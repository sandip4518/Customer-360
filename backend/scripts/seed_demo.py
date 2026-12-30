"""Opt-in synthetic portfolio demo seed script for Customer 360 (Phase 10).

SAFETY GUARANTEES:
- NEVER invoked automatically by the API, migrations, or Docker entrypoint.
- Refuses to run when APP_ENV=production unless --allow-demo-seed is explicitly supplied.
- Never hardcodes user passwords: pass --owner-password or set DEMO_OWNER_PASSWORD (>= 12 chars).
- Uses RFC 2606 non-routable @example.com email addresses (zero real personal data;
  accepted by email-validator, unlike .invalid).
- Idempotent by --org-slug (exits cleanly if the demo organization already exists).
- Leaves ml_models empty so the UI faithfully reports no production-trained models.

Usage (local development database ONLY):
    DEMO_OWNER_PASSWORD="YourStrongDemoPassword!" python scripts/seed_demo.py
"""

from __future__ import annotations

import argparse
import os
import random
import sys
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import get_settings  # noqa: E402
from app.core.permissions import RoleName  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db.tenant import set_security_context  # noqa: E402
from app.models.campaigns import Campaign, CampaignAudienceMember, CampaignEvent  # noqa: E402
from app.models.commerce import Order, OrderItem, Transaction  # noqa: E402
from app.models.customer import Customer, CustomerIdentifier  # noqa: E402
from app.models.experience import CustomerFeedback, Followup, Interaction  # noqa: E402
from app.models.identity import (  # noqa: E402
    Organization,
    OrganizationMembership,
    Role,
    User,
    UserRole,
)
from app.models.ingestion import SourceSystem  # noqa: E402
from app.models.ml import CustomerSegment, CustomerSegmentMember  # noqa: E402
from app.models.support_tickets import SupportTicket, SupportTicketEvent  # noqa: E402

_DEMO_NAMES: list[tuple[str, str, str, str]] = [
    ("Aarav", "Mehta", "IN", "Bengaluru"),
    ("Maya", "Kapoor", "IN", "Mumbai"),
    ("Liam", "Carter", "US", "Austin"),
    ("Sophia", "Brooks", "US", "Seattle"),
    ("Noah", "Patel", "US", "Chicago"),
    ("Chloe", "Bennett", "GB", "London"),
    ("Oliver", "Hughes", "GB", "Manchester"),
    ("Emma", "Tremblay", "CA", "Toronto"),
    ("Lucas", "Roy", "CA", "Vancouver"),
    ("Diya", "Nair", "IN", "Pune"),
    ("Ethan", "Foster", "US", "Denver"),
    ("Ava", "Coleman", "US", "Boston"),
    ("Rohan", "Iyer", "IN", "Chennai"),
    ("Isabella", "Reed", "US", "Portland"),
    ("Mateo", "Cruz", "US", "Miami"),
    ("Amelia", "Ward", "GB", "Bristol"),
    ("Kabir", "Sharma", "IN", "Delhi"),
    ("Mia", "Jenkins", "US", "Atlanta"),
    ("Benjamin", "Ross", "CA", "Ottawa"),
    ("Zara", "Malik", "GB", "Edinburgh"),
    ("Ananya", "Bose", "IN", "Kolkata"),
    ("Henry", "Price", "US", "Phoenix"),
    ("Grace", "Sanders", "US", "San Diego"),
    ("Vikram", "Rao", "IN", "Hyderabad"),
]


def seed_demo_data(
    *,
    db_url: str,
    org_name: str,
    org_slug: str,
    owner_email: str,
    owner_password: str,
) -> dict[str, int]:
    """Populate a single synthetic demo organization atomically and return row counts."""
    if len(owner_password) < 12:
        raise ValueError("Demo owner password must be at least 12 characters.")

    rng = random.Random(42)
    now = datetime.now(tz=UTC)
    engine = create_engine(db_url, pool_pre_ping=True, future=True)

    try:
        with Session(engine) as session, session.begin():
            existing_org = session.execute(
                select(Organization).where(Organization.slug == org_slug)
            ).scalar_one_or_none()
            if existing_org is not None:
                print(
                    f"Demo organization '{org_slug}' already exists (id={existing_org.id}). "
                    "Skipping seed."
                )
                return {"skipped": 1}

            owner_role = session.execute(
                select(Role).where(Role.name == RoleName.OWNER.value)
            ).scalar_one()

            org_id = uuid.uuid4()
            user_id = uuid.uuid4()
            set_security_context(session, user_id=user_id, org_id=org_id)

            org = Organization(
                id=org_id,
                name=org_name,
                slug=org_slug,
                default_currency="USD",
                timezone="UTC",
                churn_inactivity_days=90,
            )
            session.add(org)
            session.flush()

            user = session.execute(
                select(User).where(User.email == owner_email.lower())
            ).scalar_one_or_none()
            if user is None:
                user = User(
                    id=user_id,
                    email=owner_email.lower(),
                    full_name="Demo Workspace Owner",
                    password_hash=hash_password(owner_password),
                    is_active=True,
                )
                session.add(user)
                session.flush()

            membership = OrganizationMembership(
                organization_id=org.id,
                user_id=user.id,
                status="active",
            )
            session.add(membership)
            session.flush()
            session.add(
                UserRole(
                    organization_id=org.id,
                    user_id=user.id,
                    role_id=owner_role.id,
                    assigned_by_user_id=user.id,
                )
            )

            src_shop = SourceSystem(
                organization_id=org.id,
                system_key="demo_shopify",
                name="Demo Storefront",
                system_type="ecommerce",
            )
            src_crm = SourceSystem(
                organization_id=org.id,
                system_key="demo_crm",
                name="Demo CRM",
                system_type="crm",
            )
            src_support = SourceSystem(
                organization_id=org.id,
                system_key="demo_support",
                name="Demo Helpdesk",
                system_type="support",
            )
            session.add_all([src_shop, src_crm, src_support])
            session.flush()

            customers: list[Customer] = []
            for idx, (first, last, cc, city) in enumerate(_DEMO_NAMES, start=1):
                email = f"{first.lower()}.{last.lower()}.{idx}@example.com"
                first_seen = now - timedelta(days=rng.randint(90, 320))
                cust = Customer(
                    organization_id=org.id,
                    full_name=f"{first} {last}",
                    first_name=first,
                    last_name=last,
                    primary_email=email,
                    primary_phone=f"+1415555{1000 + idx:04d}",
                    country_code=cc,
                    city=city,
                    lifecycle_status="inactive" if idx == 24 else "active",
                    first_seen_at=first_seen,
                    last_activity_at=now - timedelta(days=rng.randint(2, 75)),
                    metadata_json={"synthetic_demo": True, "tier": "vip" if idx <= 6 else "std"},
                )
                session.add(cust)
                session.flush()
                customers.append(cust)

                session.add_all(
                    [
                        CustomerIdentifier(
                            organization_id=org.id,
                            customer_id=cust.id,
                            source_system_id=src_crm.id,
                            identifier_type="external_id",
                            raw_value=f"CRM-{idx:04d}",
                            normalized_value=f"CRM-{idx:04d}",
                            is_verified=True,
                            verification_provenance="demo_seed",
                            verified_at=first_seen,
                            match_method="exact_external_id",
                            match_confidence=Decimal("1.0000"),
                        ),
                        CustomerIdentifier(
                            organization_id=org.id,
                            customer_id=cust.id,
                            source_system_id=src_crm.id,
                            identifier_type="email",
                            raw_value=email,
                            normalized_value=email,
                            is_verified=True,
                            verification_provenance="demo_seed",
                            verified_at=first_seen,
                            match_method="normalized_email",
                            match_confidence=Decimal("1.0000"),
                        ),
                    ]
                )

            order_count = 0
            tx_count = 0
            for idx, cust in enumerate(customers, start=1):
                currency = "INR" if cust.country_code == "IN" else "USD"
                num_orders = 4 if idx <= 8 else (2 if idx <= 18 else 1)
                for order_num in range(1, num_orders + 1):
                    ordered_at = now - timedelta(days=rng.randint(5, 175))
                    unit_price = Decimal(
                        str(rng.choice([1999, 3499, 4999]))
                        if currency == "INR"
                        else str(rng.choice([49, 89, 149, 229]))
                    )
                    qty = rng.randint(1, 3)
                    subtotal = (unit_price * qty).quantize(Decimal("0.01"))
                    order_status = (
                        "partially_refunded"
                        if (idx == 3 and order_num == 1)
                        else ("refunded" if (idx == 7 and order_num == 1) else "paid")
                    )
                    order = Order(
                        organization_id=org.id,
                        customer_id=cust.id,
                        source_system_id=src_shop.id,
                        external_order_id=f"DEMO-ORD-{idx:03d}-{order_num}",
                        order_status=order_status,
                        currency_code=currency,
                        subtotal_amount=subtotal,
                        discount_amount=Decimal("0.00"),
                        tax_amount=Decimal("0.00"),
                        total_amount=subtotal,
                        ordered_at=ordered_at,
                    )
                    session.add(order)
                    session.flush()
                    order_count += 1

                    session.add(
                        OrderItem(
                            organization_id=org.id,
                            order_id=order.id,
                            sku=f"SKU-DEMO-{(order_num % 4) + 1}",
                            product_name=rng.choice(
                                [
                                    "Analytics Starter Pack",
                                    "Workspace Seat Add-on",
                                    "Quarterly Renewal Plan",
                                    "Onboarding Kit",
                                ]
                            ),
                            category="subscription",
                            quantity=qty,
                            currency_code=currency,
                            unit_price=unit_price,
                            line_total=subtotal,
                        )
                    )
                    session.add(
                        Transaction(
                            organization_id=org.id,
                            customer_id=cust.id,
                            order_id=order.id,
                            source_system_id=src_shop.id,
                            external_transaction_id=f"DEMO-TX-PAY-{idx:03d}-{order_num}",
                            transaction_type="payment",
                            status="succeeded",
                            currency_code=currency,
                            amount=subtotal,
                            occurred_at=ordered_at + timedelta(minutes=2),
                        )
                    )
                    tx_count += 1
                    if order_status == "partially_refunded":
                        session.add(
                            Transaction(
                                organization_id=org.id,
                                customer_id=cust.id,
                                order_id=order.id,
                                source_system_id=src_shop.id,
                                external_transaction_id=f"DEMO-TX-REF-{idx:03d}-{order_num}",
                                transaction_type="refund",
                                status="succeeded",
                                currency_code=currency,
                                amount=(subtotal * Decimal("0.25")).quantize(Decimal("0.01")),
                                occurred_at=ordered_at + timedelta(days=3),
                            )
                        )
                        tx_count += 1
                    elif order_status == "refunded":
                        session.add(
                            Transaction(
                                organization_id=org.id,
                                customer_id=cust.id,
                                order_id=order.id,
                                source_system_id=src_shop.id,
                                external_transaction_id=f"DEMO-TX-REF-{idx:03d}-{order_num}",
                                transaction_type="refund",
                                status="succeeded",
                                currency_code=currency,
                                amount=subtotal,
                                occurred_at=ordered_at + timedelta(days=2),
                            )
                        )
                        tx_count += 1
                    elif idx == 5 and order_num == 1:
                        session.add(
                            Transaction(
                                organization_id=org.id,
                                customer_id=cust.id,
                                order_id=order.id,
                                source_system_id=src_shop.id,
                                external_transaction_id=f"DEMO-TX-CB-{idx:03d}-{order_num}",
                                transaction_type="chargeback",
                                status="succeeded",
                                currency_code=currency,
                                amount=subtotal,
                                occurred_at=ordered_at + timedelta(days=10),
                            )
                        )
                        tx_count += 1

            # Interactions, follow-ups, and NPS/CSAT feedback.
            int_count = 0
            for idx, cust in enumerate(customers[:18], start=1):
                occurred = now - timedelta(days=rng.randint(1, 45))
                vis = "internal_note" if idx <= 2 else "workspace"
                interaction = Interaction(
                    organization_id=org.id,
                    customer_id=cust.id,
                    interaction_type=(
                        "note"
                        if vis == "internal_note"
                        else rng.choice(["call", "email", "meeting"])
                    ),
                    channel="email" if vis != "internal_note" else "internal",
                    subject=f"Demo touchpoint #{idx}",
                    description="Synthetic demo interaction generated by seed_demo.py.",
                    visibility=vis,
                    direction="internal" if vis == "internal_note" else "outbound",
                    occurred_at=occurred,
                    created_by_user_id=user.id,
                    owner_user_id=user.id,
                    source_system_id=src_crm.id,
                    source_record_id=f"DEMO-INT-{idx:03d}",
                )
                session.add(interaction)
                session.flush()
                int_count += 1

                if idx <= 8:
                    status_val = (
                        "completed" if idx <= 3 else ("in_progress" if idx <= 5 else "pending")
                    )
                    session.add(
                        Followup(
                            organization_id=org.id,
                            customer_id=cust.id,
                            interaction_id=interaction.id,
                            title=f"Quarterly check-in ({cust.full_name})",
                            description="Synthetic demo follow-up task.",
                            due_at=now + timedelta(days=rng.randint(-2, 14)),
                            assigned_to_user_id=user.id,
                            created_by_user_id=user.id,
                            status=status_val,
                            priority="high" if idx <= 2 else "medium",
                            completed_at=(
                                now - timedelta(days=1) if status_val == "completed" else None
                            ),
                        )
                    )

                nps_score = rng.choice([4, 6, 7, 8, 9, 10, 9, 10])
                nps_cat = (
                    "detractor" if nps_score <= 6 else ("passive" if nps_score <= 8 else "promoter")
                )
                session.add(
                    CustomerFeedback(
                        organization_id=org.id,
                        customer_id=cust.id,
                        interaction_id=interaction.id,
                        feedback_type="nps",
                        rating_scale="0-10",
                        score=Decimal(str(nps_score)),
                        nps_category=nps_cat,
                        feedback_text="Synthetic demo NPS survey response.",
                        feedback_source="demo_seed",
                        collected_at=occurred + timedelta(hours=4),
                        created_by_user_id=user.id,
                        source_system_id=src_crm.id,
                        source_record_id=f"DEMO-FB-{idx:03d}",
                    )
                )

            # Support tickets + append-only lifecycle events.
            for idx, cust in enumerate(customers[:8], start=1):
                opened = now - timedelta(days=rng.randint(3, 30))
                is_resolved = idx <= 4
                ticket = SupportTicket(
                    organization_id=org.id,
                    customer_id=cust.id,
                    ticket_number=f"TKT-DEMO-{idx:04d}",
                    subject=f"Demo inquiry #{idx}",
                    description="Synthetic support ticket for portfolio walkthrough.",
                    category=rng.choice(["billing", "technical", "account", "onboarding"]),
                    priority="high" if idx <= 2 else "medium",
                    status="resolved" if is_resolved else "open",
                    channel="email",
                    assigned_to_user_id=user.id,
                    created_by_user_id=user.id,
                    source_system_id=src_support.id,
                    source_record_id=f"DEMO-SUP-{idx:04d}",
                    opened_at=opened,
                    resolved_at=opened + timedelta(days=1) if is_resolved else None,
                    resolution_summary=(
                        "Resolved during synthetic demo seed." if is_resolved else None
                    ),
                )
                session.add(ticket)
                session.flush()
                session.add(
                    SupportTicketEvent(
                        organization_id=org.id,
                        support_ticket_id=ticket.id,
                        actor_user_id=user.id,
                        event_type="created",
                        new_value_json={"status": "open", "priority": ticket.priority},
                        metadata_json={"synthetic_demo": True},
                        created_at=opened,
                    )
                )
                if is_resolved:
                    session.add(
                        SupportTicketEvent(
                            organization_id=org.id,
                            support_ticket_id=ticket.id,
                            actor_user_id=user.id,
                            event_type="resolved",
                            previous_value_json={"status": "open"},
                            new_value_json={"status": "resolved"},
                            metadata_json={"synthetic_demo": True},
                            created_at=opened + timedelta(days=1),
                        )
                    )

            # Static VIP segment & US rule segment.
            vip_seg = CustomerSegment(
                organization_id=org.id,
                segment_type="static",
                segment_key="demo_vip_customers",
                display_name="VIP Demo Accounts",
                description="Static portfolio segment of high-engagement demo accounts.",
                definition_json={},
                lifecycle_status="active",
                snapshot_version=1,
                is_current=True,
                is_active=True,
                member_count=6,
                last_refreshed_at=now,
                created_by_user_id=user.id,
                updated_by_user_id=user.id,
            )
            session.add(vip_seg)
            session.flush()
            for cust in customers[:6]:
                session.add(
                    CustomerSegmentMember(
                        organization_id=org.id,
                        segment_id=vip_seg.id,
                        customer_id=cust.id,
                        snapshot_version=1,
                        is_current=True,
                        source_type="static",
                        added_by_user_id=user.id,
                    )
                )

            us_customers = [c for c in customers if c.country_code == "US"]
            us_seg = CustomerSegment(
                organization_id=org.id,
                segment_type="rule",
                segment_key="demo_us_active",
                display_name="Active US Customers",
                description="Rule-based segment targeting active US demo profiles.",
                definition_json={
                    "version": "1.0",
                    "logic": "and",
                    "conditions": [
                        {"field": "country_code", "operator": "equals", "value": "US"},
                        {"field": "lifecycle_status", "operator": "equals", "value": "active"},
                    ],
                },
                lifecycle_status="active",
                snapshot_version=1,
                is_current=True,
                is_active=True,
                member_count=len(us_customers),
                last_refreshed_at=now,
                created_by_user_id=user.id,
                updated_by_user_id=user.id,
            )
            session.add(us_seg)
            session.flush()
            for cust in us_customers:
                session.add(
                    CustomerSegmentMember(
                        organization_id=org.id,
                        segment_id=us_seg.id,
                        customer_id=cust.id,
                        snapshot_version=1,
                        is_current=True,
                        source_type="rule",
                        added_by_user_id=user.id,
                    )
                )

            # Active campaign with frozen audience snapshot + engagement events.
            active_campaign = Campaign(
                organization_id=org.id,
                campaign_code="CAMP-DEMO-001",
                name="Q4 VIP Retention Check-In",
                description="Synthetic retention campaign anchored to VIP Demo Accounts snapshot.",
                campaign_type="email",
                objective="retention",
                status="active",
                owner_user_id=user.id,
                created_by_user_id=user.id,
                target_segment_id=vip_seg.id,
                target_segment_snapshot_version=1,
                audience_snapshot_version=1,
                audience_member_count=6,
                audience_published_at=now - timedelta(days=14),
                start_at=now - timedelta(days=14),
                activated_at=now - timedelta(days=14),
                metadata_json={"synthetic_demo": True},
            )
            draft_campaign = Campaign(
                organization_id=org.id,
                campaign_code="CAMP-DEMO-002",
                name="Win-Back Draft Offer",
                description="Draft campaign placeholder for portfolio walkthrough.",
                campaign_type="multi_channel",
                objective="win_back",
                status="draft",
                owner_user_id=user.id,
                created_by_user_id=user.id,
                metadata_json={"synthetic_demo": True},
            )
            session.add_all([active_campaign, draft_campaign])
            session.flush()

            event_count = 0
            for idx, cust in enumerate(customers[:6], start=1):
                session.add(
                    CampaignAudienceMember(
                        organization_id=org.id,
                        campaign_id=active_campaign.id,
                        customer_id=cust.id,
                        source_segment_id=vip_seg.id,
                        source_segment_snapshot_version=1,
                        audience_snapshot_version=1,
                        is_current=True,
                        source_type="segment_snapshot",
                        created_by_user_id=user.id,
                    )
                )
                events = ["sent", "delivered"]
                if idx <= 5:
                    events.append("opened")
                if idx <= 3:
                    events.append("clicked")
                if idx <= 2:
                    events.append("converted")
                for offset_min, ev_type in enumerate(events):
                    session.add(
                        CampaignEvent(
                            organization_id=org.id,
                            campaign_id=active_campaign.id,
                            customer_id=cust.id,
                            event_type=ev_type,
                            occurred_at=(
                                now - timedelta(days=13) + timedelta(minutes=offset_min * 30)
                            ),
                            source="manual_api",
                            external_event_id=f"DEMO-CE-{idx:02d}-{ev_type}",
                            created_by_user_id=user.id,
                            metadata_json={"synthetic_demo": True},
                        )
                    )
                    event_count += 1

        with engine.begin() as conn:
            for table in (
                "customers",
                "customer_identifiers",
                "orders",
                "order_items",
                "transactions",
                "interactions",
                "followups",
                "customer_feedback",
                "support_tickets",
                "customer_segments",
                "customer_segment_members",
                "campaigns",
                "campaign_audience_members",
                "campaign_events",
            ):
                conn.execute(text(f"ANALYZE {table}"))

        return {
            "customers": len(customers),
            "orders": order_count,
            "transactions": tx_count,
            "interactions": int_count,
            "support_tickets": 8,
            "segments": 2,
            "campaigns": 2,
            "campaign_events": event_count,
        }
    finally:
        engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Seed synthetic portfolio demo data (opt-in).")
    parser.add_argument("--org-name", default="Northstar Commerce Demo")
    parser.add_argument("--org-slug", default="northstar-demo")
    parser.add_argument("--owner-email", default="demo-owner@example.com")
    parser.add_argument("--owner-password", default=os.getenv("DEMO_OWNER_PASSWORD", ""))
    parser.add_argument(
        "--db-url",
        default="",
        help="Optional DB URL override (defaults to MIGRATION_DATABASE_URL).",
    )
    parser.add_argument(
        "--allow-demo-seed",
        action="store_true",
        help="Required override when APP_ENV=production.",
    )
    args = parser.parse_args(argv)

    settings = get_settings()
    if settings.APP_ENV == "production" and not args.allow_demo_seed:
        print(
            "Refusing to seed synthetic demo data in APP_ENV=production without --allow-demo-seed.",
            file=sys.stderr,
        )
        return 1

    db_url = args.db_url.strip()
    if not db_url:
        if settings.MIGRATION_DATABASE_URL is None:
            print("Error: MIGRATION_DATABASE_URL or --db-url must be set.", file=sys.stderr)
            return 1
        db_url = settings.MIGRATION_DATABASE_URL.get_secret_value()

    if not args.owner_password:
        print(
            "Error: pass --owner-password or set DEMO_OWNER_PASSWORD (>= 12 chars).",
            file=sys.stderr,
        )
        return 1

    summary = seed_demo_data(
        db_url=db_url,
        org_name=args.org_name,
        org_slug=args.org_slug,
        owner_email=args.owner_email,
        owner_password=args.owner_password,
    )
    print(f"Seed summary: {summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
