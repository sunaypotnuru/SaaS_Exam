import asyncio
import base64
import io
import sys
import zipfile
from pathlib import Path
from unittest.mock import patch

import pytest

REPO = Path(__file__).resolve().parents[1]
BACKEND = REPO / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import config as app_config
import entitlements
import events
import evidence_packager
import invoice_service
import snapshot_manager as sm_mod
import tenant_context


def test_config_env_parsers_and_file_secrets(tmp_path, monkeypatch):
    sec_file = tmp_path / "my_secret"
    sec_file.write_text("  super-from-file  \n", encoding="utf-8")
    monkeypatch.delenv("TEST_P6_STR", raising=False)
    monkeypatch.setenv("TEST_P6_STR_FILE", str(sec_file))
    assert app_config.env_str("TEST_P6_STR", "fallback") == "super-from-file"

    monkeypatch.setenv("TEST_P6_INT", "42")
    assert app_config.env_int("TEST_P6_INT", 5) == 42
    monkeypatch.setenv("TEST_P6_INT", "nan")
    assert app_config.env_int("TEST_P6_INT", 5) == 5
    monkeypatch.setenv("TEST_P6_FLOAT", "3.25")
    assert app_config.env_float("TEST_P6_FLOAT", 1.0) == 3.25
    monkeypatch.setenv("TEST_P6_FLOAT", "inf")
    assert app_config.env_float("TEST_P6_FLOAT", 1.0) == 1.0
    for truthy in ("1", "true", "YES", "on"):
        monkeypatch.setenv("TEST_P6_BOOL", truthy)
        assert app_config.env_bool("TEST_P6_BOOL", False) is True
    monkeypatch.setenv("TEST_P6_BOOL", "nope")
    assert app_config.env_bool("TEST_P6_BOOL", True) is False


def test_snapshot_manager_sanitize_and_lifecycle(tmp_path):
    with patch.object(sm_mod, "DATA_DIR", tmp_path):
        mgr = sm_mod.SnapshotManager()
        for bad in ("", "..", "a/b", "a\\b", "CON", "NUL.txt", "a\x00b"):
            with pytest.raises(ValueError):
                mgr._sanitize_component(bad)
        r1 = mgr.save_snapshot("slot-1", "roll01", b"\xff\xd8\xff\xe0FIRST", timestamp="100", tenant_id="t1")
        assert r1["saved"] is True
        assert r1["first_snapshot_created"] is True
        assert r1["first_snapshot_exists"] is True
        r2 = mgr.save_snapshot("slot-1", "roll01", b"\xff\xd8\xff\xe0SECOND", timestamp="200", tenant_id="t1")
        assert r2["saved"] is True
        assert r2.get("first_snapshot_created") is not True
        assert r2["first_snapshot_exists"] is True
        first_p = mgr.get_first_snapshot_path("slot-1", "roll01", create=False, tenant_id="t1")
        assert first_p.exists() and first_p.read_bytes().endswith(b"FIRST")
        with pytest.raises(ValueError):
            mgr._safe_slot_dir("../escape", tenant_id="t1")


def test_evidence_packager_edge_cases():
    assert evidence_packager.detect_language("a.py") == "Python"
    assert evidence_packager.detect_language("a.sql") == "SQL"
    assert evidence_packager.detect_language("a.unknownext") == "Generic Source"
    files = [
        {"file_path": "main.py", "file_content": "print(1)\n"},
        {"file_path": "dir/", "is_directory": True},
        {"file_path": "../evil.py", "file_content": "bad"},
        {"file_path": "x.exe", "file_content": "bin"},
        {"file_path": ".hidden", "file_content": "secret"},
        {"file_path": "img.png", "file_content": "data:image/png;base64," + base64.b64encode(b"PNG").decode()},
        {"file_path": "raw.bin2", "file_content": "__BASE64__:" + base64.b64encode(b"ABC").decode()},
        {"file_path": "empty.txt", "file_content": None},
    ]
    pkg = evidence_packager.package_draft_files(files, {"roll_number": "R1"}, secret_key="unit-key")
    assert pkg["hmac_signature"] and pkg["layer2_zip_b64"]
    zbytes = base64.b64decode(pkg["layer2_zip_b64"])
    with zipfile.ZipFile(io.BytesIO(zbytes), "r") as zf:
        names = set(zf.namelist())
    assert "main.py" in names
    assert "img.png" in names
    assert "raw.bin2" in names
    assert "../evil.py" not in names
    assert "x.exe" not in names
    assert ".hidden" not in names


def test_event_hub_subscribe_dispatch_and_backpressure():
    async def _run():
        hub = events.EventHub()
        hub._redis_url = ""
        loop = asyncio.get_running_loop()
        hub.bind_loop(loop)
        fsub = hub.subscribe_faculty(slot_id="s1", tenant_id="t1")
        ssub = hub.subscribe_student("s1", "r1")
        hub._do_publish_faculty({"type": "ping", "slot_id": "s1", "tenant_id": "t1"})
        hub._do_send_student("s1", "R1", {"type": "cmd"})
        hub._do_broadcast_slot("s1", {"type": "notice"})
        assert fsub.queue.get_nowait()["type"] == "ping"
        assert ssub.queue.get_nowait()["type"] == "cmd"
        assert ssub.queue.get_nowait()["type"] == "notice"
        hub.unsubscribe_faculty(fsub)
        hub.unsubscribe_student("s1", "r1", ssub)
        assert hub._k(" s1 ", "r1") == ("s1", "R1")

    asyncio.run(_run())


def test_entitlements_and_tenant_context_helpers():
    parsed = entitlements.parse_entitlements('{"web_preview": false}', default_if_empty=False)
    assert parsed["web_preview"] is False
    assert entitlements.effective_tenant_status({"status": "SUSPENDED"}) == "SUSPENDED"
    assert entitlements.effective_tenant_status({"status": "ACTIVE"}) == "ACTIVE"
    assert tenant_context.validate_safe_image_url("", "logo_url", 1024) == ""
    with pytest.raises(ValueError):
        tenant_context.validate_safe_image_url("javascript:alert(1)", "logo_url", 1024)
    with pytest.raises(ValueError):
        tenant_context.validate_safe_image_url("data:image/svg+xml;base64,PHN2Zz4=", "logo_url", 1024)
    assert tenant_context.validate_safe_image_url("https://example.org/logo.png", "logo_url", 1024).startswith("https://")
    assert tenant_context.validate_hex_color("#2563eb", "primary") == "#2563EB"
    with pytest.raises(ValueError):
        tenant_context.validate_hex_color("not-a-color", "primary")


def test_invoice_service_edge_validators():
    assert invoice_service.indian_amount_in_words(0) == "Zero Rupees Only"
    assert "Paise" in invoice_service.indian_amount_in_words(12550)
    assert "Crore" in invoice_service.indian_amount_in_words(1_00_00_000_00)
    with pytest.raises(ValueError):
        invoice_service._validate_iso_date("2026-02-30", allow_empty=False, field="due_date")
    assert invoice_service._validate_iso_date("2026-12-24", allow_empty=False, field="due_date") == "2026-12-24"
    assert invoice_service.validate_ifsc("hdfc0001234") == "HDFC0001234"
    with pytest.raises(ValueError):
        invoice_service.validate_ifsc("BADIFSC")
