"""Transaction-local PostgreSQL Row-Level Security (RLS) context helpers.

All settings use `set_config(..., true)` (equivalent to SET LOCAL), so PostgreSQL
automatically resets them on COMMIT or ROLLBACK — safe with connection pooling.
"""

from __future__ import annotations

import uuid

from sqlalchemy import text
from sqlalchemy.orm import Session


def set_tenant_context(session: Session, org_id: uuid.UUID | None) -> None:
    """Bind the active tenant organization UUID to the current DB transaction."""
    value = str(org_id) if org_id is not None else ""
    session.execute(
        text("SELECT set_config('app.current_org_id', :org_id, true)"),
        {"org_id": value},
    )


def set_user_context(session: Session, user_id: uuid.UUID | None) -> None:
    """Bind the authenticated user UUID to the current DB transaction."""
    value = str(user_id) if user_id is not None else ""
    session.execute(
        text("SELECT set_config('app.current_user_id', :user_id, true)"),
        {"user_id": value},
    )


def set_security_context(
    session: Session,
    *,
    user_id: uuid.UUID | None,
    org_id: uuid.UUID | None,
) -> None:
    """Bind both authenticated user and active organization context transaction-locally."""
    set_user_context(session, user_id)
    set_tenant_context(session, org_id)


def clear_security_context(session: Session) -> None:
    """Explicitly clear transaction-local tenant and user context."""
    set_tenant_context(session, None)
    set_user_context(session, None)
