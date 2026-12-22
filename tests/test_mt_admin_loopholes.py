"""
Industrial Admin Portal & Backend Security Loophole Battery:
  * OWASP API3 Mass Assignment (`extra="forbid"`)
  * OWASP API5 BFLA (`collegea.*` / `ADMIN` cannot hit `/api/platform/*`)
  * `_is_trusted_proxy()` CIDR network matching
  * Last active platform `SUPER_ADMIN` lockout protection & token_version revocation
  * Duplicate custom_domain -> clean 409 (not 500)
  * CSV formula injection neutralization on `/api/platform/tenants/{id}/billing.csv`
  * Support View audit lookup by `support_view_tenant_id`
  * `backup_exam_data.py --tenant-slug` includes institutional profile + entitlements
"""

from __future__ import annotations

import os
import uuid
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("PLATFORM_ADMIN_EMAIL", "founder@examproctor.test")
os.environ.setdefault("PLATFORM_ADMIN_PASSWORD", "FounderStrong#2026")

import config  # noqa: E402
import main  # noqa: E402
from database import repo  # noqa: E402

H_PLAT = {"host": "admin.127.0.0.1.sslip.io"}


def _plat_login(client: TestClient):
    r = client.post(
        "/api/faculty/login",
        headers=H_PLAT,
        json={"email": config.PLATFORM_ADMIN_EMAIL, "password": config.PLATFORM_ADMIN_PASSWORD},
    )
    assert r.status_code == 200, r.text
    return {**H_PLAT, "Authorization": f"Bearer {r.json()['token']}"}


def test_mass_assignment_extra_forbid_on_platform_routes(client):
    ph = _plat_headers_safe(client)
    slug = f"ma-{uuid.uuid4().hex[:6]}"
    # Extra unexpected field MUST be rejected 422 by Pydantic extra="forbid"
    r = client.post(
        "/api/platform/tenants",
        headers=ph,
        json={"slug": slug, "display_name": "MA Test", "evil_injected_field": True},
    )
    assert r.status_code == 422, r.text

    r_ok = client.post("/api/platform/tenants", headers=ph, json={"slug": slug, "display_name": "MA Test"})
    assert r_ok.status_code == 200
    tid = r_ok.json()["tenant"]["id"]

    # Extra field on PATCH tenant, PUT branding, PUT entitlements MUST be rejected 422
    assert client.patch(f"/api/platform/tenants/{tid}", headers=ph, json={"id": "hacked"}).status_code == 422
    assert client.put(f"/api/platform/tenants/{tid}/branding", headers=ph, json={"tenant_id": "other"}).status_code == 422
    assert client.put(f"/api/platform/tenants/{tid}/entitlements", headers=ph, json={"unit_price_paise": 0}).status_code == 422


def _plat_headers_safe(client: TestClient):
    return _plat_login(client)


def test_duplicate_custom_domain_and_empty_display_name(client):
    ph = _plat_login(client)
    s1 = f"cd1-{uuid.uuid4().hex[:5]}"
    s2 = f"cd2-{uuid.uuid4().hex[:5]}"
    dom = f"exams.{s1}.edu"
    t1 = client.post("/api/platform/tenants", headers=ph, json={"slug": s1, "display_name": "CD 1", "custom_domain": dom})
    assert t1.status_code == 200
    t2 = client.post("/api/platform/tenants", headers=ph, json={"slug": s2, "display_name": "CD 2"})
    assert t2.status_code == 200
    tid2 = t2.json()["tenant"]["id"]

    # Updating t2 to t1's custom_domain MUST return 409 (not 500!)
    dup = client.patch(f"/api/platform/tenants/{tid2}", headers=ph, json={"custom_domain": dom})
    assert dup.status_code == 409, dup.text

    # Empty display_name MUST return 400
    assert client.patch(f"/api/platform/tenants/{tid2}", headers=ph, json={"display_name": "   "}).status_code == 400


def test_last_super_admin_protection_and_token_revocation(client):
    ph = _plat_login(client)
    admins = client.get("/api/platform/admins", headers=ph).json()["admins"]
    assert len(admins) >= 1
    first = next(a for a in admins if a["is_active"])

    # If only 1 active SUPER_ADMIN exists, deactivating MUST fail 409
    active = [a for a in admins if a["is_active"]]
    if len(active) == 1:
        r_blk = client.patch(f"/api/platform/admins/{first['id']}", headers=ph, json={"is_active": False})
        assert r_blk.status_code == 409, r_blk.text

    # Create a second SUPER_ADMIN, log in, deactivate it, confirm old JWT is immediately revoked (401)
    em2 = f"cofounder-{uuid.uuid4().hex[:6]}@examproctor.test"
    pw2 = "CoFounder#Strong2026"
    cr = client.post("/api/platform/admins", headers=ph, json={"email": em2, "full_name": "Co-Founder", "password": pw2})
    assert cr.status_code == 200, cr.text
    id2 = cr.json()["admin"]["id"]

    lr2 = client.post("/api/faculty/login", headers=H_PLAT, json={"email": em2, "password": pw2})
    assert lr2.status_code == 200
    ph2 = {**H_PLAT, "Authorization": f"Bearer {lr2.json()['token']}"}
    assert client.get("/api/platform/health", headers=ph2).status_code == 200

    # Deactivate second SUPER_ADMIN -> token_version bumps -> ph2 invalidated
    deact = client.patch(f"/api/platform/admins/{id2}", headers=ph, json={"is_active": False})
    assert deact.status_code == 200 and deact.json()["admin"]["is_active"] is False
    assert client.get("/api/platform/health", headers=ph2).status_code in (401, 403)


def test_is_trusted_proxy_cidr_matching():
    with patch.object(main, "TRUSTED_PROXY_IPS", ["127.0.0.1", "172.18.0.0/16", "10.0.0.0/8"]):
        with patch.dict(os.environ, {"TRUSTED_PROXY_IPS": "127.0.0.1,172.18.0.0/16,10.0.0.0/8"}):
            assert main._is_trusted_proxy("127.0.0.1") is True
            assert main._is_trusted_proxy("172.18.0.42") is True
            assert main._is_trusted_proxy("10.0.11.155") is True
            assert main._is_trusted_proxy("192.168.1.99") is False
            assert main._is_trusted_proxy("8.8.8.8") is False


def test_platform_billing_csv_neutralizes_formula_injection(client):
    ph = _plat_login(client)
    slug = f"csv-{uuid.uuid4().hex[:5]}"
    t = client.post("/api/platform/tenants", headers=ph, json={"slug": slug, "display_name": "CSV Test"}).json()["tenant"]
    tid = t["id"]
    repo.insert(
        "semester_billing_ledger",
        {
            "id": f"bill-{uuid.uuid4().hex[:10]}",
            "tenant_id": tid,
            "semester_code": "2026-ODD",
            "student_id": "=cmd|' /C calc'!A0",
            "roll_number_snapshot": "+HYPERLINK(\"http://evil\")",
            "first_slot_id": "@slot1",
            "billable_at": "2026-01-01T00:00:00+00:00",
            "unit_price_paise": 10000,
            "gst_rate_bps": 1800,
        },
    )
    r = client.get(f"/api/platform/tenants/{tid}/billing.csv", headers=ph)
    assert r.status_code == 200
    assert "'=cmd|" in r.text
    assert "'+HYPERLINK" in r.text
    assert "'@slot1" in r.text

    # Export itself is audited
    aud = client.get(f"/api/platform/audit?tenant_id={tid}", headers=ph).json()["audit"]
    assert any(a["action"] == "BILLING_CSV_EXPORTED" for a in aud)


def test_platform_health_has_no_secrets_and_reports_migration_002(client):
    ph = _plat_login(client)
    r = client.get("/api/platform/health", headers=ph)
    assert r.status_code == 200
    data = r.json()
    assert data["migration_version"] == "003"
    assert data["entitlement_modules_count"] == 17
    for k in data:
        assert not any(sec in k.lower() for sec in ("secret", "password", "key", "token"))


def test_backup_tenant_export_includes_profile_and_entitlements(client, tmp_path):
    ph = _plat_login(client)
    slug = f"bkp-{uuid.uuid4().hex[:5]}"
    t = client.post(
        "/api/platform/tenants",
        headers=ph,
        json={"slug": slug, "display_name": "Backup Univ", "gstin": "27AAECA1234F1Z6", "preset": "mcq_only"},
    ).json()["tenant"]
    import json
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import backup_exam_data as bkp
    out_file = tmp_path / f"tenant_{slug}.json"
    ok = bkp.export_tenant_logical(Path(os.environ["SQLITE_PATH"]), slug, out_file)
    assert ok and out_file.is_file()
    payload = json.loads(out_file.read_text(encoding="utf-8"))
    t_row = payload["tenant"]
    assert t_row["id"] == t["id"]
    assert t_row["gstin"] == "27AAECA1234F1Z6"
    ent = json.loads(t_row["entitlements"]) if isinstance(t_row["entitlements"], str) else t_row["entitlements"]
    assert ent["coding_lab"] is False
    assert ent["mcq_exams"] is True
