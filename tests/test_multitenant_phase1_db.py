"""Phase 1 verification: Option B schema, idempotency, legacy migration, triggers, and DB guards."""

import sqlite3
import tempfile
from pathlib import Path

import pytest

import database
from database import SQLiteBackend, SupabaseBackend, require_tenant_scope


def test_fresh_sqlite_schema_init_idempotent(tmp_path: Path):
    db_path = tmp_path / "fresh.sqlite3"
    b1 = SQLiteBackend(str(db_path))
    b1.close()
    # Re-open and re-run init to verify idempotency
    b2 = SQLiteBackend(str(db_path))
    try:
        tenants = b2.select("tenants")
        assert len(tenants) == 1
        assert tenants[0]["slug"] == "default"
        assert tenants[0]["login_bg_mode"] == "default"
        assert tenants[0]["unit_price_paise"] == 10000
        assert tenants[0]["gst_rate_bps"] == 1800
    finally:
        b2.close()


def test_legacy_single_tenant_sqlite_migration(tmp_path: Path):
    db_path = tmp_path / "legacy.sqlite3"
    conn = sqlite3.connect(str(db_path))
    cur = conn.cursor()
    cur.executescript("""
        CREATE TABLE faculty_users (
            email TEXT PRIMARY KEY,
            password_hash TEXT NOT NULL,
            full_name TEXT NOT NULL,
            role TEXT NOT NULL
        );
        INSERT INTO faculty_users VALUES ('oldadmin@col.edu', 'h1', 'Old Admin', 'SUPER_ADMIN');
        INSERT INTO faculty_users VALUES ('olddean@col.edu', 'h2', 'Old Dean', 'DEAN');
        CREATE TABLE academic_subjects (
            id TEXT PRIMARY KEY,
            subject_code TEXT UNIQUE NOT NULL,
            subject_name TEXT NOT NULL
        );
        INSERT INTO academic_subjects VALUES ('sub1', 'CS101', 'Intro CS');
        CREATE TABLE academic_students (
            id TEXT PRIMARY KEY,
            roll_number TEXT UNIQUE NOT NULL,
            full_name TEXT NOT NULL,
            year TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            password_plain TEXT NOT NULL DEFAULT 'secret123'
        );
        INSERT INTO academic_students VALUES ('st1', 'R001', 'Alice', '1st Year', 'ph', 'secret123');
        CREATE TABLE exam_slots (
            id TEXT PRIMARY KEY,
            exam_lab_id TEXT UNIQUE NOT NULL,
            exam_title TEXT NOT NULL,
            entry_password TEXT NOT NULL,
            viva_password TEXT NOT NULL,
            finish_password TEXT NOT NULL
        );
        INSERT INTO exam_slots VALUES ('sl1', 'LAB1', 'Midterm', 'e', 'v', 'f');
        CREATE TABLE system_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL);
        INSERT INTO system_settings VALUES ('institution_name', 'Legacy College', '2026-01-01');
        INSERT INTO system_settings VALUES ('academic_years', '["FY","SY"]', '2026-01-01');
        INSERT INTO system_settings VALUES ('faculty_avatar:oldadmin@col.edu', 'data:image/png;base64,AA==', '2026-01-01');
    """)
    conn.commit()
    conn.close()

    backend = SQLiteBackend(str(db_path))
    try:
        t = backend.select("tenants", {"slug": "default"})[0]
        assert t["display_name"] == "Legacy College"
        assert t["login_bg_mode"] == "default"

        facs = {f["email"]: f for f in backend.select("faculty_users")}
        assert facs["oldadmin@col.edu"]["role"] == "ADMIN"
        assert facs["oldadmin@col.edu"]["tenant_id"] == t["id"]
        assert facs["olddean@col.edu"]["role"] == "EXAM_DEPT"
        assert facs["olddean@col.edu"]["can_publish_transcripts"] is True

        # Ensure password_plain is gone
        cols = [r["name"] for r in backend.conn.execute("PRAGMA table_info(academic_students)").fetchall()]
        assert "password_plain" not in cols
        assert "is_active" in cols

        # Ensure settings migrated
        ts = {r["key"]: r["value"] for r in backend.select("tenant_settings", {"tenant_id": t["id"]})}
        assert ts["academic_years"] == '["FY","SY"]'
        assert "faculty_avatar:oldadmin@col.edu" in ts

        # Multi-tenant collision checks
        backend.insert("tenants", {"id": "t-b", "slug": "collegeb", "display_name": "College B"})
        backend.insert("academic_subjects", {"id": "sub2", "tenant_id": "t-b", "subject_code": "CS101", "subject_name": "Intro CS B"})
        backend.insert("academic_students", {"id": "st2", "tenant_id": "t-b", "roll_number": "R001", "full_name": "Bob", "year": "1st Year", "password_hash": "ph2"})
        backend.insert("exam_slots", {"id": "sl2", "tenant_id": "t-b", "exam_lab_id": "LAB1", "exam_title": "Midterm B", "entry_password": "e", "viva_password": "v", "finish_password": "f"})
        backend.insert("faculty_users", {"id": "fac-b", "tenant_id": "t-b", "email": "oldadmin@col.edu", "password_hash": "h", "full_name": "Admin B", "role": "ADMIN"})

        # Platform SUPER_ADMIN uniqueness
        backend.insert("faculty_users", {"id": "sa-1", "tenant_id": None, "email": "founder@saas.test", "password_hash": "h", "full_name": "Founder", "role": "SUPER_ADMIN"})
        with pytest.raises(database.ConflictError):
            backend.insert("faculty_users", {"id": "sa-2", "tenant_id": None, "email": "FOUNDER@saas.test", "password_hash": "h", "full_name": "Dup", "role": "SUPER_ADMIN"})
    finally:
        backend.close()


def test_billing_ledger_immutability_and_uniqueness(tmp_path: Path):
    b = SQLiteBackend(str(tmp_path / "billing.sqlite3"))
    try:
        tid = b.select("tenants", {"slug": "default"})[0]["id"]
        b.insert("semester_billing_ledger", {
            "id": "bill-1", "tenant_id": tid, "semester_code": "2026-ODD",
            "student_id": "st-1", "roll_number_snapshot": "R001", "first_slot_id": "sl-1",
            "unit_price_paise": 10000, "gst_rate_bps": 1800,
        })
        with pytest.raises(database.ConflictError):
            b.insert("semester_billing_ledger", {
                "id": "bill-2", "tenant_id": tid, "semester_code": "2026-ODD",
                "student_id": "st-1", "roll_number_snapshot": "R001", "first_slot_id": "sl-2",
            })
        with pytest.raises(database.DatabaseError):
            b.update("semester_billing_ledger", {"unit_price_paise": 0}, {"id": "bill-1"})
        with pytest.raises(database.DatabaseError):
            b.delete("semester_billing_ledger", {"id": "bill-1"})
    finally:
        b.close()


def test_supabase_known_columns_and_tenant_guard():
    known = SupabaseBackend.SUPABASE_KNOWN_TABLE_COLUMNS
    assert {"id", "slug", "login_bg_mode", "login_bg_url", "login_bg_color", "favicon_url", "theme_colors", "unit_price_paise", "gst_rate_bps", "seat_quota", "is_sandbox"}.issubset(known["tenants"])
    assert {"tenant_id", "semester_code", "is_test", "is_archived", "archived_at"}.issubset(known["exam_slots"])
    assert {"tenant_id", "student_id"}.issubset(known["candidates"])
    assert {"tenant_id", "is_active", "archived_at", "last_login_ip", "login_count"}.issubset(known["academic_students"])
    assert "password_plain" not in known["academic_students"]
    assert {"tenant_id", "support_view_tenant_id", "impersonating_tenant_id"}.issubset(known["audit_log"])

    with pytest.raises(ValueError):
        require_tenant_scope("exam_slots", {"status": "LAUNCHED"})
    require_tenant_scope("exam_slots", {"tenant_id": "tenant-default", "status": "LAUNCHED"})
    require_tenant_scope("exam_slots", {"status": "LAUNCHED"}, platform_global=True)
