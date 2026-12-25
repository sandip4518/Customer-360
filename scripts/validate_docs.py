#!/usr/bin/env python3
"""Automated Phase 0 documentation, architecture, ERD, traceability, and security validator.

Uses only the Python standard library (plus optional PyYAML check when installed).
Reports genuine PASS / FAIL / SKIPPED results and exits non-zero on any FAIL.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent

REQUIRED_FILES = [
    "README.md",
    ".gitignore",
    ".env.example",
    "docker-compose.yml",
    "docs/project/WORKSPACE_INSPECTION.md",
    "docs/product/PRD.md",
    "docs/product/FUNCTIONAL_REQUIREMENTS.md",
    "docs/product/NON_FUNCTIONAL_REQUIREMENTS.md",
    "docs/product/USER_STORIES.md",
    "docs/architecture/SYSTEM_ARCHITECTURE.md",
    "docs/architecture/DATA_ENGINEERING.md",
    "docs/database/DATABASE_DESIGN.md",
    "docs/database/ERD.md",
    "docs/api/API_SPECIFICATION.md",
    "docs/security/SECURITY.md",
    "docs/analytics/ANALYTICS_DESIGN.md",
    "docs/ml/ML_DESIGN.md",
    "docs/testing/TESTING_STRATEGY.md",
    "docs/project/ROADMAP.md",
    "docs/project/DEVELOPMENT_SETUP.md",
]

REQUIRED_PRD_SECTIONS = [
    "Executive Summary",
    "Product Vision",
    "Problem Statement",
    "Proposed Solution",
    "Business Objectives",
    "Target Users",
    "User Personas",
    "Core Product Modules",
    "Functional Requirements",
    "Non-Functional Requirements",
    "User Journeys",
    "User Stories",
    "Acceptance Criteria",
    "MVP Scope",
    "Future Scope",
    "Business Success Metrics",
    "Risks and Dependencies",
    "Assumptions",
    "Out-of-Scope Features",
    "Release Strategy",
]

VALID_MERMAID_HEADERS = (
    "flowchart",
    "graph",
    "sequenceDiagram",
    "stateDiagram",
    "stateDiagram-v2",
    "classDiagram",
    "erDiagram",
    "xychart-beta",
)

SECRET_PATTERNS = [
    ("AWS Access Key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GitHub Token", re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{36,}\b")),
    ("Private Key Block", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----")),
    ("Generic Bearer Hardcoded JWT", re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")),
    ("OpenAI/API sk- Key", re.compile(r"\bsk-[A-Za-z0-9]{24,}\b")),
]

IGNORE_DIRS = {".git", "__pycache__", ".pytest_cache", ".venv", "venv", "node_modules"}


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def result(name: str, status: str, evidence: str, errors: list[str] | None = None) -> dict[str, Any]:
    return {
        "check": name,
        "status": status,
        "evidence": evidence,
        "errors": errors or [],
    }


def check_required_documents(root: Path = ROOT, include_report: bool = False) -> dict[str, Any]:
    targets = list(REQUIRED_FILES)
    if include_report:
        targets.append("docs/testing/PHASE_0_VALIDATION_REPORT.md")
    missing = []
    too_small = []
    for rel in targets:
        p = root / rel
        if not p.is_file():
            missing.append(rel)
        elif p.stat().st_size < 100:
            too_small.append(f"{rel} ({p.stat().st_size} bytes)")
    errors = []
    if missing:
        errors.append(f"Missing files: {', '.join(missing)}")
    if too_small:
        errors.append(f"Empty/too-small files: {', '.join(too_small)}")
    if errors:
        return result("Required documents", "FAIL", "; ".join(errors), errors)
    return result(
        "Required documents",
        "PASS",
        f"All {len(targets)} required files exist and are non-empty (>= 100 bytes).",
    )


def check_prd_sections(root: Path = ROOT) -> dict[str, Any]:
    prd_path = root / "docs/product/PRD.md"
    if not prd_path.is_file():
        return result("PRD mandatory sections", "FAIL", "PRD.md not found", ["PRD.md missing"])
    content = read_text(prd_path)
    missing = [s for s in REQUIRED_PRD_SECTIONS if not re.search(rf"^##\s+(?:\d+\.\s*)?{re.escape(s)}\b", content, re.M)]
    if missing:
        return result("PRD mandatory sections", "FAIL", f"Missing sections: {', '.join(missing)}", missing)
    return result("PRD mandatory sections", "PASS", f"All {len(REQUIRED_PRD_SECTIONS)} mandatory PRD sections present.")


def iter_markdown_files(root: Path = ROOT) -> list[Path]:
    files: list[Path] = []
    for path in root.rglob("*.md"):
        if any(part in IGNORE_DIRS for part in path.parts):
            continue
        files.append(path)
    return sorted(files)


def strip_fenced_code_blocks(text: str) -> str:
    return re.sub(r"```.*?```", "", text, flags=re.S)


def check_markdown_links(root: Path = ROOT) -> dict[str, Any]:
    link_re = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
    broken: list[str] = []
    checked = 0
    for md in iter_markdown_files(root):
        text = strip_fenced_code_blocks(read_text(md))
        for raw_target in link_re.findall(text):
            target = raw_target.strip().split(" ")[0]
            if not target or target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            target_path = target.split("#", 1)[0]
            if not target_path:
                continue
            checked += 1
            resolved = (md.parent / target_path).resolve()
            if not resolved.exists():
                rel_md = md.relative_to(root).as_posix()
                broken.append(f"{rel_md} -> {raw_target}")
    if broken:
        return result("Markdown links", "FAIL", f"{len(broken)} broken link(s) out of {checked}", broken)
    return result("Markdown links", "PASS", f"All {checked} relative internal links resolved cleanly.")


def check_requirement_ids(root: Path = ROOT) -> dict[str, Any]:
    errors: list[str] = []

    fr_text = read_text(root / "docs/product/FUNCTIONAL_REQUIREMENTS.md")
    fr_defs = re.findall(r"^###\s+(FR-\d{3})\b", fr_text, re.M)
    fr_dups = sorted({x for x in fr_defs if fr_defs.count(x) > 1})
    if fr_dups:
        errors.append(f"Duplicate FR definitions: {fr_dups}")

    nfr_text = read_text(root / "docs/product/NON_FUNCTIONAL_REQUIREMENTS.md")
    nfr_defs = re.findall(r"^\|\s*`(NFR-\d{3})`\s*\|", nfr_text, re.M)
    nfr_dups = sorted({x for x in nfr_defs if nfr_defs.count(x) > 1})
    if nfr_dups:
        errors.append(f"Duplicate NFR definitions: {nfr_dups}")

    us_text = read_text(root / "docs/product/USER_STORIES.md")
    us_defs = re.findall(r"^###\s+(US-\d{3})\b", us_text, re.M)
    us_dups = sorted({x for x in us_defs if us_defs.count(x) > 1})
    if us_dups:
        errors.append(f"Duplicate US definitions: {us_dups}")

    if not fr_defs or not nfr_defs or not us_defs:
        errors.append("Expected non-empty FR, NFR, and US definitions.")

    if errors:
        return result("Requirement IDs", "FAIL", "; ".join(errors), errors)
    return result(
        "Requirement IDs",
        "PASS",
        f"Unique IDs verified: {len(fr_defs)} FRs, {len(nfr_defs)} NFRs, {len(us_defs)} USs (0 duplicates).",
    )


def parse_fr_priorities(root: Path = ROOT) -> dict[str, str]:
    fr_text = read_text(root / "docs/product/FUNCTIONAL_REQUIREMENTS.md")
    blocks = re.split(r"(?=^###\s+FR-\d{3}\b)", fr_text, flags=re.M)
    mapping: dict[str, str] = {}
    for block in blocks:
        m_id = re.match(r"^###\s+(FR-\d{3})\b", block)
        if not m_id:
            continue
        m_pri = re.search(r"-\s*\*\*Priority:\*\*\s*(Must Have|Should Have|Could Have)", block)
        mapping[m_id.group(1)] = m_pri.group(1) if m_pri else "UNKNOWN"
    return mapping


def check_traceability(root: Path = ROOT) -> dict[str, Any]:
    errors: list[str] = []
    fr_priorities = parse_fr_priorities(root)
    valid_frs = set(fr_priorities)
    must_have_frs = {fid for fid, pri in fr_priorities.items() if pri == "Must Have"}

    unknown_pri = [fid for fid, pri in fr_priorities.items() if pri == "UNKNOWN"]
    if unknown_pri:
        errors.append(f"FRs missing Priority label: {unknown_pri}")

    us_text = read_text(root / "docs/product/USER_STORIES.md")
    us_refs = set(re.findall(r"\bFR-\d{3}\b", us_text))
    invalid_us_refs = sorted(us_refs - valid_frs)
    if invalid_us_refs:
        errors.append(f"USER_STORIES references unknown FRs: {invalid_us_refs}")

    missing_must_in_us = sorted(must_have_frs - us_refs)
    if missing_must_in_us:
        errors.append(f"Must Have FRs not referenced in USER_STORIES: {missing_must_in_us}")

    test_text = read_text(root / "docs/testing/TESTING_STRATEGY.md")
    trace_rows = re.findall(r"^\|\s*`(FR-\d{3})`\s*\|\s*([^|]+)\|\s*([^|]+)\|\s*([^|]+)\|", test_text, re.M)
    mapped_frs = {r[0] for r in trace_rows}
    invalid_test_refs = sorted(mapped_frs - valid_frs)
    if invalid_test_refs:
        errors.append(f"TESTING_STRATEGY maps unknown FRs: {invalid_test_refs}")

    missing_must_in_tests = sorted(must_have_frs - mapped_frs)
    if missing_must_in_tests:
        errors.append(f"Must Have FRs missing from test traceability matrix: {missing_must_in_tests}")

    missing_all_in_tests = sorted(valid_frs - mapped_frs)
    if missing_all_in_tests:
        errors.append(f"FRs missing from test traceability matrix: {missing_all_in_tests}")

    if errors:
        return result("Requirement traceability", "FAIL", "; ".join(errors), errors)
    return result(
        "Requirement traceability",
        "PASS",
        f"All {len(must_have_frs)} Must Have FRs mapped in USER_STORIES & TESTING_STRATEGY; "
        f"{len(mapped_frs)}/{len(valid_frs)} total FRs mapped to planned test IDs.",
    )


def extract_mermaid_blocks(text: str) -> list[str]:
    return re.findall(r"```mermaid\s*\n(.*?)```", text, flags=re.S)


def check_mermaid_diagrams(root: Path = ROOT) -> dict[str, Any]:
    errors: list[str] = []
    total_blocks = 0
    for md in iter_markdown_files(root):
        text = read_text(md)
        rel = md.relative_to(root).as_posix()
        # Check balanced code fences
        fence_count = len(re.findall(r"^```", text, flags=re.M))
        if fence_count % 2 != 0:
            errors.append(f"{rel}: unbalanced fenced code blocks ({fence_count} fences)")
        blocks = extract_mermaid_blocks(text)
        for idx, block in enumerate(blocks, start=1):
            total_blocks += 1
            lines = [ln.strip() for ln in block.splitlines() if ln.strip() and not ln.strip().startswith("%%")]
            if not lines:
                errors.append(f"{rel} block #{idx}: empty Mermaid block")
                continue
            header = lines[0]
            if not any(header.startswith(h) for h in VALID_MERMAID_HEADERS):
                errors.append(f"{rel} block #{idx}: unsupported header '{header}'")
            if re.search(r"<br\s*/?>|<div|<span|<b>", block, flags=re.I):
                errors.append(f"{rel} block #{idx}: contains HTML tags in Mermaid label")
            if header.startswith("erDiagram"):
                in_entity = False
                for line_no, raw_ln in enumerate(block.splitlines(), start=1):
                    stripped = raw_ln.strip()
                    if not stripped or stripped.startswith("%%"):
                        continue
                    if re.match(r"^[a-z_][a-z0-9_]*\s*\{$", stripped):
                        if in_entity:
                            errors.append(f"{rel} block #{idx} line {line_no}: nested entity block '{stripped}'")
                        in_entity = True
                    elif stripped == "}":
                        if not in_entity:
                            errors.append(f"{rel} block #{idx} line {line_no}: stray closing brace '}}'")
                        in_entity = False
                if in_entity:
                    errors.append(f"{rel} block #{idx}: unclosed entity block in erDiagram")

    arch_blocks = extract_mermaid_blocks(read_text(root / "docs/architecture/SYSTEM_ARCHITECTURE.md"))
    if len(arch_blocks) < 5:
        errors.append(f"SYSTEM_ARCHITECTURE.md expected >= 5 Mermaid diagrams, found {len(arch_blocks)}")

    mmdc_path = shutil.which("mmdc")
    if errors:
        return result("Mermaid diagrams (structural)", "FAIL", "; ".join(errors), errors)
    note = (
        f"Validated {total_blocks} Mermaid block(s) structurally ({len(arch_blocks)} in SYSTEM_ARCHITECTURE.md, 1 ERD). "
        f"External mmdc renderer: {'available at ' + mmdc_path if mmdc_path else 'NOT INSTALLED (render check SKIPPED)'}."
    )
    return result("Mermaid diagrams (structural)", "PASS", note)


def check_erd_consistency(root: Path = ROOT) -> dict[str, Any]:
    errors: list[str] = []
    db_text = read_text(root / "docs/database/DATABASE_DESIGN.md")
    erd_text = read_text(root / "docs/database/ERD.md")

    design_tables = re.findall(r"^###\s+3\.\d+\s+`([a-z_]+)`", db_text, re.M)
    if not design_tables:
        return result("ERD consistency", "FAIL", "No table sections found in DATABASE_DESIGN.md", ["No tables"])

    erd_blocks = extract_mermaid_blocks(erd_text)
    if not erd_blocks:
        return result("ERD consistency", "FAIL", "No Mermaid erDiagram block found in ERD.md", ["Missing erDiagram"])
    erd_block = erd_blocks[0]

    erd_entities = re.findall(r"^\s*([a-z_]+)\s*\{", erd_block, re.M)
    erd_entity_set = set(erd_entities)
    design_set = set(design_tables)

    missing_in_erd = sorted(design_set - erd_entity_set)
    extra_in_erd = sorted(erd_entity_set - design_set)
    if missing_in_erd:
        errors.append(f"Tables in DATABASE_DESIGN missing from ERD: {missing_in_erd}")
    if extra_in_erd:
        errors.append(f"Entities in ERD missing from DATABASE_DESIGN: {extra_in_erd}")

    # Check every entity has a PK line
    for match in re.finditer(r"^\s*([a-z_]+)\s*\{(.*?)\}", erd_block, flags=re.S | re.M):
        ent_name, body = match.group(1), match.group(2)
        if not re.search(r"\bPK\b", body):
            errors.append(f"ERD entity '{ent_name}' missing PK")

    # Check every relationship references valid entities
    rel_re = re.compile(r"^\s*([a-z_]+)\s+[\|\}o][\|\-o][-\.]{2}[o\|\-\.][\|\{o]\s+([a-z_]+)\s*:", re.M)
    rels = rel_re.findall(erd_block)
    if not rels:
        errors.append("No relationship lines parsed from ERD.md")
    for left, right in rels:
        if left not in erd_entity_set:
            errors.append(f"ERD relationship references unknown left entity '{left}'")
        if right not in erd_entity_set:
            errors.append(f"ERD relationship references unknown right entity '{right}'")

    if errors:
        return result("ERD consistency", "FAIL", "; ".join(errors), errors)
    return result(
        "ERD consistency",
        "PASS",
        f"{len(design_tables)} tables match ERD entities 1:1; all entities declare PK; "
        f"{len(rels)} relationship edges reference valid entities.",
    )


def check_security_and_env(root: Path = ROOT) -> dict[str, Any]:
    errors: list[str] = []

    env_note = ".env absent"
    env_file = root / ".env"
    if env_file.exists():
        # Distinguish expected ignored local dev .env from tracked or unignored .env files.
        is_tracked = False
        is_ignored = False
        try:
            tracked_proc = subprocess.run(
                ["git", "ls-files", "--error-unmatch", ".env"],
                cwd=root,
                capture_output=True,
                check=False,
            )
            is_tracked = tracked_proc.returncode == 0
            ignored_proc = subprocess.run(
                ["git", "check-ignore", "-q", ".env"],
                cwd=root,
                capture_output=True,
                check=False,
            )
            is_ignored = ignored_proc.returncode == 0
        except OSError:
            is_tracked = False
            is_ignored = False
        if is_tracked:
            errors.append("Real .env file is TRACKED by Git; remove it from index immediately.")
        elif not is_ignored:
            errors.append("Real .env file exists in workspace root and is NOT Git-ignored.")
        else:
            env_note = "local .env present (verified Git-ignored and untracked)"

    gitignore = read_text(root / ".gitignore")
    for required_pattern in [".env", "*.pem", "*.key", ".venv/", "node_modules/", "*.csv"]:
        if required_pattern not in gitignore:
            errors.append(f".gitignore missing pattern '{required_pattern}'")

    env_example = read_text(root / ".env.example")
    if "replace_with_" not in env_example:
        errors.append(".env.example should use explicit placeholder values.")

    sec_text = read_text(root / "docs/security/SECURITY.md")
    for topic in ["Argon2", "JWT", "tenant isolation", "Row-Level Security", "CORS", "DPDP", "upload"]:
        if topic.lower() not in sec_text.lower():
            errors.append(f"SECURITY.md missing expected topic '{topic}'")

    # Scan compose YAML syntax if PyYAML available
    compose_status = "PyYAML check skipped"
    try:
        import yaml  # type: ignore

        data = yaml.safe_load(read_text(root / "docker-compose.yml"))
        services = list((data or {}).get("services", {}).keys())
        forbidden = {"redis", "celery", "kafka", "zookeeper", "rabbitmq"} & {s.lower() for s in services}
        if forbidden:
            errors.append(f"docker-compose.yml contains unapproved extra services: {sorted(forbidden)}")
        compose_status = f"docker-compose.yml valid YAML with services={services}"
    except ImportError:
        pass
    except Exception as exc:
        errors.append(f"docker-compose.yml YAML parse error: {exc}")

    if errors:
        return result("Security & environment checklist", "FAIL", "; ".join(errors), errors)
    return result(
        "Security & environment checklist",
        "PASS",
        f".gitignore patterns verified, {env_note}, .env.example uses placeholders, SECURITY.md complete, {compose_status}.",
    )


def check_secret_scan(root: Path = ROOT) -> dict[str, Any]:
    findings: list[str] = []
    scanned = 0
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if any(part in IGNORE_DIRS for part in path.parts):
            continue
        if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".ico", ".pdf", ".zip"}:
            continue
        # Do not self-flag regex definitions inside this validator script
        if path.resolve() == Path(__file__).resolve():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        scanned += 1
        rel = path.relative_to(root).as_posix()
        for label, pattern in SECRET_PATTERNS:
            if pattern.search(text):
                findings.append(f"{rel}: matched {label}")
    if findings:
        return result("Secret pattern scan", "FAIL", f"{len(findings)} potential secret(s) found", findings)
    return result("Secret pattern scan", "PASS", f"Scanned {scanned} text files; 0 hardcoded secret patterns detected.")


def run_all_checks(root: Path = ROOT, include_report: bool = False) -> list[dict[str, Any]]:
    results = [
        check_required_documents(root, include_report=include_report),
        check_prd_sections(root),
        check_markdown_links(root),
        check_requirement_ids(root),
        check_traceability(root),
        check_mermaid_diagrams(root),
        check_erd_consistency(root),
        check_security_and_env(root),
        check_secret_scan(root),
    ]
    mmdc = shutil.which("mmdc")
    if not mmdc:
        results.append(
            result(
                "Mermaid CLI render (mmdc)",
                "SKIPPED",
                "mmdc executable not installed on host PATH; structural validation executed above.",
            )
        )
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Customer 360 Phase 0 foundation.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    parser.add_argument("--include-report", action="store_true", help="Require PHASE_0_VALIDATION_REPORT.md to exist.")
    args = parser.parse_args()

    results = run_all_checks(ROOT, include_report=args.include_report)
    failed = [r for r in results if r["status"] == "FAIL"]

    if args.json:
        print(json.dumps({"results": results, "failed_count": len(failed)}, indent=2))
    else:
        print("Customer 360 - Phase 0 Validation Summary")
        print("=" * 72)
        for r in results:
            print(f"[{r['status']:<7}] {r['check']}: {r['evidence']}")
            for err in r["errors"]:
                print(f"          - {err}")
        print("=" * 72)
        passed = sum(1 for r in results if r["status"] == "PASS")
        skipped = sum(1 for r in results if r["status"] == "SKIPPED")
        print(f"Totals: {passed} PASS, {len(failed)} FAIL, {skipped} SKIPPED")

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
