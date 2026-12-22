"""Regression tests for post-exam main port + Part B SaaS Option B invariants."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "client_agent") not in sys.path:
    sys.path.insert(0, str(ROOT / "client_agent"))


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _make_tenant(client, super_token: str, slug: str, name: str, admin_email: str, admin_pw: str, **extra):
    resp = client.post(
        "/api/platform/tenants",
        headers={**_auth(super_token), "Host": "admin.10.0.11.155.sslip.io"},
        json={
            "slug": slug,
            "display_name": name,
            **extra,
        },
    )
    assert resp.status_code in (200, 201), resp.text
    tenant = resp.json().get("tenant") or resp.json()
    r_adm = client.post(
        f"/api/platform/tenants/{tenant['id']}/admins",
        headers={**_auth(super_token), "Host": "admin.10.0.11.155.sslip.io"},
        json={
            "email": admin_email,
            "full_name": f"{name} Admin",
            "password": admin_pw,
        },
    )
    assert r_adm.status_code in (200, 201), r_adm.text
    return tenant


def _login_platform(client) -> str:
    import config

    resp = client.post(
        "/api/faculty/login",
        headers={"Host": "admin.10.0.11.155.sslip.io"},
        json={"email": config.PLATFORM_ADMIN_EMAIL, "password": config.PLATFORM_ADMIN_PASSWORD},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["token"]


def _login_tenant_user(client, host: str, email: str, password: str) -> str:
    resp = client.post(
        "/api/faculty/login",
        headers={"Host": host},
        json={"email": email, "password": password},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["token"]


def _setup_two_tenants(client, monkeypatch):
    import uuid
    import config

    tag = uuid.uuid4().hex[:6]
    slug_a, slug_b = f"pi-{tag}-a", f"pi-{tag}-b"
    monkeypatch.setattr(config, "BASE_DOMAIN", "10.0.11.155.sslip.io")
    monkeypatch.setattr(config, "ALLOWED_BASE_DOMAINS", ["10.0.11.155.sslip.io"])
    monkeypatch.setattr(config, "ADMIN_SUBDOMAIN", "admin")
    monkeypatch.setattr(config, "MULTI_TENANT_STRICT", True)
    sup_tok = _login_platform(client)
    ta = _make_tenant(client, sup_tok, slug_a, f"College A {tag}", f"admin@{slug_a}.edu", "AdminA@9K7x!2")
    tb = _make_tenant(client, sup_tok, slug_b, f"College B {tag}", f"admin@{slug_b}.edu", "AdminB@9K7x!2")
    ta_tok = _login_tenant_user(client, f"{slug_a}.10.0.11.155.sslip.io", f"admin@{slug_a}.edu", "AdminA@9K7x!2")
    tb_tok = _login_tenant_user(client, f"{slug_b}.10.0.11.155.sslip.io", f"admin@{slug_b}.edu", "AdminB@9K7x!2")
    return sup_tok, ta, tb, ta_tok, tb_tok


def test_app_manifest_under_strict_multitenancy_leaks_no_secrets(client, monkeypatch):
    import config

    monkeypatch.setattr(config, "BASE_DOMAIN", "10.0.11.155.sslip.io")
    monkeypatch.setattr(config, "ALLOWED_BASE_DOMAINS", ["10.0.11.155.sslip.io"])
    monkeypatch.setattr(config, "ADMIN_SUBDOMAIN", "admin")
    monkeypatch.setattr(config, "MULTI_TENANT_STRICT", True)
    sup_tok = _login_platform(client)
    _make_tenant(client, sup_tok, "manifestcol", "Manifest College", "admin@m.edu", "AdminM@9K7x!2")

    for host in ("admin.10.0.11.155.sslip.io", "manifestcol.10.0.11.155.sslip.io"):
        r = client.get("/api/kiosk/app-manifest", headers={"Host": host})
        assert r.status_code == 200, f"{host}: {r.text}"
        body = r.text.lower()
        assert "secret" not in body
        assert "password" not in body
        assert "manifestcol" not in body
        assert "tenant_id" not in body


def test_student_directory_rbac_and_5col_csv(client, monkeypatch):
    _sup_tok, ta, _tb, ta_tok, _tb_tok = _setup_two_tenants(client, monkeypatch)
    host_a = f"{ta['slug']}.10.0.11.155.sslip.io"

    # Admin creates a FACULTY user and a student with formula-like name
    r_fac = client.post(
        "/api/faculty/users",
        headers={**_auth(ta_tok), "Host": host_a},
        json={
            "email": "prof@a.edu",
            "full_name": "Prof A",
            "password": "ProfPassword@1",
            "role": "FACULTY",
        },
    )
    assert r_fac.status_code in (200, 201), r_fac.text
    fac_tok = _login_tenant_user(client, host_a, "prof@a.edu", "ProfPassword@1")

    r_stu = client.post(
        "/api/faculty/students",
        headers={**_auth(ta_tok), "Host": host_a},
        json={
            "roll_number": "A001",
            "full_name": "=HYPERLINK(\"http://evil\") Alice",
            "email": "alice@a.edu",
            "year": "FY",
            "section": "DIV-A",
            "password": "StuPassword@1",
        },
    )
    assert r_stu.status_code in (200, 201), r_stu.text

    # FACULTY gets minimal read-only roster (no password_plain)
    r_list = client.get("/api/faculty/students", headers={**_auth(fac_tok), "Host": host_a})
    assert r_list.status_code == 200, r_list.text
    students = r_list.json().get("students", [])
    assert len(students) == 1
    row = students[0]
    assert row["roll_number"] == "A001"
    assert row["division"] == "DIV-A"
    assert "password_plain" not in row
    assert "password_hash" not in row

    # FACULTY gets 5-column CSV with formula injection neutralized
    r_csv = client.get("/api/faculty/students/export.csv", headers={**_auth(fac_tok), "Host": host_a})
    assert r_csv.status_code == 200, r_csv.text
    lines = [ln for ln in r_csv.text.splitlines() if ln.strip()]
    assert lines[0] == "ID,Roll Number,Name,Email ID,Division"
    assert "'=HYPERLINK" in lines[1] or "\"'=HYPERLINK" in lines[1]

    # FACULTY is blocked from mutating/template/password endpoints
    for method, path, payload in [
        ("POST", "/api/faculty/students", {"roll_number": "A002", "full_name": "Bob", "year": "FY"}),
        ("POST", "/api/faculty/students/bulk", {"year": "FY", "rows": []}),
        ("GET", "/api/faculty/students/template", None),
        ("DELETE", "/api/faculty/students/A001", None),
    ]:
        fn = getattr(client, method.lower())
        kw = {"headers": {**_auth(fac_tok), "Host": host_a}}
        if payload is not None:
            kw["json"] = payload
        rr = fn(path, **kw)
        assert rr.status_code == 403, f"{method} {path} returned {rr.status_code}: {rr.text}"


def test_bulk_insert_completely_removed_and_zero_score(client, monkeypatch):
    import exam_service

    rule = exam_service.EVENT_RULES["BULK_INSERT"]
    assert rule[0] == "INFO"
    assert rule[1] == 0
    src_es = (ROOT / "backend" / "exam_service.py").read_text(encoding="utf-8")
    assert '"BULK_INSERT":' not in src_es.split("_POINT_EVENT_COOLDOWN_SEC = {", 1)[1].split("}", 1)[0]

    # Zero client emitters remain
    stu_view = (ROOT / "frontend" / "src" / "components" / "Student" / "StudentView.jsx").read_text(encoding="utf-8")
    assert "BULK_INSERT" not in stu_view
    for p in (ROOT / "client_agent").glob("*.py"):
        assert "BULK_INSERT" not in p.read_text(encoding="utf-8", errors="ignore"), str(p)

    # Risk recomputation ignores historical BULK_INSERT rows
    risk = exam_service.ExamService._compute_risk_from_telemetry(
        [{"event_type": "BULK_INSERT", "severity": "HIGH", "points": 9, "details": "legacy"}],
        now=datetime.now(timezone.utc),
    )
    assert risk["score"] == 0


def test_multitenant_downtime_compensation_isolation(client, monkeypatch):
    import exam_service
    from database import repo
    from events import hub

    sup_tok, ta, tb, ta_tok, tb_tok = _setup_two_tenants(client, monkeypatch)
    host_a = f"{ta['slug']}.10.0.11.155.sslip.io"
    host_b = f"{tb['slug']}.10.0.11.155.sslip.io"

    def _create_launch_start(host, tok, lab_id, roll):
        client.post(
            "/api/faculty/students",
            headers={**_auth(tok), "Host": host},
            json={"roll_number": roll, "full_name": roll, "year": "FY", "password": "StuPassword@1"},
        )
        r_sub = client.post(
            "/api/faculty/subjects",
            headers={**_auth(tok), "Host": host},
            json={"subject_code": f"CS-{lab_id}", "subject_name": "Computer Science"},
        )
        assert r_sub.status_code in (200, 201), r_sub.text
        subs = client.get("/api/faculty/subjects", headers={**_auth(tok), "Host": host}).json().get("subjects", [])
        sub_id = next(s["id"] for s in subs if s["subject_code"] == f"CS-{lab_id}")
        rs = client.post(
            "/api/faculty/slots",
            headers={**_auth(tok), "Host": host},
            json={
                "exam_lab_id": lab_id,
                "exam_title": lab_id,
                "subject_id": sub_id,
                "faculty_in_charge": "Dr. Test",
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
        assert rs.status_code in (200, 201), rs.text
        slot = rs.json()["slot"]
        client.post(f"/api/faculty/slots/{slot['id']}/candidates/enroll", headers={**_auth(tok), "Host": host}, json={"roll_numbers": [roll]})
        rl = client.post(f"/api/faculty/slots/{slot['id']}/launch", headers={**_auth(tok), "Host": host})
        assert rl.status_code == 200, rl.text
        rsl = client.post(
            "/api/student/login",
            headers={
                "Host": host,
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/126.0.0.0 Safari/537.36 ExamProctor/2.0"
                ),
            },
            json={"roll_number": roll, "password": "StuPassword@1", "exam_lab_id": lab_id, "entry_password": "entry-pw"},
        )
        assert rsl.status_code == 200, rsl.text
        st_tok = rsl.json()["token"]
        rst = client.post("/api/student/start", headers={**_auth(st_tok), "Host": host})
        assert rst.status_code == 200, rst.text
        return slot

    slot_a = _create_launch_start(host_a, ta_tok, "DTA-1", "DTA01")
    slot_b = _create_launch_start(host_b, tb_tok, "DTB-1", "DTB01")

    # Suspend tenant B — it should be skipped by downtime compensation
    r_susp = client.patch(
        f"/api/platform/tenants/{tb['id']}",
        headers={**_auth(sup_tok), "Host": "admin.10.0.11.155.sslip.io"},
        json={"status": "SUSPENDED"},
    )
    assert r_susp.status_code == 200, r_susp.text

    published = []
    orig_pub = hub.publish_faculty

    def _spy(event, slot_id=None, tenant_id="", **kw):
        published.append((event, slot_id, tenant_id))
        return orig_pub(event, slot_id=slot_id, tenant_id=tenant_id, **kw)

    monkeypatch.setattr(hub, "publish_faculty", _spy)

    # Backdate start_time to 10 min ago and simulate a 120-second server downtime gap in global system_settings
    ten_min_ago = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
    repo.update("candidates", {"start_time": ten_min_ago, "paused_total_secs": 0, "is_paused": False}, {"slot_id": slot_a["id"], "roll_number": "DTA01"})
    repo.update("candidates", {"start_time": ten_min_ago, "paused_total_secs": 0, "is_paused": False}, {"slot_id": slot_b["id"], "roll_number": "DTB01"})
    past = (datetime.now(timezone.utc) - timedelta(seconds=120)).isoformat()
    repo.upsert("system_settings", {"key": "server_last_alive_at", "value": past, "updated_at": past}, on_conflict="key")

    from main import service

    res = service.compensate_server_downtime(min_gap_secs=30, max_gap_secs=7200)
    assert res["compensated"] is True
    assert res["affected"] >= 1

    # Audit log row for College A carries College A's real tenant_id (and suspended College B has none)
    audits_a = repo.select("audit_log", {"action": "SERVER_DOWNTIME_COMPENSATED", "tenant_id": ta["id"]}, limit=20)
    audits_b = repo.select("audit_log", {"action": "SERVER_DOWNTIME_COMPENSATED", "tenant_id": tb["id"]}, limit=20)
    assert audits_a, "Expected SERVER_DOWNTIME_COMPENSATED audit row for active tenant A"
    assert not audits_b, audits_b

    # WS broadcast scoped to College A only
    ev_a = [p for p in published if p[0] == "candidate_changed" and p[1] == slot_a["id"]]
    ev_b = [p for p in published if p[0] == "candidate_changed" and p[1] == slot_b["id"]]
    assert ev_a and all(p[2] == ta["id"] for p in ev_a)
    assert not ev_b


def test_desktop_host_rewrite_and_trusted_domain_allowlist(monkeypatch):
    import app_main
    import web_shell

    monkeypatch.delenv("EXAMPROCTOR_ALLOW_ANY_SERVER", raising=False)
    assert app_main.is_trusted_server_url("http://10.0.11.155:8473") is True
    assert app_main.is_trusted_server_url("http://uai.10.0.11.155.sslip.io") is True
    assert app_main.is_trusted_server_url("https://collegeb.examproctor.in") is False
    assert app_main.is_trusted_server_url("http://10.0.11." + "154:8473") is False
    assert app_main.is_trusted_server_url("https://evil.example.com") is False

    bridge = web_shell._LocalhostTcpBridge.__new__(web_shell._LocalhostTcpBridge)
    bridge._target_host = "uai.10.0.11.155.sslip.io"
    bridge._target_port = 80
    bridge.port = 55123

    raw = (
        b"GET /api/public/branding HTTP/1.1\r\n"
        b"Host: 127.0.0.1:55123\r\n"
        b"Origin: http://127.0.0.1:55123\r\n"
        b"Referer: http://127.0.0.1:55123/faculty\r\n\r\n"
    )
    out, ws_up = bridge._rewrite_http_headers(raw)
    assert ws_up is False
    assert b"Host: uai.10.0.11.155.sslip.io\r\n" in out
    assert b"Origin: http://uai.10.0.11.155.sslip.io\r\n" in out
    assert b"Referer: http://uai.10.0.11.155.sslip.io/faculty\r\n" in out

    ws_raw = (
        b"GET /ws/faculty HTTP/1.1\r\n"
        b"Host: 127.0.0.1:55123\r\n"
        b"Upgrade: websocket\r\n"
        b"Connection: Upgrade\r\n\r\n"
    )
    ws_out, ws_flag = bridge._rewrite_http_headers(ws_raw)
    assert ws_flag is True
    assert b"Host: uai.10.0.11.155.sslip.io\r\n" in ws_out


def test_backup_mcq_only_tenant_without_fs_dirs(tmp_path, monkeypatch):
    import sqlite3

    db_path = tmp_path / "mcq.sqlite3"
    data_dir = tmp_path / "empty_data"
    data_dir.mkdir()

    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE tenants (id TEXT PRIMARY KEY, slug TEXT UNIQUE, display_name TEXT)")
    conn.execute("INSERT INTO tenants VALUES ('t-mcq-1', 'mcqcol', 'MCQ College')")
    conn.execute("CREATE TABLE tenant_settings (tenant_id TEXT, key TEXT, value TEXT)")
    conn.execute("CREATE TABLE exam_slots (id TEXT PRIMARY KEY, tenant_id TEXT, exam_lab_id TEXT)")
    conn.execute("INSERT INTO exam_slots VALUES ('s1', 't-mcq-1', 'MCQ-1')")
    conn.commit()
    conn.close()

    env = {**os.environ, "DB_BACKEND": "sqlite", "SQLITE_PATH": str(db_path), "EXAM_DATA_DIR": str(data_dir)}
    r_bk = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "backup_exam_data.py"),
            "--tenant-slug",
            "mcqcol",
            "--sqlite-path",
            str(db_path),
            "--data-dir",
            str(data_dir),
        ],
        env=env,
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert r_bk.returncode == 0, f"STDOUT={r_bk.stdout}\nSTDERR={r_bk.stderr}"
    archives = list(tmp_path.rglob("*.tar.gz")) + list((ROOT / "backups").rglob("*mcqcol*.tar.gz"))
    assert archives, f"No archive created! STDOUT={r_bk.stdout}"
    archive_path = max(archives, key=lambda p: p.stat().st_mtime)

    try:
        r_ver = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "backup_exam_data.py"), "--verify", str(archive_path)],
            env=env,
            capture_output=True,
            text=True,
        )
        assert r_ver.returncode == 0, f"STDOUT={r_ver.stdout}\nSTDERR={r_ver.stderr}"
    finally:
        if str(ROOT / "backups") in str(archive_path) and archive_path.parent.exists():
            import shutil

            shutil.rmtree(archive_path.parent, ignore_errors=True)


def test_iframe_blur_guard_and_zero_stale_ip():
    use_proc = (ROOT / "frontend" / "src" / "hooks" / "useProctoring.js").read_text(encoding="utf-8")
    assert "isKnownInternalExamIframe" in use_proc
    assert "data-exam-internal-frame" in use_proc
    assert "document.visibilityState === 'visible'" in use_proc
    assert "document.activeElement?.tagName === 'IFRAME'" not in use_proc

    preview = (ROOT / "frontend" / "src" / "components" / "Student" / "WebviewPreview.jsx").read_text(encoding="utf-8")
    assert preview.count('data-exam-internal-frame="preview"') == 2

    pdf_cv = (ROOT / "frontend" / "src" / "components" / "Common" / "CanvasPdfViewer.jsx").read_text(encoding="utf-8")
    assert 'data-exam-internal-frame="pdf"' in pdf_cv

    wv_utils = (ROOT / "frontend" / "src" / "services" / "webviewUtils.js").read_text(encoding="utf-8")
    assert "['alert', 'confirm', 'prompt'].forEach" in wv_utils
    assert "window[fn] = function" in wv_utils

    # Zero stale legacy server IP references anywhere in repo source (pure Python fallback if git absent)
    import shutil

    stale_ip = "10.0.11." + "154"
    if shutil.which("git") and (ROOT / ".git").exists():
        r_grep = subprocess.run(
            ["git", "grep", "-n", stale_ip.replace(".", "\\.")],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        assert r_grep.returncode == 1 and r_grep.stdout.strip() == "", r_grep.stdout
    else:
        hits = []
        for sub in ("backend", "frontend/src", "client_agent", "scripts"):
            d = ROOT / sub
            if not d.exists():
                continue
            for p in d.rglob("*"):
                if p.is_file() and p.suffix.lower() in {".py", ".js", ".jsx", ".sh", ".ps1", ".bat", ".wxs", ".yml"}:
                    if stale_ip in p.read_text(encoding="utf-8", errors="ignore"):
                        hits.append(str(p))
        assert not hits, hits
