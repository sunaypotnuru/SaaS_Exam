"""
Comprehensive tests for Institutional Onboarding Profile, Granular Module Entitlements,
Quotas, Contract Expiry, Privacy Guarantees, and Threaded SEAT_PACK Race Safety.
"""

from __future__ import annotations

import concurrent.futures
import datetime as dt
import os
import uuid

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("PLATFORM_ADMIN_EMAIL", "founder@examproctor.test")
os.environ.setdefault("PLATFORM_ADMIN_PASSWORD", "FounderStrong#2026")
os.environ.setdefault("REQUIRE_AGENT_DEFAULT", "false")

import config  # noqa: E402
import main  # noqa: E402
from database import repo  # noqa: E402
from entitlements import (  # noqa: E402
    ENTITLEMENT_CATALOG,
    ENTITLEMENT_PRESETS,
    validate_entitlements_patch,
    validate_profile_patch,
)
from exam_service import ServiceError, service  # noqa: E402
from tenant_context import reset_request_context, set_request_context  # noqa: E402

H_PLAT = {"host": "admin.127.0.0.1.sslip.io"}


def _plat_headers(client: TestClient):
    r = client.post(
        "/api/faculty/login",
        headers=H_PLAT,
        json={"email": config.PLATFORM_ADMIN_EMAIL, "password": config.PLATFORM_ADMIN_PASSWORD},
    )
    assert r.status_code == 200, r.text
    return {**H_PLAT, "Authorization": f"Bearer {r.json()['token']}"}


def _mk_college(client: TestClient, ph: dict, extra: dict | None = None):
    slug = f"ent-{uuid.uuid4().hex[:6]}"
    payload = {
        "slug": slug,
        "display_name": f"College {slug.upper()}",
        "short_name": slug[:6].upper(),
        "active_semester_code": "2026-ODD",
        **(extra or {}),
    }
    r = client.post("/api/platform/tenants", headers=ph, json=payload)
    assert r.status_code == 200, r.text
    t = r.json()["tenant"]
    host = {"host": f"{slug}.127.0.0.1.sslip.io"}
    ar = client.post(
        f"/api/platform/tenants/{t['id']}/admins",
        headers=ph,
        json={"email": f"admin@{slug}.edu", "full_name": "College Admin", "password": "CollegeAdmin#2026"},
    )
    assert ar.status_code == 200, ar.text
    lr = client.post(
        "/api/faculty/login",
        headers=host,
        json={"email": f"admin@{slug}.edu", "password": "CollegeAdmin#2026"},
    )
    assert lr.status_code == 200, lr.text
    ah = {**host, "Authorization": f"Bearer {lr.json()['token']}"}
    return t, host, ah


def test_profile_validation_rules():
    # Valid full Indian institutional profile
    clean = validate_profile_patch(
        {
            "legal_name": "ABC Educational Trust",
            "institution_type": "AUTONOMOUS_COLLEGE",
            "state_code": "27",
            "postal_code": "400001",
            "country": "India",
            "gstin": "27ABCDE1234F1Z0",
            "pan": "ABCDE1234F",
            "tan": "ABCD12345E",
            "primary_contact_email": "dean@abc.edu.in",
            "primary_contact_phone": "+91 9876543210",
            "website_url": "https://abc.edu.in",
            "contract_start_date": "2026-01-01",
            "contract_end_date": "2026-12-31",
            "max_students": 500,
        }
    )
    assert clean["gstin"] == "27ABCDE1234F1Z0"
    assert clean["pan"] == "ABCDE1234F"

    # Reject bad GSTIN, invalid state code, PAN mismatch, bad TAN, bad PIN, bad URL, bad dates
    for bad in [
        {"gstin": "INVALIDGSTIN"},
        {"gstin": "98ABCDE1234F1Z5"},  # 98 not valid GST state code
        {"gstin": "27ABCDE1234F1Z5"},  # bad mod-36 check digit (expected 0)
        {"gstin": "27ABCDE1234F1Z0", "pan": "ZZZZZ9999Z"},
        {"gstin": "27ABCDE1234F1Z0", "state_code": "29"},
        {"tan": "1234ABCDE1"},
        {"postal_code": "000123", "country": "India"},
        {"website_url": "javascript:alert(1)"},
        {"primary_contact_email": "not-an-email"},
        {"contract_start_date": "2026-12-31", "contract_end_date": "2026-01-01"},
        {"max_students": -5},
    ]:
        with pytest.raises(ValueError):
            validate_profile_patch(bad)


def test_entitlement_validation_rejects_unknown_and_non_bool():
    with pytest.raises(ValueError):
        validate_entitlements_patch({"nonexistent_module": True})
    with pytest.raises(ValueError):
        validate_entitlements_patch({"coding_lab": "yes"})
    assert len(ENTITLEMENT_CATALOG) == 20
    assert {"mcq_only", "coding_standard", "full_suite"}.issubset(ENTITLEMENT_PRESETS.keys())


def test_onboarding_profile_persistence_and_privacy_isolation(client):
    ph = _plat_headers(client)
    t, host, ah = _mk_college(
        client,
        ph,
        extra={
            "legal_name": "Alpha Tech Society",
            "institution_type": "UNIVERSITY",
            "affiliation_body": "UGC",
            "affiliation_code": "U-0999",
            "address_line1": "100 Campus Road",
            "city": "Pune",
            "state": "Maharashtra",
            "state_code": "27",
            "postal_code": "411001",
            "gstin": "27AAECA1234F1Z6",
            "pan": "AAECA1234F",
            "tan": "PNEC12345E",
            "mou_reference": "MOU-2026-042",
            "primary_contact_name": "Dr. Rao",
            "primary_contact_email": "rao@alpha.edu",
            "primary_contact_phone": "+919800000001",
            "internal_notes": "SECRET_FOUNDER_DEAL_NOTE",
            "max_students": 100,
            "max_faculty": 10,
        },
    )

    # 1. Public branding MUST NEVER leak tax/contact/address/MOU/internal_notes
    pub = client.get("/api/public/branding", headers=host)
    assert pub.status_code == 200
    pub_j = pub.json()
    for secret_field in (
        "gstin", "pan", "tan", "mou_reference", "internal_notes",
        "primary_contact_email", "primary_contact_phone", "address_line1",
    ):
        assert secret_field not in pub_j
    assert "SECRET_FOUNDER_DEAL_NOTE" not in pub.text

    # 2. College ADMIN read-only institution endpoint exposes legal details but NEVER internal_notes
    inst = client.get("/api/faculty/institution", headers=ah)
    assert inst.status_code == 200, inst.text
    ij = inst.json()
    assert ij["legal_name"] == "Alpha Tech Society"
    assert ij["gstin"] == "27AAECA1234F1Z6"
    assert "internal_notes" not in ij
    assert "SECRET_FOUNDER_DEAL_NOTE" not in inst.text

    # 3. Platform SUPER_ADMIN sees internal_notes
    full = client.get(f"/api/platform/tenants/{t['id']}", headers=ph)
    assert full.status_code == 200
    assert full.json()["tenant"]["internal_notes"] == "SECRET_FOUNDER_DEAL_NOTE"

    # 4. Audit log captured TENANT_CREATED
    aud = client.get(f"/api/platform/audit?tenant_id={t['id']}", headers=ph).json()["audit"]
    assert any(a["action"] == "TENANT_CREATED" for a in aud)


def test_mcq_only_preset_enforces_module_disabled_across_endpoints(client):
    ph = _plat_headers(client)
    t, host, ah = _mk_college(client, ph, extra={"preset": "mcq_only"})

    # Coding slot creation MUST fail 403
    r_code = client.post(
        "/api/faculty/slots",
        headers=ah,
        json={
            "exam_lab_id": f"COD-{uuid.uuid4().hex[:5]}",
            "exam_title": "Blocked Coding Lab",
            "faculty_in_charge": "Dr. A",
            "entry_password": "enter-1234",
            "viva_password": "viva-1234",
            "finish_password": "fin-1234",
            "exam_type": "LAB",
            "duration_mins": 30,
            "num_sets": 1,
        },
    )
    assert r_code.status_code == 403, r_code.text
    assert "not enabled" in r_code.text.lower()

    # MCQ slot creation MUST succeed (allow_viva_pause auto-clamped False)
    r_mcq = client.post(
        "/api/faculty/slots",
        headers=ah,
        json={
            "exam_lab_id": f"MCQ-{uuid.uuid4().hex[:5]}",
            "exam_title": "Allowed MCQ Exam",
            "faculty_in_charge": "Dr. A",
            "entry_password": "enter-1234",
            "finish_password": "fin-1234",
            "exam_type": "MCQ",
            "duration_mins": 30,
            "num_sets": 1,
        },
    )
    assert r_mcq.status_code == 200, r_mcq.text
    sid = r_mcq.json()["slot"]["id"]

    # similarity_check, results.xlsx, export-job, export.zip MUST fail 403
    assert client.get(f"/api/faculty/slots/{sid}/similarity", headers=ah).status_code == 403
    assert client.get(f"/api/faculty/slots/{sid}/results.xlsx", headers=ah).status_code == 403
    assert client.post(f"/api/faculty/slots/{sid}/export-job", headers=ah).status_code == 403
    assert client.get(f"/api/faculty/slots/{sid}/export.zip", headers=ah).status_code == 403

    # Basic CSV export remains available
    assert client.get(f"/api/faculty/slots/{sid}/results.csv", headers=ah).status_code == 200

    # Custom login background disabled -> stripped on /api/public/branding even if staged
    client.put(
        f"/api/platform/tenants/{t['id']}/branding",
        headers=ph,
        json={"login_bg_mode": "color", "login_bg_color": "#112233"},
    )
    pub = client.get("/api/public/branding", headers=host).json()
    assert pub["login_bg_mode"] == "default"
    assert pub["login_bg_color"] == ""

    # Enabling custom_login_bg serves it immediately + records before/after audit diff
    eu = client.put(
        f"/api/platform/tenants/{t['id']}/entitlements",
        headers=ph,
        json={"entitlements": {"custom_login_bg": True}},
    )
    assert eu.status_code == 200 and eu.json()["changed_count"] == 1
    pub2 = client.get("/api/public/branding", headers=host).json()
    assert pub2["login_bg_mode"] == "color" and pub2["login_bg_color"] == "#112233"

    aud = client.get(f"/api/platform/audit?tenant_id={t['id']}", headers=ph).json()["audit"]
    ent_row = next(a for a in aud if a["action"] == "TENANT_ENTITLEMENTS_UPDATED")
    assert ent_row["details"]["changes"]["custom_login_bg"] == {"before": False, "after": True}


def test_disabled_bulk_import_audit_camera_audio_sql_viva_and_transcript(client):
    ph = _plat_headers(client)
    t, _, ah = _mk_college(
        client,
        ph,
        extra={
            "entitlements": {
                "bulk_student_import": False,
                "api_audit_viewer": False,
                "camera_proctoring": False,
                "audio_proctoring": False,
                "viva_pause": False,
                "sql_mariadb": False,
                "sql_postgres": False,
                "transcript_publishing": False,
                "custom_branding": False,
            }
        },
    )
    # bulk import blocked
    assert client.post("/api/faculty/students/bulk", headers=ah, json={"students": []}).status_code == 403
    # audit viewer blocked for college ADMIN
    assert client.get("/api/faculty/audit", headers=ah).status_code == 403
    # ...but platform SUPER_ADMIN Support View can still read it!
    sv = client.get("/api/faculty/audit", headers={**H_PLAT, "Authorization": ph["Authorization"], "X-Support-Tenant-Id": t["id"]})
    assert sv.status_code == 200

    # Explicit disabled flags on slot create MUST fail 403
    base = {
        "exam_lab_id": f"FLG-{uuid.uuid4().hex[:5]}",
        "exam_title": "Flag Test",
        "faculty_in_charge": "Dr. F",
        "entry_password": "enter-1234",
        "viva_password": "viva-1234",
        "finish_password": "fin-1234",
        "duration_mins": 30,
        "num_sets": 1,
    }
    for bad_flag in (
        {"sql_dialect": "mysql"},
        {"sql_dialect": "postgresql"},
        {"enable_camera_proctoring": True},
        {"audio_proctoring": True},
        {"allow_viva_pause": True},
    ):
        r = client.post("/api/faculty/slots", headers=ah, json={**base, "exam_lab_id": f"F-{uuid.uuid4().hex[:5]}", **bad_flag})
        assert r.status_code == 403, f"Expected 403 for {bad_flag}, got {r.status_code}: {r.text}"

    # Creating slot with SQLite (enabled) and omitted proctoring flags works cleanly
    ok_r = client.post("/api/faculty/slots", headers=ah, json={**base, "sql_dialect": "sqlite"})
    assert ok_r.status_code == 200, ok_r.text
    sid = ok_r.json()["slot"]["id"]
    assert ok_r.json()["slot"]["enable_camera_proctoring"] is False
    assert ok_r.json()["slot"]["allow_viva_pause"] is False

    # Publishing transcript blocked when transcript_publishing=False
    client.post(f"/api/faculty/slots/{sid}/candidates", headers=ah, json={"roll_number": "TR01", "full_name": "Stu"})
    assert client.post(
        f"/api/faculty/slots/{sid}/candidates/TR01/publish-transcript",
        headers=ah,
        json={"published": True},
    ).status_code == 403


def test_quotas_max_students_and_max_faculty(client):
    ph = _plat_headers(client)
    _, _, ah = _mk_college(client, ph, extra={"max_students": 2, "max_faculty": 2})

    # 1 admin already exists -> adding 1 faculty succeeds, 2nd fails 402
    assert client.post(
        "/api/faculty/users",
        headers=ah,
        json={"email": "f1@q.edu", "full_name": "F1", "password": "FacPassword#2026", "role": "FACULTY"},
    ).status_code == 200
    r_f2 = client.post(
        "/api/faculty/users",
        headers=ah,
        json={"email": "f2@q.edu", "full_name": "F2", "password": "FacPassword#2026", "role": "FACULTY"},
    )
    assert r_f2.status_code == 402, r_f2.text

    # 2 students allowed, 3rd rejected 402
    assert client.post("/api/faculty/students", headers=ah, json={"roll_number": "Q01", "full_name": "S1", "year": "1st Year"}).status_code == 200
    assert client.post("/api/faculty/students", headers=ah, json={"roll_number": "Q02", "full_name": "S2", "year": "1st Year"}).status_code == 200
    r_s3 = client.post("/api/faculty/students", headers=ah, json={"roll_number": "Q03", "full_name": "S3", "year": "1st Year"})
    assert r_s3.status_code == 402, r_s3.text


def test_contract_expiry_auto_switches_to_read_only(client):
    ph = _plat_headers(client)
    yesterday = (dt.date.today() - dt.timedelta(days=1)).isoformat()
    t, host, ah = _mk_college(
        client,
        ph,
        extra={
            "contract_start_date": "2025-01-01",
            "contract_end_date": yesterday,
            "auto_expire_to_read_only": True,
        },
    )
    # Public branding reflects effective READ_ONLY status
    pub = client.get("/api/public/branding", headers=host).json()
    assert pub["status"] == "READ_ONLY"
    assert pub["contract_expired"] is True

    # New slot creation blocked
    r_new = client.post(
        "/api/faculty/slots",
        headers=ah,
        json={
            "exam_lab_id": f"EXP-{uuid.uuid4().hex[:5]}",
            "exam_title": "Expired",
            "faculty_in_charge": "Dr. E",
            "entry_password": "enter-1234",
            "viva_password": "viva-1234",
            "finish_password": "fin-1234",
            "duration_mins": 30,
            "num_sets": 1,
        },
    )
    assert r_new.status_code == 403, r_new.text

    # Existing billing/institution views remain readable
    assert client.get("/api/faculty/billing", headers=ah).status_code == 200
    assert client.get("/api/faculty/institution", headers=ah).status_code == 200

    # Turning auto_expire_to_read_only=False restores ACTIVE
    client.patch(f"/api/platform/tenants/{t['id']}", headers=ph, json={"auto_expire_to_read_only": False})
    pub2 = client.get("/api/public/branding", headers=host).json()
    assert pub2["status"] == "ACTIVE"


def test_concurrent_seat_pack_race_strictly_caps_at_quota(client):
    ph = _plat_headers(client)
    t, _, ah = _mk_college(
        client,
        ph,
        extra={"plan_type": "SEAT_PACK", "seat_quota": 2, "active_semester_code": "2026-RACE"},
    )
    tid = t["id"]
    sr = client.post(
        "/api/faculty/slots",
        headers=ah,
        json={
            "exam_lab_id": f"RACE-{uuid.uuid4().hex[:5]}",
            "exam_title": "Concurrency Race",
            "faculty_in_charge": "Dr. Race",
            "entry_password": "enter-1234",
            "viva_password": "viva-1234",
            "finish_password": "fin-1234",
            "duration_mins": 30,
            "num_sets": 1,
            "sql_dialect": "sqlite",
        },
    )
    assert sr.status_code == 200, sr.text
    slot_id = sr.json()["slot"]["id"]
    cands = []
    for i in range(5):
        roll = f"RC{i+1:02d}"
        client.post("/api/faculty/students", headers=ah, json={"roll_number": roll, "full_name": f"Stu {i}", "year": "1st Year"})
        cr = client.post(f"/api/faculty/slots/{slot_id}/candidates", headers=ah, json={"roll_number": roll, "full_name": f"Stu {i}"})
        assert cr.status_code == 200, cr.text
        cands.append(cr.json()["candidate"])
    assert client.post(f"/api/faculty/slots/{slot_id}/launch", headers=ah).status_code == 200

    def _try_start(c_row):
        toks = set_request_context(tenant_id=tid)
        try:
            service.start_exam({"id": slot_id}, c_row)
            return 200
        except ServiceError as exc:
            return exc.status
        finally:
            reset_request_context(toks)

    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as ex:
        results = list(ex.map(_try_start, cands))

    assert results.count(200) == 2, f"Expected strictly 2 starts, got {results}"
    assert results.count(402) == 3, f"Expected strictly 3 quota blocks, got {results}"
    billed = repo.count("semester_billing_ledger", {"tenant_id": tid, "semester_code": "2026-RACE"})
    assert billed == 2
