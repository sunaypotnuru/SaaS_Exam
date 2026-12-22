"""Pre-cutover verification tests for `develop` branch safeguards & Starter Files features."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "client_agent") not in sys.path:
    sys.path.insert(0, str(ROOT / "client_agent"))


EXAMPROCTOR_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/126.0.0.0 Safari/537.36 ExamProctor/2.0"
)


def _auth(tok: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {tok}"}


def test_trusted_server_url_drops_examproctor_in_and_allows_uai_lan(monkeypatch):
    import app_main

    monkeypatch.delenv("EXAMPROCTOR_ALLOW_ANY_SERVER", raising=False)
    monkeypatch.delenv("EXAMPROCTOR_ALLOWED_DOMAINS", raising=False)
    assert app_main.is_trusted_server_url("http://10.0.11.155:8473") is True
    assert app_main.is_trusted_server_url("http://uai.10.0.11.155.sslip.io") is True
    assert app_main.is_trusted_server_url("http://admin.10.0.11.155.sslip.io") is True
    assert app_main.is_trusted_server_url("https://localhost:8473") is True
    assert app_main.is_trusted_server_url("http://127.0.0.1:8000") is True
    # Must be rejected when not owned / not configured in EXAMPROCTOR_ALLOWED_DOMAINS
    assert app_main.is_trusted_server_url("https://college.examproctor.in") is False
    assert app_main.is_trusted_server_url("https://evil.example.com") is False
    assert app_main.is_trusted_server_url("http://10.0.11." + "154:8473") is False

    # Opt-in via env var works cleanly
    monkeypatch.setenv("EXAMPROCTOR_ALLOWED_DOMAINS", "exam.mycollege.edu")
    assert app_main.is_trusted_server_url("https://exam.mycollege.edu") is True


def test_split_health_endpoints_and_request_id_audit_propagation(client, fac):
    r_live = client.get("/api/health/live", headers={"X-Request-ID": "req-live-check-01"})
    assert r_live.status_code == 200
    assert r_live.json()["status"] == "alive"
    assert r_live.headers.get("X-Request-ID") == "req-live-check-01"

    r_ready = client.get("/api/health/ready")
    assert r_ready.status_code == 200
    body = r_ready.json()
    assert body["status"] == "ready"
    assert body["db_ok"] is True
    assert body["disk_ok"] is True
    assert body["disk_free_mb"] >= 256
    assert isinstance(body["compilers"], dict)
    assert "secret" not in str(body).lower()
    assert "password" not in str(body).lower()

    # Trigger an audited mutation with explicit X-Request-ID and confirm it lands in audit_log
    rid = f"precut-{uuid.uuid4().hex[:8]}"
    r_stu = client.post(
        "/api/faculty/students",
        headers={**fac, "X-Request-ID": rid},
        json={"roll_number": f"RID{uuid.uuid4().hex[:4].upper()}", "full_name": "Req ID Check", "year": "FY"},
    )
    assert r_stu.status_code in (200, 201), r_stu.text
    assert r_stu.headers.get("X-Request-ID") == rid

    from database import repo

    rows = repo.select("audit_log", {"action": "STUDENT_SAVED"}, order=[("created_at", True)], limit=10)
    assert any((r.get("details") or {}).get("request_id") == rid for r in rows), rows


def test_launch_slot_pdf_only_and_allow_file_create_warning(client, fac):
    import base64

    tag = uuid.uuid4().hex[:5].upper()
    roll = f"SF{tag}"
    client.post(
        "/api/faculty/students",
        headers=fac,
        json={"roll_number": roll, "full_name": roll, "year": "FY", "password": "StuPassword@1"},
    )
    pdf_uri = "data:application/pdf;base64," + base64.b64encode(b"%PDF-1.4\n1 0 obj<<>>endobj\n%%EOF\n").decode("ascii")
    r_slot = client.post(
        "/api/faculty/slots",
        headers=fac,
        json={
            "exam_lab_id": f"SF-{tag}",
            "exam_title": "Starter Files Warning Slot",
            "subject_id": "sub-001",
            "faculty_in_charge": "Dr. S",
            "target_year": "FY",
            "duration_mins": 60,
            "exam_type": "LAB",
            "allowed_languages": ["python"],
            "allow_file_create": False,
            "num_sets": 1,
            "auto_generate": False,
            "entry_password": "entry-pw",
            "viva_password": "viva-pw",
            "viva_end_password": "viva-end-pw",
            "finish_password": "finish-pw",
        },
    )
    assert r_slot.status_code in (200, 201), r_slot.text
    sid = r_slot.json()["slot"]["id"]
    client.post(f"/api/faculty/slots/{sid}/candidates/enroll", headers=fac, json={"roll_numbers": [roll]})

    # PDF-only paper (no description, no starter files) launches AND returns warning since allow_file_create=False
    r_pap = client.put(
        f"/api/faculty/slots/{sid}/papers/SET_A",
        headers=fac,
        json={
            "title": "PDF Only",
            "description": "",
            "paper_mode": "pdf",
            "question_paper_pdf_b64": pdf_uri,
            "question_paper_pdf_name": "qp.pdf",
            "files": [{"file_path": "data.csv", "file_content": "a,b\n1,2\n", "read_only": True}],
            "test_cases": [],
        },
    )
    assert r_pap.status_code == 200, r_pap.text
    r_launch = client.post(f"/api/faculty/slots/{sid}/launch", headers=fac)
    assert r_launch.status_code == 200, r_launch.text
    warnings = r_launch.json().get("warnings") or (r_launch.json().get("slot") or {}).get("warnings") or []
    assert any("zero editable starter files" in w.lower() for w in warnings), r_launch.json()


def test_idempotent_drawer_actions_pause_evacuate_reset_force_submit(client, fac):
    tag = uuid.uuid4().hex[:5].upper()
    roll = f"DRW{tag}"
    client.post(
        "/api/faculty/students",
        headers=fac,
        json={"roll_number": roll, "full_name": roll, "year": "FY", "password": "StuPassword@1"},
    )
    r_slot = client.post(
        "/api/faculty/slots",
        headers=fac,
        json={
            "exam_lab_id": f"DRW-{tag}",
            "exam_title": "Drawer Idempotency",
            "subject_id": "sub-001",
            "faculty_in_charge": "Dr. D",
            "target_year": "FY",
            "duration_mins": 60,
            "exam_type": "LAB",
            "allowed_languages": ["python"],
            "num_sets": 1,
            "auto_generate": False,
            "entry_password": "entry-pw",
            "viva_password": "viva-pw",
            "viva_end_password": "viva-end-pw",
            "finish_password": "finish-pw",
        },
    )
    assert r_slot.status_code in (200, 201), r_slot.text
    sid = r_slot.json()["slot"]["id"]
    client.put(
        f"/api/faculty/slots/{sid}/papers/SET_A",
        headers=fac,
        json={"title": "P", "description": "Solve", "files": [{"file_path": "main.py", "file_content": "print(1)\n", "read_only": False}], "test_cases": []},
    )
    client.post(f"/api/faculty/slots/{sid}/candidates/enroll", headers=fac, json={"roll_numbers": [roll]})
    assert client.post(f"/api/faculty/slots/{sid}/launch", headers=fac).status_code == 200

    # Student logs in, starts, and saves a draft
    sl = client.post(
        "/api/student/login",
        headers={"User-Agent": EXAMPROCTOR_UA},
        json={"roll_number": roll, "password": "StuPassword@1", "exam_lab_id": f"DRW-{tag}", "entry_password": "entry-pw"},
    )
    assert sl.status_code == 200, sl.text
    st_hdr = _auth(sl.json()["token"])
    assert client.post("/api/student/start", headers=st_hdr).status_code == 200
    assert client.put("/api/student/files", headers=st_hdr, json={"files": [{"file_path": "main.py", "file_content": "print(42)\n"}]}).status_code == 200

    # Double Viva Pause + backdate + Double Viva Resume -> banks paused time ONCE
    from database import repo
    assert client.post(f"/api/faculty/slots/{sid}/candidates/{roll}/pause", headers=fac).status_code == 200
    assert client.post(f"/api/faculty/slots/{sid}/candidates/{roll}/pause", headers=fac).status_code == 200
    past = (datetime.now(timezone.utc) - timedelta(seconds=60)).isoformat()
    repo.update("candidates", {"pause_started_at": past}, {"slot_id": sid, "roll_number": roll})
    assert client.post(f"/api/faculty/slots/{sid}/candidates/{roll}/resume", headers=fac).status_code == 200
    assert client.post(f"/api/faculty/slots/{sid}/candidates/{roll}/resume", headers=fac).status_code == 200
    c_after = client.get(f"/api/faculty/slots/{sid}/candidates/{roll}/files", headers=fac).json()["candidate"]
    assert 55 <= int(c_after.get("paused_total_secs") or 0) <= 75

    # Evacuate -> student can re-login cleanly on another machine with draft preserved!
    assert client.post(f"/api/faculty/slots/{sid}/candidates/{roll}/evacuate", headers=fac, json={"reason": "Laptop swap"}).status_code == 200
    sl2 = client.post(
        "/api/student/login",
        headers={"User-Agent": EXAMPROCTOR_UA},
        json={"roll_number": roll, "password": "StuPassword@1", "exam_lab_id": f"DRW-{tag}", "entry_password": "entry-pw"},
    )
    assert sl2.status_code == 200, sl2.text
    files2 = client.get("/api/student/files", headers=_auth(sl2.json()["token"])).json().get("files", [])
    assert any(f["file_path"] == "main.py" and "42" in (f.get("file_content") or "") for f in files2)

    # Double Force Submit -> first seals, second cleanly rejects with 409
    r_fs1 = client.post(f"/api/faculty/slots/{sid}/candidates/{roll}/force-submit", headers=fac, json={"reason": "Time up"})
    assert r_fs1.status_code == 200, r_fs1.text
    r_fs2 = client.post(f"/api/faculty/slots/{sid}/candidates/{roll}/force-submit", headers=fac, json={"reason": "Retry"})
    assert r_fs2.status_code in (400, 409), r_fs2.text


def test_static_safeguards_rotation_starter_tree_autosave_and_no_tracked_reports():
    main_py = (ROOT / "backend" / "main.py").read_text(encoding="utf-8")
    assert "RotatingFileHandler" in main_py
    assert "maxBytes=20 * 1024 * 1024" in main_py

    cfg_py = (ROOT / "backend" / "config.py").read_text(encoding="utf-8")
    assert "_USABLE_RAM_MB = max(512, _HOST_RAM_MB - 1536)" in cfg_py

    papers_jsx = (ROOT / "frontend" / "src" / "components" / "Faculty" / "pages" / "slot" / "PapersTab.jsx").read_text(encoding="utf-8")
    for token in ("validateStarterPath", "RESERVED_WIN_NAMES", "New folder", "Rename folder", "zero editable starter files", "read_only"):
        assert token in papers_jsx, f"Missing {token} in PapersTab.jsx"

    sv_jsx = (ROOT / "frontend" / "src" / "components" / "Student" / "StudentView.jsx").read_text(encoding="utf-8")
    assert "rejectedSaveRef" in sv_jsx

    if shutil.which("git") and (ROOT / ".git").exists():
        ls = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.splitlines()
        tracked_reports = [f for f in ls if f.endswith("_REPORT.md") or f.startswith("MULTITENANT_")]
        assert not tracked_reports, f"Tracked report files found: {tracked_reports}"
