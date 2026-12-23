"""Tests for College Admin subdomain locking, list/update admin APIs, and unique per-college branding."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

import config
from database import repo, utcnow
from security import hash_password

H_PLAT = {"host": "admin.127.0.0.1.sslip.io"}


def _plat_headers(client: TestClient) -> dict:
    # Ensure a synthetic platform SUPER_ADMIN exists for this isolated test DB
    email = "superadmin.onboard@example.test"
    pw = "SuperStrong!Test#2026"
    rows = [r for r in repo.select("faculty_users", {"email": email}, limit=5) if not r.get("tenant_id")]
    if not rows:
        repo.insert(
            "faculty_users",
            {
                "id": f"plat-{uuid.uuid4().hex[:12]}",
                "tenant_id": None,
                "email": email,
                "password_hash": hash_password(pw, validate_strength=False),
                "full_name": "Test Super Admin",
                "designation": "Platform Administrator",
                "department": "Platform Operations",
                "role": "SUPER_ADMIN",
                "can_publish_transcripts": True,
                "profile_pic_b64": "",
                "is_active": True,
                "token_version": 1,
                "created_by": "test",
                "created_at": utcnow(),
                "updated_at": utcnow(),
            },
        )
    r = client.post(
        "/api/faculty/login",
        headers=H_PLAT,
        json={"email": email, "password": pw},
    )
    assert r.status_code == 200, r.text
    return {**H_PLAT, "Authorization": f"Bearer {r.json()['token']}"}


def test_college_admin_subdomain_lock_branding_and_crud(client: TestClient, monkeypatch):
    import tenant_context

    monkeypatch.setattr(config, "BASE_DOMAIN", "127.0.0.1.sslip.io", raising=False)
    monkeypatch.setattr(config, "ALLOWED_BASE_DOMAINS", ("127.0.0.1.sslip.io",), raising=False)
    monkeypatch.setattr(tenant_context, "BASE_DOMAIN", "127.0.0.1.sslip.io", raising=False)
    monkeypatch.setattr(tenant_context, "ALLOWED_BASE_DOMAINS", ("127.0.0.1.sslip.io",), raising=False)

    sup_h = _plat_headers(client)
    sfx = uuid.uuid4().hex[:6]
    slug_a = f"alpha-{sfx}"
    slug_b = f"beta-{sfx}"
    h_a = {"host": f"{slug_a}.127.0.0.1.sslip.io"}
    h_b = {"host": f"{slug_b}.127.0.0.1.sslip.io"}

    ta = client.post("/api/platform/tenants", headers=sup_h, json={"slug": slug_a, "display_name": "Alpha College", "short_name": "ALPHA"})
    tb = client.post("/api/platform/tenants", headers=sup_h, json={"slug": slug_b, "display_name": "Beta College", "short_name": "BETA"})
    assert ta.status_code == 200, ta.text
    assert tb.status_code == 200, tb.text
    tid_a = ta.json()["tenant"]["id"]
    tid_b = tb.json()["tenant"]["id"]

    # Unique per-college themes & login backgrounds
    ba = client.put(
        f"/api/platform/tenants/{tid_a}/branding",
        headers=sup_h,
        json={
            "display_name": "Alpha College",
            "short_name": "ALPHA",
            "portal_title": "Alpha Exams",
            "theme_colors": {"primary": "#059669", "primary_dark": "#047857", "accent": "#34D399", "sidebar_bg": "#06281E"},
            "login_bg_mode": "color",
            "login_bg_color": "#06281E",
        },
    )
    bb = client.put(
        f"/api/platform/tenants/{tid_b}/branding",
        headers=sup_h,
        json={
            "display_name": "Beta College",
            "short_name": "BETA",
            "portal_title": "Beta Exams",
            "theme_colors": {"primary": "#BE123C", "primary_dark": "#9F1239", "accent": "#FB7185", "sidebar_bg": "#2A0B15"},
            "login_bg_mode": "color",
            "login_bg_color": "#2A0B15",
        },
    )
    assert ba.status_code == 200, ba.text
    assert bb.status_code == 200, bb.text

    pub_a = client.get("/api/public/branding", headers=h_a).json()
    pub_b = client.get("/api/public/branding", headers=h_b).json()
    assert pub_a["theme_colors"]["primary"] == "#059669"
    assert pub_a["theme_colors"]["sidebar_bg"] == "#06281E"
    assert pub_b["theme_colors"]["primary"] == "#BE123C"
    assert pub_b["theme_colors"]["sidebar_bg"] == "#2A0B15"
    assert pub_a["portal_title"] == "Alpha Exams"
    assert pub_b["portal_title"] == "Beta Exams"

    # Create College A Admin with a Gmail ID
    admin_email = f"alpha.{sfx}@gmail.com"
    admin_pw = "Str0ng!Alpha#2026"
    ca = client.post(
        f"/api/platform/tenants/{tid_a}/admins",
        headers=sup_h,
        json={"email": admin_email, "full_name": "Alpha Admin", "password": admin_pw},
    )
    assert ca.status_code == 200, ca.text
    admin_id = ca.json()["admin"]["id"]

    # List endpoint returns Alpha Admin cleanly without password hash
    la = client.get(f"/api/platform/tenants/{tid_a}/admins", headers=sup_h)
    assert la.status_code == 200, la.text
    assert any(a["email"] == admin_email for a in la.json()["admins"])
    assert all("password_hash" not in a for a in la.json()["admins"])

    # Gmail ID WORKS on Alpha subdomain
    login_a = client.post("/api/faculty/login", headers=h_a, json={"email": admin_email, "password": admin_pw})
    assert login_a.status_code == 200, login_a.text
    tok_a = login_a.json()["token"]

    # Same Gmail ID is REJECTED on Beta subdomain AND on admin platform domain
    assert client.post("/api/faculty/login", headers=h_b, json={"email": admin_email, "password": admin_pw}).status_code == 401
    assert client.post("/api/faculty/login", headers=H_PLAT, json={"email": admin_email, "password": admin_pw}).status_code == 401

    # Token replayed on Beta or admin platform domain is REJECTED with 403
    assert client.get("/api/faculty/me", headers={**h_b, "Authorization": f"Bearer {tok_a}"}).status_code == 403
    assert client.get("/api/faculty/me", headers={**H_PLAT, "Authorization": f"Bearer {tok_a}"}).status_code == 403

    # Deactivating Alpha Admin via PATCH revokes active token immediately
    assert client.patch(f"/api/platform/tenants/{tid_a}/admins/{admin_id}", headers=sup_h, json={"is_active": False}).status_code == 200
    assert client.get("/api/faculty/me", headers={**h_a, "Authorization": f"Bearer {tok_a}"}).status_code == 401

    # Reactivating + resetting password works and old password fails
    new_pw = "NewStr0ng!Alpha#2027"
    assert client.patch(
        f"/api/platform/tenants/{tid_a}/admins/{admin_id}",
        headers=sup_h,
        json={"is_active": True, "password": new_pw},
    ).status_code == 200
    assert client.post("/api/faculty/login", headers=h_a, json={"email": admin_email, "password": admin_pw}).status_code == 401
    assert client.post("/api/faculty/login", headers=h_a, json={"email": admin_email, "password": new_pw}).status_code == 200
