import asyncio
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import config
import main
import turnstile
from exam_service import service


def test_disabled_api_docs_return_404_not_spa():
    for path in ("docs", "redoc", "openapi.json", "docs/sub", "redoc/sub"):
        with pytest.raises(HTTPException) as exc:
            main.spa(path)
        assert exc.value.status_code == 404, f"{path} returned {exc.value.status_code}"


def test_ws_faculty_rejects_missing_or_cross_tenant_slot_for_admin():
    client = TestClient(main.app)
    fake_user = {
        "id": "fac-p8",
        "tenant_id": "tenant-p8-a",
        "email": "admin@p8edge.local",
        "full_name": "Admin A",
        "role": "ADMIN",
        "department": "CSE",
        "is_active": True,
        "token_version": 1,
    }
    with (
        patch.object(main, "_resolve_faculty", return_value=fake_user),
        patch.object(main, "_is_ws_origin_allowed", return_value=True),
        patch.object(main, "_ws_bind_tenant", return_value=(True, None, "")),
        patch.object(main, "reset_request_context", lambda _t: None),
        patch.object(service, "get_slot", return_value=None),
    ):
        with client.websocket_connect("/ws/faculty?token=dummy&slot_id=slot-other-tenant") as ws:
            msg = ws.receive_json()
            assert msg.get("event") == "auth_error"


def test_turnstile_exact_subdomain_hostname_match():
    async def _run():
        with (
            patch.object(config, "TURNSTILE_ENABLED", True),
            patch.object(config, "TURNSTILE_SITE_KEY", "site"),
            patch.object(config, "TURNSTILE_SECRET_KEY", "secret"),
        ):
            cases = [
                ("univ1.examtest.local", "univ1.examtest.local", True),
                ("univ1.examtest.local", "univ2.examtest.local", False),
                ("univ1.examtest.local", "examtest.local", False),
            ]
            for req_host, cf_host, expected in cases:
                mock_r = MagicMock()
                mock_r.status_code = 200
                mock_r.json.return_value = {"success": True, "hostname": cf_host}
                mock_c = AsyncMock()
                mock_c.__aenter__.return_value.post = AsyncMock(return_value=mock_r)
                with patch.object(httpx, "AsyncClient", return_value=mock_c):
                    ok, _ = await turnstile.verify_turnstile_token("tok", "1.2.3.4", req_host)
                    assert ok is expected, f"{req_host} vs {cf_host}: got {ok}"

    asyncio.run(_run())
