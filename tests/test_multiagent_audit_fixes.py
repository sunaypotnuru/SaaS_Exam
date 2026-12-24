"""Regression tests covering fixes from the 4-agent deep security & correctness audit."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "client_agent"))


def test_tab_switch_return_zero_points():
    import exam_service as es

    sev, pts, _ = es.EVENT_RULES["TAB_SWITCH_RETURN"]
    assert sev == "INFO" and pts == 0, f"Expected INFO/0, got {sev}/{pts}"


def test_trusted_proxy_strict_no_rfc1918_fallback(monkeypatch):
    import main as m

    monkeypatch.setattr(m, "TRUSTED_PROXY_IPS", ["127.0.0.1", "::1"])
    monkeypatch.delenv("TRUSTED_PROXY_IPS", raising=False)
    assert m._is_trusted_proxy("127.0.0.1") is True
    assert m._is_trusted_proxy("::1") is True
    assert m._is_trusted_proxy("10.0.11.99") is False
    assert m._is_trusted_proxy("192.168.1.50") is False


def test_cors_and_ws_reject_public_sslip_and_bad_octets():
    import re
    import main as m

    assert m._WS_LAN_ORIGIN_RE.match("http://uai.10.0.11.155.sslip.io")
    assert m._WS_LAN_ORIGIN_RE.match("http://admin.10.0.11.155.sslip.io")
    assert not m._WS_LAN_ORIGIN_RE.match("http://evil.8.8.8.8.sslip.io")
    assert not m._WS_LAN_ORIGIN_RE.match("http://evil.999.999.999.999.sslip.io")
    assert not m._WS_LAN_ORIGIN_RE.match("http://attacker.local")


def test_gpu_ml_framework_detection_catches_chained_and_dynamic():
    import polyglot_sandbox as ps

    assert ps._uses_gpu_ml_frameworks("python", files=[{"file_path": "a.py", "file_content": "import os; import torch\n"}])
    assert ps._uses_gpu_ml_frameworks("python", files=[{"file_path": "b.py", "file_content": "import sys, tensorflow\n"}])
    assert ps._uses_gpu_ml_frameworks("python", files=[{"file_path": "c.py", "file_content": "m = importlib.import_module('torch')\n"}])
    assert not ps._uses_gpu_ml_frameworks("python", files=[{"file_path": "d.py", "file_content": "print(sum([1,2,3]))\n"}])


def test_fallback_keys_tenant_scoped():
    from database import SupabaseBackend

    ka = SupabaseBackend._fallback_keys("academic_students", {"tenant_id": "t-a", "roll_number": "CS01", "email": "s@x.edu"})
    kb = SupabaseBackend._fallback_keys("academic_students", {"tenant_id": "t-b", "roll_number": "CS01", "email": "s@x.edu"})
    assert set(ka).isdisjoint(set(kb)), f"Cross-tenant key collision: {set(ka) & set(kb)}"


def test_logging_setup_scrubs_bypass_env_vars():
    import logging_setup as ls

    for var in ("EXAMPROCTOR_ALLOW_ANY_SERVER", "EXAMPROCTOR_ALLOW_UNSIGNED_DEV", "EXAMPROCTOR_DEV_NO_DAEMON"):
        assert var in ls._SCRUB_ENV_VARS


def test_windows_installer_no_global_qtwebengine_kill():
    for fn in ("Product.wxs", "FacultyProduct.wxs"):
        txt = (ROOT / "installer" / "windows" / fn).read_text(encoding="utf-8")
        assert 'Target="QtWebEngineProcess.exe"' not in txt


def test_macos_component_plists_allow_same_version_overwrite():
    for fn in ("component-student.plist", "component-faculty.plist"):
        txt = (ROOT / "installer" / "macos" / fn).read_text(encoding="utf-8")
        assert "<key>BundleIsVersionChecked</key>\n    <false/>" in txt or "<key>BundleIsVersionChecked</key>\r\n    <false/>" in txt


def test_platform_health_reports_migration_003():
    txt = (ROOT / "backend" / "platform_api.py").read_text(encoding="utf-8")
    assert '"migration_version": "008"' in txt


def test_student_portal_cross_tenant_bola_guard_present():
    txt = (ROOT / "backend" / "exam_service.py").read_text(encoding="utf-8")
    assert txt.count('slot.get("tenant_id") != effective_tenant_id()') >= 3


def test_updater_refuses_unsafe_filename():
    import app_main

    try:
        app_main.download_and_apply_update(
            "http://127.0.0.1:8473",
            {
                "download_url": "/api/kiosk/installer/macos",
                "filename": 'evil";id;".pkg',
                "sha256": "a" * 64,
            },
            app_role="student",
        )
        raise AssertionError("Expected ValueError for unsafe filename")
    except ValueError as exc:
        assert "unsafe" in str(exc).lower()


def test_sql_engines_callers_pass_tenant_id():
    svc = (ROOT / "backend" / "exam_service.py").read_text(encoding="utf-8")
    main = (ROOT / "backend" / "main.py").read_text(encoding="utf-8")
    assert 'sql_engines.program_env, dialect, slot["id"], cand["roll_number"], slot_tid' in svc
    assert 'sql_engines.context(\n                dialect, slot["id"], cand["roll_number"], wdir, tenant_id=slot_tid' in svc
    assert 'tenant_id=str(fresh_slot.get("tenant_id") or "")' in main
    # Ensure cand_run_code keeps _program_env inside try/finally releasing tenant run
    idx = main.index("def cand_run_code(")
    chunk = main[idx : idx + 2000]
    assert chunk.index("try:") < chunk.index("run_in_threadpool(_program_env, slot, fac_roll)")
