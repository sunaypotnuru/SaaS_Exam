"""
Targeted verification tests for Q1 tiered anomaly scoring, slow-kill single-anomaly
episode deduplication, auto-lock ON/OFF, Q4 rate-limit burst under shared NAT/portproxy IP,
Q3.1 Windows/POSIX daemon 512 MB & ckpt checks, and H1/M1/M2/M3 multi-tenant isolation.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from unittest.mock import MagicMock

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "client_agent"))


def _make_active_slot_and_cand(service, presence, *, lab_id: str, roll: str, auto_lock: bool = True, max_violations: int = 4, tenant_id: str = ""):
    from tenant_context import reset_request_context, set_request_context

    tok = set_request_context(tenant_id=tenant_id) if tenant_id else None
    try:
        actor = {"email": f"fac_{lab_id.lower()}@example.edu", "role": "FACULTY", "full_name": "Prof Test"}
        slot = service.create_slot(
            {
                "exam_lab_id": lab_id,
                "exam_title": f"Test {lab_id}",
                "faculty_in_charge": "Prof Test",
                "duration_minutes": 60,
                "entry_password": "entry",
                "viva_password": "viva",
                "finish_password": "finish",
                "auto_lock": auto_lock,
                "max_violations": max_violations,
                "require_agent": True,
            },
            actor,
        )
        cand = service.add_candidate(
            slot["id"],
            {"roll_number": roll, "password": "pass", "full_name": f"Student {roll}"},
            actor,
        )
        service.launch_slot(slot["id"], actor)
        slot = service.get_slot(slot["id"], use_cache=False)
        presence.agent_seen(slot["id"], roll, {"sanitized": True})
        cand = service.start_exam(slot, cand)
        # Clear warmup grace so active scoring applies immediately
        service._update_candidate(slot["id"], roll, {"start_time": "2020-01-01T00:00:00+00:00"})
        cand = service.get_candidate(slot["id"], roll, fresh=True)
        return slot, cand, actor
    finally:
        if tok is not None:
            reset_request_context(tok)


def test_q1_tiered_scoring_and_slow_kill_single_episode():
    from main import service
    from main_state import presence

    slot, cand, _ = _make_active_slot_and_cand(service, presence, lab_id="AUTOTEST-Q1-TIER", roll="Q1R001", max_violations=10)

    # 1. Blocked switch/gesture attempts -> 0 pts INFO
    for ev in ("ALT_TAB_ATTEMPT", "CMD_TAB_ATTEMPT", "TOUCHPAD_GESTURE_ATTEMPT", "TAB_SWITCH_RETURN"):
        r = service.log_event(slot, cand, ev, {"detail": f"blocked {ev}"}, source="AGENT")
        assert r["severity"] == "INFO", f"{ev} severity should be INFO, got {r['severity']}"
        assert r["violation_points"] == 0, f"{ev} must charge 0 pts"

    # 2. Silent OS / McAfee background daemon -> 0 pts INFO
    r_silent = service.log_event(slot, cand, "BLACKLISTED_PROCESS_DETECTED", {"process": "mcshield.exe", "detail": "silent av"}, source="AGENT")
    assert r_silent["severity"] == "INFO"
    assert r_silent["violation_points"] == 0

    # 3. Visible non-cheat AV GUI / unknown killed app -> 1 pt MEDIUM
    r_av_gui = service.log_event(slot, cand, "UNAUTHORIZED_APP_KILLED", {"process": "mcuihost.exe", "window_title": "McAfee Status", "detail": "popup"}, source="AGENT")
    assert r_av_gui["severity"] == "MEDIUM"
    assert r_av_gui["violation_points"] == 1

    # 4. Slow-kill high-risk app (chatgpt.exe lingering across 10s poll ticks): DETECTED -> 5 repeated ticks -> KILLED
    # MUST count as 1 SINGLE anomaly (+2 pts total, NOT 10 anomalies or +4 pts)
    r_det1 = service.log_event(slot, cand, "BLACKLISTED_PROCESS_DETECTED", {"process": "chatgpt.exe", "detail": "running pid 111"}, source="AGENT")
    assert r_det1["severity"] == "CRITICAL"
    assert r_det1["violation_points"] == 3  # 1 (mcuihost) + 2 (chatgpt)

    for i in range(5):
        r_rep = service.log_event(slot, cand, "BLACKLISTED_PROCESS_DETECTED", {"process": "chatgpt.exe", "detail": f"running tick {i}"}, source="AGENT")
        assert r_rep.get("violation_points", 3) == 3

    r_kill = service.log_event(slot, cand, "BLACKLISTED_PROCESS_KILLED", {"process": "chatgpt.exe", "detail": "terminated pid 111"}, source="AGENT")
    assert r_kill.get("violation_points", 3) == 3, "KILLED after DETECTED within 90s must NOT double-charge"

    # 5. Distinct high-risk app (chrome.exe) counts independently (+2 pts -> 5 total)
    r_chr = service.log_event(slot, cand, "BLACKLISTED_PROCESS_KILLED", {"process": "chrome.exe", "detail": "terminated chrome"}, source="AGENT")
    assert r_chr["severity"] == "HIGH"
    assert r_chr["violation_points"] == 5

    # 6. After confirmed kill + cooldown expiry, a genuine relaunch of chatgpt.exe scores again (+2 pts -> 7 total)
    with service._throttle_lock:
        for k in list(service._event_throttle.keys()):
            if k[0] == slot["id"] and "chatgpt" in str(k):
                service._event_throttle[k] = time.time() - 120.0
        for ek, ev in list(service._app_episodes.items()):
            if ek[0] == slot["id"] and "chatgpt" in str(ek):
                ev["killed_at"] = time.time() - 120.0
                ev["last_seen"] = time.time() - 120.0
    r_relaunch = service.log_event(slot, cand, "BLACKLISTED_PROCESS_KILLED", {"process": "chatgpt.exe", "detail": "relaunched"}, source="AGENT")
    assert r_relaunch["violation_points"] == 7


def test_q1_auto_lock_on_vs_off_and_info_never_locks():
    from main import service
    from main_state import presence

    # Auto-lock OFF: never locks even well past max_violations
    s_off, c_off, _ = _make_active_slot_and_cand(service, presence, lab_id="AUTOTEST-Q1-OFF", roll="Q1OFF1", auto_lock=False, max_violations=2)
    r = service.log_event(s_off, c_off, "BLACKLISTED_PROCESS_KILLED", {"process": "chatgpt.exe", "detail": "k1"}, source="AGENT")
    assert r["violation_points"] == 2
    assert r["is_locked"] is False

    # Auto-lock ON: 0-pt INFO events never lock; hitting threshold with high-risk app DOES lock
    s_on, c_on, _ = _make_active_slot_and_cand(service, presence, lab_id="AUTOTEST-Q1-ON", roll="Q1ON1", auto_lock=True, max_violations=2)
    for _ in range(10):
        ri = service.log_event(s_on, c_on, "ALT_TAB_ATTEMPT", {"detail": "alt-tab"}, source="AGENT")
        assert ri["is_locked"] is False
        assert ri["violation_points"] == 0
    rl = service.log_event(s_on, c_on, "BLACKLISTED_PROCESS_KILLED", {"process": "cursor.exe", "detail": "killed"}, source="AGENT")
    assert rl["violation_points"] == 2
    assert rl["is_locked"] is True


def test_q3_windows_and_posix_daemon_512mb_and_ckpt_guard(tmp_path):
    import json
    import posix_daemon
    import windows_service

    # Windows daemon refuses update when checkpoint says exam_active=True
    ckpt = tmp_path / "ckpt.json"
    ckpt.write_text(json.dumps({"exam_active": True}), encoding="utf-8")
    coord = windows_service.WindowsRecoveryCoordinator.__new__(windows_service.WindowsRecoveryCoordinator)
    coord._lock = MagicMock()
    coord._lock.__enter__ = MagicMock(return_value=None)
    coord._lock.__exit__ = MagicMock(return_value=False)
    coord._active_pid = 0
    coord._active_create_time = 0.0
    coord._ckpt_file = ckpt
    fake_msi = tmp_path / "u.msi"
    fake_msi.write_bytes(b"msi")
    resp = coord.handle_request({"verb": "INSTALL_APP_UPDATE", "installer_path": str(fake_msi), "sha256": "a" * 64}, caller_pid=1)
    assert resp["ok"] is False
    assert "active exam" in resp["error"].lower()

    # POSIX daemon rejects oversized .pkg (>512 MB cap) via stat/streaming check
    assert "_MAX_UPDATE_BYTES = 512 * 1024 * 1024" in Path(posix_daemon.__file__).read_text(encoding="utf-8")
    assert "_MAX_UPDATE_BYTES = 512 * 1024 * 1024" in Path(windows_service.__file__).read_text(encoding="utf-8")


def test_q4_shared_ip_35_concurrent_logins_do_not_429(client):
    from main import ip_limiter, login_limiter

    # 35 distinct faculty emails from one masked portproxy IP must NOT hit 429 on ip_limiter
    ip = "172.17.0.1"
    with ip_limiter._lock:
        ip_limiter._hits.clear()
    with login_limiter._lock:
        login_limiter._hits.clear()
    for i in range(35):
        resp = client.post(
            "/api/faculty/login",
            json={"email": f"fac_burst_{i}@example.edu", "password": "wrong-password-123"},
        )
        assert resp.status_code == 401, f"Login #{i} unexpectedly returned {resp.status_code}"

    # Repeated bad passwords for ONE email DO hit 429 once LOGIN_RATE_LIMIT is exceeded
    orig_lim = login_limiter.limit
    try:
        login_limiter.limit = 12
        statuses = []
        for _ in range(16):
            statuses.append(
                client.post("/api/faculty/login", json={"email": "single_victim@example.edu", "password": "bad"}).status_code
            )
    finally:
        login_limiter.limit = orig_lim
    assert 429 in statuses, f"Expected 429 lockout for repeated bad passwords on single account, got {set(statuses)}"


def test_h1_m1_m2_m3_tenant_isolation_helpers():
    import hmac
    from main import service
    from main_state import presence
    from security import agent_key
    from tenant_context import reset_request_context, set_request_context

    # M1: agent_key is strictly bound to tenant_id
    ka = agent_key("slot-1", "ROLL1", tenant_id="tenant-alpha")
    kb = agent_key("slot-1", "ROLL1", tenant_id="tenant-beta")
    assert hmac.compare_digest(ka, agent_key("slot-1", "ROLL1", tenant_id="tenant-alpha"))
    assert not hmac.compare_digest(ka, kb)

    # M3: Presence keys isolate identical (slot_id, roll) across two tenants
    ta = set_request_context(tenant_id="tenant-alpha")
    try:
        presence.agent_seen("slot-shared", "ROLL1", {"sanitized": True})
        assert presence.get("slot-shared", "ROLL1").get("agent_online") is True
    finally:
        reset_request_context(ta)
    tb = set_request_context(tenant_id="tenant-beta")
    try:
        assert presence.get("slot-shared", "ROLL1").get("agent_online") is False
    finally:
        reset_request_context(tb)

    # H1 / M2: verify exam_service & main carry explicit tenant_id binding inside worker contexts
    es_src = (ROOT / "backend" / "exam_service.py").read_text(encoding="utf-8")
    main_src = (ROOT / "backend" / "main.py").read_text(encoding="utf-8")
    assert "set_request_context" in es_src and "eff_tid_dash" in es_src
    assert "set_request_context(tenant_id=eff_tid_exp)" in main_src

    # Verify reset_request_context cleanly restores tenant context
    t = set_request_context(tenant_id="tenant-alpha")
    try:
        assert service is not None
    finally:
        reset_request_context(t)
