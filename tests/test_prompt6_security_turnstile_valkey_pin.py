import ast
import os
import sys
import time
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[1]
BACKEND = REPO / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import config as app_config
import main as app_main
import security
import turnstile
from database import repo


def test_all_main_pydantic_models_strict():
    tree = ast.parse((BACKEND / "main.py").read_text(encoding="utf-8"))
    models = []
    non_strict = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name != "_StrictReqModel":
            bases = [ast.unparse(b) for b in node.bases]
            if any(b in ("BaseModel", "_StrictReqModel") for b in bases):
                models.append(node.name)
                has_forbid = "_StrictReqModel" in bases or "extra='forbid'" in ast.unparse(node).replace('"', "'")
                if not has_forbid:
                    non_strict.append((node.name, bases))
    assert len(models) >= 54
    assert non_strict == [], f"Non-strict models remain: {non_strict}"


def test_download_ticket_roundtrip_and_negative_cases():
    tok = security.create_download_ticket(
        path="/api/faculty/slots/s1/results.csv",
        tenant_id="tenant-a",
        role="faculty",
        sub="prof@a.edu",
        ttl_seconds=60,
        extra={"plat": False, "tv": 1},
    )
    assert tok.startswith("dt1.")
    ok = security.verify_download_ticket(
        tok,
        expected_path="/api/faculty/slots/s1/results.csv",
        expected_tenant_id="tenant-a",
        expected_role="faculty",
    )
    assert ok is not None and ok["sub"] if "sub" in ok else ok["s"] == "prof@a.edu"
    assert security.verify_download_ticket(tok, "/api/faculty/slots/s2/results.csv", "tenant-a", "faculty") is None
    assert security.verify_download_ticket(tok, "/api/faculty/slots/s1/results.csv", "tenant-b", "faculty") is None
    assert security.verify_download_ticket(tok, "/api/faculty/slots/s1/results.csv", "tenant-a", "student") is None
    assert security.verify_download_ticket(tok + "tamper", "/api/faculty/slots/s1/results.csv", "tenant-a", "faculty") is None
    assert security.verify_download_ticket("not-a-ticket.jwt", "/api/faculty/slots/s1/results.csv", "tenant-a", "faculty") is None
    expired = security.create_download_ticket(
        path="/api/faculty/slots/s1/results.csv",
        tenant_id="tenant-a",
        role="faculty",
        sub="prof@a.edu",
        ttl_seconds=5,
    )
    with patch.object(security.time, "time", return_value=time.time() + 120):
        assert security.verify_download_ticket(expired, "/api/faculty/slots/s1/results.csv", "tenant-a", "faculty") is None


def test_raw_session_jwt_rejected_in_query_string():
    client = TestClient(app_main.app)
    raw_jwt = security.sign_token("faculty", {"email": "nobody@test.local", "tid": "tenant-default", "tv": 1}, 3600)
    r = client.get(f"/api/faculty/students/export.csv?token={raw_jwt}")
    assert r.status_code == 401
    assert "Raw session tokens" in r.json().get("detail", "")


def test_slot_pin_aesgcm_roundtrip_and_compat():
    assert security.encrypt_slot_pin("") == ""
    assert security.decrypt_slot_pin("") == ""
    assert security.decrypt_slot_pin("legacyPlain123") == "legacyPlain123"
    c1 = security.encrypt_slot_pin("ExamPin#2026")
    c2 = security.encrypt_slot_pin("ExamPin#2026")
    assert c1.startswith("enc:v1:")
    assert c2.startswith("enc:v1:")
    assert c1 != c2
    assert security.encrypt_slot_pin(c1) == c1
    assert security.decrypt_slot_pin(c1) == "ExamPin#2026"
    assert security.decrypt_slot_pin(c2) == "ExamPin#2026"
    nv = security.encrypt_slot_pin("NO_VIVA_ABCDEF")
    assert nv.startswith("enc:v1:")
    assert security.decrypt_slot_pin(nv).startswith("NO_VIVA_")


def test_turnstile_disabled_default_and_csp_toggle():
    client = TestClient(app_main.app)
    with (
        patch.object(app_config, "TURNSTILE_ENABLED", False),
        patch.object(app_config, "TURNSTILE_SITE_KEY", ""),
        patch.object(app_config, "TURNSTILE_SECRET_KEY", ""),
    ):
        assert turnstile.is_turnstile_active() is False
        rb = client.get("/api/public/branding")
        assert rb.status_code == 200
        body = rb.json()
        assert body.get("turnstile_enabled") is False
        assert body.get("turnstile_site_key") == ""
        assert "turnstile_secret_key" not in body
        rh = client.get("/")
        assert "challenges.cloudflare.com" not in rh.headers.get("content-security-policy", "")

    with (
        patch.object(app_config, "TURNSTILE_ENABLED", True),
        patch.object(app_config, "TURNSTILE_SITE_KEY", "site_test_123"),
        patch.object(app_config, "TURNSTILE_SECRET_KEY", "secret_never_leak_999"),
    ):
        assert turnstile.is_turnstile_active() is True
        rb2 = client.get("/api/public/branding")
        assert rb2.status_code == 200
        body2 = rb2.json()
        assert body2.get("turnstile_enabled") is True
        assert body2.get("turnstile_site_key") == "site_test_123"
        assert "secret_never_leak_999" not in rb2.text
        rh2 = client.get("/")
        csp = rh2.headers.get("content-security-policy", "")
        assert "https://challenges.cloudflare.com" in csp


@pytest.mark.asyncio
async def test_turnstile_verify_mocked_cases():
    with (
        patch.object(app_config, "TURNSTILE_ENABLED", False),
        patch.object(app_config, "TURNSTILE_SITE_KEY", ""),
        patch.object(app_config, "TURNSTILE_SECRET_KEY", ""),
    ):
        ok, reason = await turnstile.verify_turnstile_token("")
        assert (ok, reason) == (True, "disabled")

    with (
        patch.object(app_config, "TURNSTILE_ENABLED", True),
        patch.object(app_config, "TURNSTILE_SITE_KEY", "sk_pub"),
        patch.object(app_config, "TURNSTILE_SECRET_KEY", "sk_priv"),
        patch.object(app_config, "TURNSTILE_FAIL_OPEN", False),
    ):
        ok, reason = await turnstile.verify_turnstile_token("")
        assert (ok, reason) == (False, "missing_token")

        ok_resp = MagicMock(status_code=200)
        ok_resp.json.return_value = {"success": True, "hostname": "uai.example.org"}
        ok_client = AsyncMock()
        ok_client.__aenter__.return_value.post = AsyncMock(return_value=ok_resp)
        with patch.object(turnstile.httpx, "AsyncClient", return_value=ok_client):
            assert await turnstile.verify_turnstile_token("tok_ok", "1.2.3.4", "uai.example.org:443") == (True, "ok")
            assert await turnstile.verify_turnstile_token("tok_ok", "1.2.3.4", "other.example.org") == (False, "hostname_mismatch")

        bad_resp = MagicMock(status_code=200)
        bad_resp.json.return_value = {"success": False, "error-codes": ["invalid-input-response"]}
        bad_client = AsyncMock()
        bad_client.__aenter__.return_value.post = AsyncMock(return_value=bad_resp)
        with patch.object(turnstile.httpx, "AsyncClient", return_value=bad_client):
            assert await turnstile.verify_turnstile_token("tok_bad", "1.2.3.4", "uai.example.org") == (False, "invalid_token")

        to_client = AsyncMock()
        to_client.__aenter__.return_value.post = AsyncMock(side_effect=httpx.TimeoutException("timeout"))
        with patch.object(turnstile.httpx, "AsyncClient", return_value=to_client):
            assert await turnstile.verify_turnstile_token("tok_to", "1.2.3.4") == (False, "verify_unavailable")
            with patch.object(app_config, "TURNSTILE_FAIL_OPEN", True):
                assert await turnstile.verify_turnstile_token("tok_to", "1.2.3.4") == (True, "fail_open_error")


def test_turnstile_route_enforcement_and_native_bypass():
    client = TestClient(app_main.app)
    with (
        patch.object(app_config, "TURNSTILE_ENABLED", True),
        patch.object(app_config, "TURNSTILE_SITE_KEY", "sk_pub"),
        patch.object(app_config, "TURNSTILE_SECRET_KEY", "sk_priv"),
        patch.object(app_config, "TURNSTILE_APPLY_TO_NATIVE", False),
    ):
        rf = client.post("/api/faculty/login", json={"email": "x@y.com", "password": "pw"})
        assert rf.status_code == 403
        rp = client.post("/api/student/portal-login", json={"identifier": "R1", "password": "pw"})
        assert rp.status_code == 403
        ru = client.post("/api/unlock/verify", json={"uuid": "R1", "email": "a@b.c", "password": "pw"})
        assert ru.status_code == 403
        rs_browser = client.post(
            "/api/student/login",
            json={"exam_lab_id": "L1", "entry_password": "ep", "roll_number": "R1", "password": "pw"},
            headers={"User-Agent": "Mozilla/5.0 Chrome/131.0.0.0"},
        )
        assert rs_browser.status_code == 403
        rs_native = client.post(
            "/api/student/login",
            json={"exam_lab_id": "L1", "entry_password": "ep", "roll_number": "R1", "password": "pw"},
            headers={"User-Agent": "Mozilla/5.0 Chrome/131.0.0.0 ExamProctor/1.0.20"},
        )
        assert rs_native.status_code == 401
        with patch.object(app_config, "TURNSTILE_APPLY_TO_NATIVE", True):
            rs_native_on = client.post(
                "/api/student/login",
                json={"exam_lab_id": "L1", "entry_password": "ep", "roll_number": "R1", "password": "pw"},
                headers={"User-Agent": "Mozilla/5.0 Chrome/131.0.0.0 ExamProctor/1.0.20"},
            )
            assert rs_native_on.status_code == 403
            assert "Security verification" in rs_native_on.json().get("detail", "")


def test_slot_pin_encrypted_in_db_and_revealed_plain():
    rows = repo.select("exam_slots", {"id": "slot-default"}, limit=1)
    if rows:
        raw_entry = rows[0].get("entry_password") or ""
        assert raw_entry.startswith("enc:v1:")
        assert security.decrypt_slot_pin(raw_entry) == "exam2026"


def test_valkey_shared_rate_limiter_across_instances():
    url = os.environ.get("TEST_REDIS_URL", "").strip()
    if not url:
        pytest.skip("TEST_REDIS_URL not set")
    with patch.object(security, "REDIS_URL", url):
        l1 = security.RateLimiter(limit=3, window=30.0)
        l2 = security.RateLimiter(limit=3, window=30.0)
        assert l1._redis is not None and l2._redis is not None
        key = f"p6-shared-{time.time_ns()}"
        l1.reset(key)
        assert l1.hit(key) is True
        assert l2.hit(key) is True
        assert l1.hit(key) is True
        assert l2.hit(key) is False
        l2.reset(key)
        assert l1.hit(key) is True
        l1.reset(key)
