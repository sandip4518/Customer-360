"""Programmatically generate all 10 synthetic Phase 3 test fixture files (zero real PII)."""

from __future__ import annotations

import csv
from pathlib import Path

import openpyxl

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "tests" / "fixtures"


def generate_all(output_dir: Path = FIXTURES_DIR, large_rows: int = 5_000) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    created: list[Path] = []

    def write_csv(name: str, rows: list[list[str]], *, bom: bool = False) -> Path:
        path = output_dir / name
        enc = "utf-8-sig" if bom else "utf-8"
        with path.open("w", encoding=enc, newline="") as fh:
            writer = csv.writer(fh)
            writer.writerows(rows)
        created.append(path)
        return path

    # 1. customers_valid.csv (with UTF-8 BOM & whitespace/case normalization tests)
    write_csv(
        "customers_valid.csv",
        [
            ["external_id", "full_name", "email", "phone", "country_code", "city", "created_at"],
            [
                "CUST-001",
                "  Alice Synthetic  ",
                "ALICE@example.com ",
                "+1 415-555-0101",
                "us",
                "Austin",
                "2026-01-10T09:30:00Z",
            ],
            [
                "CUST-002",
                "Bob Example",
                "bob@example.org",
                "9876543210",
                "IN",
                "Pune",
                "2026-01-11 12:00:00",
            ],
            [
                "CUST-003",
                "Clara Test",
                "clara@example.net",
                "+44 20 7946 0192",
                "GB",
                "London",
                "2026-01-12",
            ],
        ],
        bom=True,
    )

    # 2. customers_invalid.csv (missing ID, bad email, bad date, bad phone, multi-error row, extra col)
    write_csv(
        "customers_invalid.csv",
        [
            [
                "external_id",
                "full_name",
                "email",
                "phone",
                "country_code",
                "created_at",
                "unexpected_col",
            ],
            [
                "CUST-101",
                "Valid One",
                "valid1@example.com",
                "+14155550199",
                "US",
                "2026-02-01",
                "note",
            ],
            ["", "Missing ID", "bad@@example.com", "123", "US", "not-a-date", "multi-error"],
            ["CUST-103", "Bad Email", "no-at-symbol", "+14155550122", "US", "2026-02-03", ""],
            ["CUST-104", "Bad Date", "ok@example.com", "+14155550133", "US", "32/13/2026", ""],
        ],
    )

    # 3. customers_duplicates.csv
    write_csv(
        "customers_duplicates.csv",
        [
            ["external_id", "full_name", "email", "phone", "country_code"],
            ["DUP-001", "First Entry", "dup1@example.com", "+14155550001", "US"],
            ["DUP-002", "Second Entry", "dup2@example.com", "+14155550002", "US"],
            ["DUP-001", "Repeated ID", "dup1@example.com", "+14155550001", "US"],
        ],
    )

    # 4. customers_missing_columns.csv (missing required external_id)
    write_csv(
        "customers_missing_columns.csv",
        [
            ["full_name", "email", "phone"],
            ["No ID", "noid@example.com", "+14155550003"],
        ],
    )

    # 5. customers_large.csv (generated programmatically)
    large_path = output_dir / "customers_large.csv"
    with large_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(
            ["external_id", "full_name", "email", "phone", "country_code", "city", "created_at"]
        )
        for idx in range(1, large_rows + 1):
            writer.writerow(
                [
                    f"LG-{idx:06d}",
                    f"Synthetic User {idx}",
                    f"user{idx}@synthetic.example",
                    f"+1415555{idx % 10000:04d}",
                    "US",
                    "Denver",
                    "2026-03-01T00:00:00Z",
                ]
            )
    created.append(large_path)

    # 6. orders_valid.csv
    write_csv(
        "orders_valid.csv",
        [
            [
                "external_order_id",
                "external_customer_id",
                "order_status",
                "currency_code",
                "subtotal_amount",
                "discount_amount",
                "tax_amount",
                "total_amount",
                "ordered_at",
            ],
            [
                "ORD-1001",
                "CUST-001",
                "paid",
                "usd",
                "100.00",
                "10.00",
                "9.00",
                "99.00",
                "2026-02-10T10:00:00Z",
            ],
            [
                "ORD-1002",
                "CUST-002",
                "fulfilled",
                "INR",
                "2500.50",
                "0.00",
                "450.09",
                "2950.59",
                "2026-02-11T11:15:00Z",
            ],
        ],
    )

    # 7. transactions_valid.csv
    write_csv(
        "transactions_valid.csv",
        [
            [
                "external_transaction_id",
                "external_customer_id",
                "external_order_id",
                "transaction_type",
                "status",
                "currency_code",
                "amount",
                "occurred_at",
            ],
            [
                "TX-5001",
                "CUST-001",
                "ORD-1001",
                "payment",
                "succeeded",
                "USD",
                "99.00",
                "2026-02-10T10:01:00Z",
            ],
            [
                "TX-5002",
                "CUST-002",
                "ORD-1002",
                "refund",
                "succeeded",
                "inr",
                "500.00",
                "2026-02-15T14:00:00Z",
            ],
        ],
    )

    # 8. support_tickets_valid.csv
    write_csv(
        "support_tickets_valid.csv",
        [
            [
                "external_ticket_id",
                "external_customer_id",
                "subject",
                "status",
                "priority",
                "channel",
                "opened_at",
                "resolved_at",
            ],
            [
                "TKT-9001",
                "CUST-001",
                "Invoice question",
                "resolved",
                "normal",
                "email",
                "2026-02-12T08:00:00Z",
                "2026-02-12T16:30:00Z",
            ],
            [
                "TKT-9002",
                "CUST-002",
                "Shipping delay",
                "open",
                "high",
                "chat",
                "2026-02-14T09:00:00Z",
                "",
            ],
        ],
    )

    # 9. mixed_quality.xlsx (2 worksheets to exercise worksheet selection + mixed valid/invalid/dup)
    xlsx_path = output_dir / "mixed_quality.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "customers_mixed"
    ws.append(["external_id", "full_name", "email", "phone", "country_code", "created_at"])
    ws.append(
        [
            "XLSX-001",
            "Maya Excel",
            "MAYA@example.com",
            "+91 98765 43210",
            "IN",
            "2026-02-20T00:00:00Z",
        ]
    )
    ws.append(["XLSX-002", "Bad Row", "invalid-email", "00", "US", "bad-date"])
    ws.append(
        ["XLSX-001", "Dup Row", "maya@example.com", "+919876543210", "IN", "2026-02-20T00:00:00Z"]
    )
    ws2 = wb.create_sheet(title="notes")
    ws2.append(["note"])
    ws2.append(["Synthetic metadata sheet"])
    wb.save(xlsx_path)
    wb.close()
    created.append(xlsx_path)

    # 10. malformed_file.csv (unclosed quote + binary/weird row shape)
    malformed_path = output_dir / "malformed_file.csv"
    malformed_path.write_text(
        'external_id,full_name,email\n"CUST-BAD,"Unclosed quote,broken@example.com\n"next,row\n',
        encoding="utf-8",
    )
    created.append(malformed_path)

    return created


if __name__ == "__main__":
    files = generate_all()
    print(f"Generated {len(files)} synthetic fixtures in {FIXTURES_DIR}:")
    for p in files:
        print(f"  - {p.name} ({p.stat().st_size} bytes)")
