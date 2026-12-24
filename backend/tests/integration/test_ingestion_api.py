"""Integration, security, idempotency, RBAC, and tenant tests for Phase 3 ingestion."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.permissions import RoleName
from app.main import create_app

FIXTURES = Path(__file__).resolve().parents[3] / "data-engine" / "tests" / "fixtures"


def _register(client: TestClient, email: str, slug: str) -> dict[str, Any]:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": f"Owner {slug}",
            "password": "StrongPassword123",
            "organization_name": f"Org {slug}",
            "organization_slug": slug,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()  # type: ignore[no-any-return]


def _headers(token: str, **extra: str) -> dict[str, str]:
    out = {"Authorization": f"Bearer {token}"}
    out.update(extra)
    return out


def _create_source(
    client: TestClient, token: str, key: str = "crm_main", system_type: str = "crm"
) -> dict[str, Any]:
    resp = client.post(
        "/api/v1/source-systems",
        json={"system_key": key, "name": f"Source {key}", "system_type": system_type},
        headers=_headers(token),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()  # type: ignore[no-any-return]


@pytest.mark.integration
def test_source_system_lifecycle_and_inactive_blocks_upload(live_api_client: TestClient) -> None:
    org = _register(live_api_client, "src@acme.com", "src-acme")
    tok = org["access_token"]

    src = _create_source(live_api_client, tok, key="web_shop", system_type="ecommerce")
    src_id = src["id"]

    # Duplicate key rejected.
    dup = live_api_client.post(
        "/api/v1/source-systems",
        json={"system_key": "web_shop", "name": "Dup", "system_type": "ecommerce"},
        headers=_headers(tok),
    )
    assert dup.status_code == 409

    # Upload works while active.
    up = live_api_client.post(
        "/api/v1/ingestion/upload",
        data={"source_system_id": src_id, "dataset_type": "customers"},
        files={
            "file": (
                "customers_valid.csv",
                (FIXTURES / "customers_valid.csv").read_bytes(),
                "text/csv",
            )
        },
        headers=_headers(tok),
    )
    assert up.status_code == 201, up.text
    assert up.json()["status"] == "completed"

    # Update & deactivate (preserves historical batch!).
    upd = live_api_client.patch(
        f"/api/v1/source-systems/{src_id}",
        json={"name": "Web Shop Renamed"},
        headers=_headers(tok),
    )
    assert upd.status_code == 200
    assert upd.json()["name"] == "Web Shop Renamed"

    deact = live_api_client.delete(f"/api/v1/source-systems/{src_id}", headers=_headers(tok))
    assert deact.status_code == 200
    assert deact.json()["is_active"] is False

    # Inactive source blocks new uploads.
    blocked = live_api_client.post(
        "/api/v1/ingestion/upload",
        data={"source_system_id": src_id, "dataset_type": "orders"},
        files={
            "file": ("orders_valid.csv", (FIXTURES / "orders_valid.csv").read_bytes(), "text/csv")
        },
        headers=_headers(tok),
    )
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "SOURCE_SYSTEM_INACTIVE"

    # Historical batch remains accessible.
    assert (
        live_api_client.get(
            f"/api/v1/ingestion/batches/{up.json()['id']}", headers=_headers(tok)
        ).status_code
        == 200
    )


@pytest.mark.integration
def test_csv_xlsx_datasets_validation_normalization_and_no_storage_leak(
    live_api_client: TestClient,
) -> None:
    org = _register(live_api_client, "etl@acme.com", "etl-acme")
    tok = org["access_token"]
    src = _create_source(live_api_client, tok)
    src_id = src["id"]

    # 1. Valid customers, orders, transactions, support_tickets CSVs.
    for fname, dtype, expected_rows in (
        ("customers_valid.csv", "customers", 3),
        ("orders_valid.csv", "orders", 2),
        ("transactions_valid.csv", "transactions", 2),
        ("support_tickets_valid.csv", "support_tickets", 2),
    ):
        resp = live_api_client.post(
            "/api/v1/ingestion/upload",
            data={"source_system_id": src_id, "dataset_type": dtype},
            files={"file": (fname, (FIXTURES / fname).read_bytes(), "text/csv")},
            headers=_headers(tok),
        )
        assert resp.status_code == 201, resp.text
        body = resp.json()
        assert body["status"] == "completed"
        assert body["total_rows"] == expected_rows
        assert body["loaded_rows"] == expected_rows
        assert body["failed_rows"] == 0
        # Never expose internal storage_key in API responses.
        assert "storage_key" not in body

    # 2. Mixed invalid CSV -> completed_with_errors with multi-error row & reconciled counters.
    bad = live_api_client.post(
        "/api/v1/ingestion/upload",
        data={"source_system_id": src_id, "dataset_type": "customers"},
        files={
            "file": (
                "customers_invalid.csv",
                (FIXTURES / "customers_invalid.csv").read_bytes(),
                "text/csv",
            )
        },
        headers=_headers(tok),
    )
    assert bad.status_code == 201
    b_body = bad.json()
    assert b_body["status"] == "completed_with_errors"
    assert b_body["total_rows"] == 4
    assert b_body["loaded_rows"] == 1
    assert b_body["failed_rows"] == 3

    errs = live_api_client.get(
        f"/api/v1/ingestion/batches/{b_body['id']}/errors", headers=_headers(tok)
    )
    assert errs.status_code == 200
    assert errs.json()["total"] == 3
    row3 = next(item for item in errs.json()["items"] if item["row_number"] == 3)
    assert len(row3["errors"]) >= 3

    summary = live_api_client.get(
        f"/api/v1/ingestion/batches/{b_body['id']}/validation-summary", headers=_headers(tok)
    )
    assert summary.status_code == 200
    assert "unexpected_col" in summary.json()["quality_summary"]["unexpected_columns"]

    # 3. Missing required columns -> failed batch.
    missing = live_api_client.post(
        "/api/v1/ingestion/upload",
        data={"source_system_id": src_id, "dataset_type": "customers"},
        files={
            "file": (
                "customers_missing_columns.csv",
                (FIXTURES / "customers_missing_columns.csv").read_bytes(),
                "text/csv",
            )
        },
        headers=_headers(tok),
    )
    assert missing.status_code == 201
    assert missing.json()["status"] == "failed"

    # 4. Multi-sheet XLSX requires worksheet_name; explicit selection loads cleanly.
    xlsx_bytes = (FIXTURES / "mixed_quality.xlsx").read_bytes()
    xlsx_mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    no_sheet = live_api_client.post(
        "/api/v1/ingestion/upload",
        data={"source_system_id": src_id, "dataset_type": "customers"},
        files={"file": ("mixed_quality.xlsx", xlsx_bytes, xlsx_mime)},
        headers=_headers(tok),
    )
    assert no_sheet.status_code == 400
    assert no_sheet.json()["error"]["code"] == "MULTIPLE_WORKSHEETS"

    ok_xlsx = live_api_client.post(
        "/api/v1/ingestion/upload",
        data={
            "source_system_id": src_id,
            "dataset_type": "customers",
            "worksheet_name": "customers_mixed",
        },
        files={"file": ("mixed_quality.xlsx", xlsx_bytes, xlsx_mime)},
        headers=_headers(tok),
    )
    assert ok_xlsx.status_code == 201, ok_xlsx.text
    x_body = ok_xlsx.json()
    assert x_body["status"] == "completed_with_errors"
    # Phase 4 identity resolution catches that XLSX-001 shares unverified phone +919876543210
    # with CUST-002 from customers_valid.csv, routing it safely to manual review instead of merging.
    assert x_body["loaded_rows"] == 0
    assert x_body["review_required_rows"] == 1
    assert x_body["failed_rows"] == 1
    assert x_body["duplicate_rows"] == 1


@pytest.mark.integration
def test_upload_security_rejections_and_oversized(
    integration_settings: Settings,
    live_api_client: TestClient,
    tmp_path: Path,
) -> None:
    org = _register(live_api_client, "sec@acme.com", "sec-acme")
    tok = org["access_token"]
    src = _create_source(live_api_client, tok)
    src_id = src["id"]

    # Unsupported extension (.exe)
    assert (
        live_api_client.post(
            "/api/v1/ingestion/upload",
            data={"source_system_id": src_id, "dataset_type": "customers"},
            files={"file": ("evil.exe", b"MZ1234", "application/octet-stream")},
            headers=_headers(tok),
        ).status_code
        == 415
    )

    # Path traversal filename
    trav = live_api_client.post(
        "/api/v1/ingestion/upload",
        data={"source_system_id": src_id, "dataset_type": "customers"},
        files={"file": ("../../etc/passwd.csv", b"external_id\n1\n", "text/csv")},
        headers=_headers(tok),
    )
    assert trav.status_code == 400
    assert trav.json()["error"]["code"] == "INVALID_FILENAME"

    # Empty file
    assert (
        live_api_client.post(
            "/api/v1/ingestion/upload",
            data={"source_system_id": src_id, "dataset_type": "customers"},
            files={"file": ("empty.csv", b"", "text/csv")},
            headers=_headers(tok),
        ).status_code
        == 422
    )

    # Oversized file (configured 1 MB cap in test app)
    small_settings = integration_settings.model_copy(
        update={"MAX_UPLOAD_SIZE_MB": 1, "INGESTION_STORAGE_DIR": str(tmp_path / "uploads")}
    )
    app = create_app(settings=small_settings)
    with TestClient(app, raise_server_exceptions=False) as client:
        oversized = client.post(
            "/api/v1/ingestion/upload",
            data={"source_system_id": src_id, "dataset_type": "customers"},
            files={"file": ("big.csv", b"a" * (1024 * 1024 + 10), "text/csv")},
            headers=_headers(tok),
        )
        assert oversized.status_code == 413


@pytest.mark.integration
def test_idempotency_duplicates_retry_and_audit_privacy(live_api_client: TestClient) -> None:
    org = _register(live_api_client, "idem@acme.com", "idem-acme")
    tok = org["access_token"]
    org_id = org["active_organization"]["id"]
    src1 = _create_source(live_api_client, tok, key="src_one")
    src2 = _create_source(live_api_client, tok, key="src_two")

    # Upload customers_duplicates.csv -> 2 loaded, 1 intra-file duplicate.
    dup_bytes = (FIXTURES / "customers_duplicates.csv").read_bytes()
    first = live_api_client.post(
        "/api/v1/ingestion/upload",
        data={"source_system_id": src1["id"], "dataset_type": "customers"},
        files={"file": ("customers_duplicates.csv", dup_bytes, "text/csv")},
        headers=_headers(tok, **{"Idempotency-Key": "upload-key-1"}),
    )
    assert first.status_code == 201
    assert first.json()["loaded_rows"] == 2
    assert first.json()["duplicate_rows"] == 1
    assert first.json()["is_duplicate_upload"] is False

    # Same Idempotency-Key returns same batch without reprocessing.
    same_key = live_api_client.post(
        "/api/v1/ingestion/upload",
        data={"source_system_id": src1["id"], "dataset_type": "customers"},
        files={"file": ("customers_duplicates.csv", dup_bytes, "text/csv")},
        headers=_headers(tok, **{"Idempotency-Key": "upload-key-1"}),
    )
    assert same_key.status_code == 201
    assert same_key.json()["id"] == first.json()["id"]
    assert same_key.json()["is_duplicate_upload"] is True

    # Same file checksum (no idempotency key) returns same batch.
    same_chk = live_api_client.post(
        "/api/v1/ingestion/upload",
        data={"source_system_id": src1["id"], "dataset_type": "customers"},
        files={"file": ("renamed.csv", dup_bytes, "text/csv")},
        headers=_headers(tok),
    )
    assert same_chk.status_code == 201
    assert same_chk.json()["id"] == first.json()["id"]
    assert same_chk.json()["is_duplicate_upload"] is True

    # Same file uploaded to a DIFFERENT source system creates a distinct batch.
    other_src = live_api_client.post(
        "/api/v1/ingestion/upload",
        data={"source_system_id": src2["id"], "dataset_type": "customers"},
        files={"file": ("customers_duplicates.csv", dup_bytes, "text/csv")},
        headers=_headers(tok),
    )
    assert other_src.status_code == 201
    assert other_src.json()["id"] != first.json()["id"]
    assert other_src.json()["is_duplicate_upload"] is False

    # Cross-batch duplicate (different checksum, same external_id DUP-001 on src1).
    cross_csv = (
        b"external_id,full_name,email\nDUP-001,Again,dup1@example.com\nDUP-009,New,n@example.com\n"
    )
    cross_res = live_api_client.post(
        "/api/v1/ingestion/upload",
        data={"source_system_id": src1["id"], "dataset_type": "customers"},
        files={"file": ("cross.csv", cross_csv, "text/csv")},
        headers=_headers(tok),
    )
    assert cross_res.status_code == 201
    assert cross_res.json()["duplicate_rows"] == 1
    assert cross_res.json()["loaded_rows"] == 1

    # Completed batch cannot be retried or cancelled.
    assert (
        live_api_client.post(
            f"/api/v1/ingestion/batches/{first.json()['id']}/retry", headers=_headers(tok)
        ).status_code
        == 409
    )
    assert (
        live_api_client.post(
            f"/api/v1/ingestion/batches/{first.json()['id']}/cancel", headers=_headers(tok)
        ).status_code
        == 409
    )

    # Retry on completed_with_errors preserves loaded rows and increments retry_count.
    inv_bytes = (FIXTURES / "customers_invalid.csv").read_bytes()
    partial = live_api_client.post(
        "/api/v1/ingestion/upload",
        data={"source_system_id": src1["id"], "dataset_type": "customers"},
        files={"file": ("customers_invalid.csv", inv_bytes, "text/csv")},
        headers=_headers(tok),
    )
    retried = live_api_client.post(
        f"/api/v1/ingestion/batches/{partial.json()['id']}/retry", headers=_headers(tok)
    )
    assert retried.status_code == 200
    assert retried.json()["retry_count"] == 1
    assert retried.json()["loaded_rows"] == 1
    assert retried.json()["failed_rows"] == 3

    # Audit log captures ingestion events and ZERO raw customer emails/names.
    audit = live_api_client.get(f"/api/v1/organizations/{org_id}/audit-logs", headers=_headers(tok))
    assert audit.status_code == 200
    assert "dup1@example.com" not in audit.text
    assert "First Entry" not in audit.text
    actions = {item["action"] for item in audit.json()}
    assert "source_system.created" in actions
    assert "ingestion.batch_created" in actions
    assert "ingestion.retry_initiated" in actions


@pytest.mark.integration
def test_cross_tenant_isolation_and_rbac_for_ingestion(live_api_client: TestClient) -> None:
    org_a = _register(live_api_client, "ownera@ing.com", "ing-a")
    org_b = _register(live_api_client, "ownerb@ing.com", "ing-b")
    tok_a = org_a["access_token"]
    tok_b = org_b["access_token"]
    org_a_id = org_a["active_organization"]["id"]
    org_b_id = org_b["active_organization"]["id"]

    src_a = _create_source(live_api_client, tok_a, key="src_a")
    src_b = _create_source(live_api_client, tok_b, key="src_b")

    # CSV containing an `organization_id` column pointing to Org B must NOT override Org A!
    spoof_csv = f"external_id,full_name,organization_id\nSP-1,Spoofed,{org_b_id}\n".encode()
    up_a = live_api_client.post(
        "/api/v1/ingestion/upload",
        data={"source_system_id": src_a["id"], "dataset_type": "customers"},
        files={"file": ("spoof.csv", spoof_csv, "text/csv")},
        headers=_headers(tok_a),
    )
    assert up_a.status_code == 201
    assert up_a.json()["organization_id"] == org_a_id
    batch_a_id = up_a.json()["id"]

    # Org B cannot read, retry, cancel, inspect errors/records, or deactivate Org A resources.
    assert (
        live_api_client.get(
            f"/api/v1/ingestion/batches/{batch_a_id}", headers=_headers(tok_b)
        ).status_code
        == 404
    )
    assert (
        live_api_client.get(
            f"/api/v1/ingestion/batches/{batch_a_id}/errors", headers=_headers(tok_b)
        ).status_code
        == 404
    )
    assert (
        live_api_client.post(
            f"/api/v1/ingestion/batches/{batch_a_id}/retry", headers=_headers(tok_b)
        ).status_code
        == 404
    )
    assert (
        live_api_client.delete(
            f"/api/v1/source-systems/{src_a['id']}", headers=_headers(tok_b)
        ).status_code
        == 404
    )
    assert (
        live_api_client.post(
            "/api/v1/ingestion/upload",
            data={"source_system_id": src_b["id"], "dataset_type": "customers"},
            files={"file": ("ok.csv", b"external_id\nX1\n", "text/csv")},
            headers=_headers(tok_a),
        ).status_code
        == 404
    )

    # RBAC checks: ANALYST (read + summary + errors), VIEWER (read only), SUPPORT_AGENT (denied).
    for role in (RoleName.ANALYST, RoleName.VIEWER, RoleName.SUPPORT_AGENT):
        email = f"{role.value.lower()}@ing.com"
        inv = live_api_client.post(
            f"/api/v1/organizations/{org_a_id}/invitations",
            json={"email": email, "role": role.value},
            headers=_headers(tok_a),
        )
        assert inv.status_code == 201
        tok_inv = inv.json()["invitation_token"]
        live_api_client.post(
            "/api/v1/invitations/accept",
            json={"token": tok_inv, "full_name": role.value, "password": "StrongPassword123"},
        )
        login_tok = live_api_client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "StrongPassword123"},
        ).json()["access_token"]

        # None of these roles can upload or create source systems.
        assert (
            live_api_client.post(
                "/api/v1/source-systems",
                json={
                    "system_key": f"no_{uuid.uuid4().hex[:4]}",
                    "name": "No",
                    "system_type": "crm",
                },
                headers=_headers(login_tok),
            ).status_code
            == 403
        )
        if role == RoleName.SUPPORT_AGENT:
            assert (
                live_api_client.get(
                    "/api/v1/ingestion/batches", headers=_headers(login_tok)
                ).status_code
                == 403
            )
        elif role == RoleName.VIEWER:
            assert (
                live_api_client.get(
                    "/api/v1/ingestion/batches", headers=_headers(login_tok)
                ).status_code
                == 200
            )
            assert (
                live_api_client.get(
                    f"/api/v1/ingestion/batches/{batch_a_id}/errors", headers=_headers(login_tok)
                ).status_code
                == 403
            )
        elif role == RoleName.ANALYST:
            assert (
                live_api_client.get(
                    f"/api/v1/ingestion/batches/{batch_a_id}/errors", headers=_headers(login_tok)
                ).status_code
                == 200
            )


@pytest.mark.integration
def test_large_csv_chunked_ingestion_5000_rows(live_api_client: TestClient) -> None:
    org = _register(live_api_client, "perf@acme.com", "perf-acme")
    tok = org["access_token"]
    src = _create_source(live_api_client, tok)
    large_bytes = (FIXTURES / "customers_large.csv").read_bytes()

    resp = live_api_client.post(
        "/api/v1/ingestion/upload",
        data={"source_system_id": src["id"], "dataset_type": "customers"},
        files={"file": ("customers_large.csv", large_bytes, "text/csv")},
        headers=_headers(tok),
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["status"] == "completed"
    assert body["total_rows"] == 5_000
    assert body["loaded_rows"] == 5_000
    assert body["failed_rows"] == 0
