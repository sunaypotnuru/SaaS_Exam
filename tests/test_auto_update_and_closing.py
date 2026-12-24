"""
Targeted tests for:
- Auto-versioned release-meta.json manifest resolution (Student + Faculty, Windows + macOS)
- Semver upgrade detection (1.0.0 / 1.0.13 -> 1.0.14; no downgrade banner on 1.0.15 -> 1.0.14)
- download_and_apply_update safety checks (SHA-256, filename, untrusted URL, 512 MB cap)
- Windows Service INSTALL_APP_UPDATE & POSIX Daemon INSTALL_PKG_UPDATE contracts
- Installer UpgradeCode / macOS Bundle ID stability contracts
- Java surge JVM memory caps in backend/polyglot_sandbox.py
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import tempfile
from pathlib import Path
from unittest import mock

import pytest

ROOT = Path(__file__).resolve().parent.parent


class _FakeHTTPResp:
    def __init__(self, raw: bytes, content_length: int | None = None):
        self._buf = io.BytesIO(raw)
        self.headers = {"Content-Length": str(len(raw) if content_length is None else content_length)}

    def read(self, n: int = -1) -> bytes:
        return self._buf.read(n)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_release_meta_version_priority_and_no_downgrade(client, tmp_path, monkeypatch):
    import main

    fake_msi = tmp_path / "ExamProctor-x64.msi"
    fake_msi.write_bytes(b"msi-payload-1014")
    meta = {
        "version": "1.0.14",
        "files": {
            "ExamProctor-x64.msi": {
                "version": "1.0.14",
                "size": fake_msi.stat().st_size,
                "sha256": hashlib.sha256(b"msi-payload-1014").hexdigest(),
            }
        },
    }
    (tmp_path / "release-meta.json").write_text(json.dumps(meta), encoding="utf-8")

    # Even if APP_VERSION=1.0.13 is pinned in env, release-meta.json wins!
    monkeypatch.setenv("APP_VERSION", "1.0.13")
    monkeypatch.setattr(main, "APP_VERSION", "1.0.13")
    monkeypatch.setattr(
        main,
        "_resolve_native_installer",
        lambda os_name, arch="", format="": (os_name, "msi", fake_msi),
    )
    cur_hash = main.compute_agent_bundle_hash()

    # 1.0.0 -> 1.0.14 triggers update
    r1 = client.get(
        "/api/kiosk/app-manifest",
        params={"os_name": "windows", "role": "student", "current_version": "1.0.0", "current_bundle_hash": cur_hash},
    )
    assert r1.status_code == 200
    assert r1.json()["version"] == "1.0.14"
    assert r1.json()["update_available"] is True

    # 1.0.13 -> 1.0.14 triggers update
    r2 = client.get(
        "/api/kiosk/app-manifest",
        params={"os_name": "windows", "role": "student", "current_version": "1.0.13", "current_bundle_hash": cur_hash},
    )
    assert r2.status_code == 200
    assert r2.json()["update_available"] is True

    # 1.0.14 -> 1.0.14 same hash = up to date
    r3 = client.get(
        "/api/kiosk/app-manifest",
        params={"os_name": "windows", "role": "student", "current_version": "1.0.14", "current_bundle_hash": cur_hash},
    )
    assert r3.status_code == 200
    assert r3.json()["update_available"] is False

    # 1.0.15 -> 1.0.14 must NOT prompt downgrade even if bundle hash differs
    r4 = client.get(
        "/api/kiosk/app-manifest",
        params={
            "os_name": "windows",
            "role": "student",
            "current_version": "1.0.15",
            "current_bundle_hash": "000000000000000000000000",
        },
    )
    assert r4.status_code == 200
    assert r4.json()["update_available"] is False


def test_macos_filename_and_msi_binary_version_fallbacks(tmp_path, monkeypatch):
    import main

    monkeypatch.delenv("APP_VERSION", raising=False)
    monkeypatch.setattr(main, "APP_VERSION", "")

    mac_pkg = tmp_path / "ExamProctorFaculty-1.0.21-arm64.pkg"
    mac_pkg.write_bytes(b"pkg-bytes")
    assert main._resolve_installer_version(mac_pkg) == "1.0.21"

    win_msi = tmp_path / "ExamProctor-x64.msi"
    win_msi.write_bytes(b"\x00\x00ProductVersion\x00\x001.0.19.0\x00\x00")
    assert main._resolve_installer_version(win_msi) == "1.0.19.0"

    # Empty fallback returns "1.0.0"
    assert main._resolve_installer_version(tmp_path / "missing.msi") == "1.0.0"


def test_download_and_apply_update_guards(tmp_path, monkeypatch):
    from client_agent import app_main

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    good_bytes = b"good-pkg-content-123"
    good_sha = hashlib.sha256(good_bytes).hexdigest()

    # Reject unsafe filename extension
    with pytest.raises(ValueError, match="unsafe installer filename"):
        app_main.download_and_apply_update(
            "http://127.0.0.1:8473",
            {
                "filename": "evil.bat",
                "download_url": "/api/kiosk/installer/windows",
                "sha256": good_sha,
            },
            app_role="student",
        )

    # Path traversal prefix is stripped to basename (never escapes update dir)
    class _FakeOpenerTraverse:
        def open(self, req, timeout=180):
            return _FakeHTTPResp(good_bytes)

    with mock.patch("urllib.request.build_opener", return_value=_FakeOpenerTraverse()):
        r_trav = app_main.download_and_apply_update(
            "http://127.0.0.1:8473",
            {
                "filename": "../../ExamProctor-x64.msi",
                "download_url": "/api/kiosk/installer/windows",
                "sha256": good_sha,
            },
            app_role="student",
        )
    assert Path(r_trav["path"]).name == "ExamProctor-x64.msi"
    assert Path(r_trav["path"]).parent.name == "ExamProctorUpdate"

    # Reject untrusted server URL
    with pytest.raises(ValueError, match="untrusted server URL"):
        app_main.download_and_apply_update(
            "http://evil.example.invalid",
            {
                "filename": "ExamProctor-x64.msi",
                "download_url": "/api/kiosk/installer/windows",
                "sha256": good_sha,
            },
            app_role="faculty",
        )

    # Reject >512 MB Content-Length
    class _FakeOpener:
        def __init__(self, resp):
            self._resp = resp

        def open(self, req, timeout=180):
            return self._resp

    with mock.patch(
        "urllib.request.build_opener",
        return_value=_FakeOpener(_FakeHTTPResp(b"x", content_length=513 * 1024 * 1024)),
    ):
        with pytest.raises(ValueError, match="maximum permitted size"):
            app_main.download_and_apply_update(
                "http://127.0.0.1:8473",
                {
                    "filename": "ExamProctor-x64.msi",
                    "download_url": "/api/kiosk/installer/windows",
                    "sha256": good_sha,
                },
                app_role="student",
            )

    # SHA-256 mismatch raises RuntimeError
    with mock.patch(
        "urllib.request.build_opener",
        return_value=_FakeOpener(_FakeHTTPResp(b"tampered-bytes")),
    ):
        with pytest.raises(RuntimeError, match="SHA-256 mismatch"):
            app_main.download_and_apply_update(
                "http://127.0.0.1:8473",
                {
                    "filename": "ExamProctorFaculty-1.0.14-arm64.pkg",
                    "download_url": "/api/kiosk/installer/faculty-macos",
                    "sha256": good_sha,
                },
                app_role="faculty",
            )

    # Matching SHA-256 succeeds and persists applied_installer_sha256
    with mock.patch(
        "urllib.request.build_opener",
        return_value=_FakeOpener(_FakeHTTPResp(good_bytes)),
    ):
        res = app_main.download_and_apply_update(
            "http://127.0.0.1:8473",
            {
                "filename": "ExamProctorFaculty-1.0.14-arm64.pkg",
                "download_url": "/api/kiosk/installer/faculty-macos",
                "sha256": good_sha,
            },
            app_role="faculty",
        )
    assert res["ok"] is True
    assert res["sha256"] == good_sha


def test_windows_service_install_app_update_contract(tmp_path):
    from client_agent.windows_service import WindowsRecoveryCoordinator

    state = WindowsRecoveryCoordinator(state_dir=tmp_path)
    msi = tmp_path / "ExamProctor-x64.msi"
    payload = b"valid-msi-bytes"
    msi.write_bytes(payload)
    sha = hashlib.sha256(payload).hexdigest()

    # Reject during active exam checkpoint
    ckpt = state._ckpt_file
    ckpt.write_text(json.dumps({"exam_active": True}), encoding="utf-8")
    r_active = state.handle_request({"verb": "INSTALL_APP_UPDATE", "installer_path": str(msi), "sha256": sha})
    assert r_active["ok"] is False
    assert "active exam" in r_active["error"].lower()
    ckpt.unlink()

    # Reject SHA mismatch
    r_bad_sha = state.handle_request({"verb": "INSTALL_APP_UPDATE", "installer_path": str(msi), "sha256": "0" * 64})
    assert r_bad_sha["ok"] is False
    assert "sha-256" in r_bad_sha["error"].lower()

    # Valid request with properly scoped done_marker succeeds
    mrk_dir = Path(tempfile.gettempdir()) / "ExamProctorUpdate"
    mrk_dir.mkdir(parents=True, exist_ok=True)
    mrk = mrk_dir / f"done_{os.getpid()}_123456.txt"
    r_ok = state.handle_request(
        {
            "verb": "INSTALL_APP_UPDATE",
            "installer_path": str(msi),
            "sha256": sha,
            "done_marker": str(mrk),
        }
    )
    assert r_ok["ok"] is True
    assert r_ok["scheduled"] is True


def test_windows_service_done_marker_rejects_symlinks_and_junctions(monkeypatch):
    from client_agent.windows_service import WindowsRecoveryCoordinator

    mrk_dir = Path(tempfile.gettempdir()) / "ExamProctorUpdate"
    mrk_dir.mkdir(parents=True, exist_ok=True)
    mrk = mrk_dir / f"done_{os.getpid()}_987654.txt"

    resolved = WindowsRecoveryCoordinator._resolve_safe_done_marker(str(mrk))
    assert resolved == str(mrk.resolve())

    orig_is_symlink = Path.is_symlink
    monkeypatch.setattr(Path, "is_symlink", lambda self: self == mrk or orig_is_symlink(self))
    assert WindowsRecoveryCoordinator._resolve_safe_done_marker(str(mrk)) == ""

    monkeypatch.setattr(Path, "is_symlink", lambda self: self == mrk.parent or orig_is_symlink(self))
    assert WindowsRecoveryCoordinator._resolve_safe_done_marker(str(mrk)) == ""

    monkeypatch.setattr(Path, "is_symlink", orig_is_symlink)
    monkeypatch.setattr(os.path, "isjunction", lambda p: Path(p) == mrk, raising=False)
    assert WindowsRecoveryCoordinator._resolve_safe_done_marker(str(mrk)) == ""

    monkeypatch.setattr(os.path, "isjunction", lambda p: Path(p) == mrk.parent, raising=False)
    assert WindowsRecoveryCoordinator._resolve_safe_done_marker(str(mrk)) == ""

    monkeypatch.setattr(os.path, "isjunction", lambda p: False, raising=False)
    assert WindowsRecoveryCoordinator._resolve_safe_done_marker(str(mrk)) == str(mrk.resolve())
    assert WindowsRecoveryCoordinator._resolve_safe_done_marker(str(mrk_dir / ".." / "ExamProctorUpdate" / mrk.name)) == ""


def test_posix_daemon_install_pkg_update_contract(tmp_path):
    from client_agent.posix_daemon import PosixRecoveryCoordinator

    state = PosixRecoveryCoordinator(state_dir=tmp_path, system_executor=lambda op, p: True)
    pkg = tmp_path / "ExamProctor-1.0.14-arm64.pkg"
    payload = b"valid-pkg-bytes"
    pkg.write_bytes(payload)
    sha = hashlib.sha256(payload).hexdigest()

    # Reject during active exam checkpoint
    state._ckpt_file.write_text(json.dumps({"exam_active": True}), encoding="utf-8")
    r_active = state.handle_request({"verb": "INSTALL_PKG_UPDATE", "pkg_path": str(pkg), "sha256": sha})
    assert r_active["ok"] is False
    assert "active exam" in r_active["error"].lower()
    state._ckpt_file.unlink()

    # Reject non-.pkg
    txt = tmp_path / "evil.sh"
    txt.write_bytes(payload)
    r_ext = state.handle_request({"verb": "INSTALL_PKG_UPDATE", "pkg_path": str(txt), "sha256": sha})
    assert r_ext["ok"] is False

    # Reject SHA mismatch
    r_bad_sha = state.handle_request({"verb": "INSTALL_PKG_UPDATE", "pkg_path": str(pkg), "sha256": "a" * 64})
    assert r_bad_sha["ok"] is False
    assert "sha-256" in r_bad_sha["error"].lower()

    # Valid staging & schedule
    r_ok = state.handle_request({"verb": "INSTALL_PKG_UPDATE", "pkg_path": str(pkg), "sha256": sha})
    assert r_ok["ok"] is True
    assert r_ok["scheduled"] is True


def test_installer_upgrade_ids_and_bundle_ids_preserved():
    for rel in ("Bundle.wxs", "FacultyBundle.wxs", "Product.wxs", "FacultyProduct.wxs"):
        text = (ROOT / "installer" / "windows" / rel).read_text(encoding="utf-8")
        assert "UpgradeCode=" in text
        assert "$(var.ProductVersion)" in text
    mac_script = (ROOT / "scripts" / "build_macos_installer.sh").read_text(encoding="utf-8")
    assert '"in.universalai.examproctor"' in mac_script
    assert '"in.universalai.examproctor.faculty"' in mac_script


def test_java_sandbox_surge_jvm_memory_flags():
    import polyglot_sandbox as ps

    src = (ROOT / "backend" / "polyglot_sandbox.py").read_text(encoding="utf-8")
    assert '"-J-XX:+UseSerialGC"' in src
    assert '"-XX:MaxMetaspaceSize=128m"' in src
    assert '"-XX:ReservedCodeCacheSize=64m"' in src
    assert '"-XX:+UseSerialGC"' in src

    if ps._which("javac"):
        with tempfile.TemporaryDirectory() as td:
            wdir = Path(td)
            entry = wdir / "Main.java"
            entry.write_text("public class Main { public static void main(String[] a) { System.out.println(1); } }\n")
            plan = ps.build_plan("java", str(entry), wdir, str(wdir / "out"))
            javac_cmd = plan.compile_cmds[0]
            assert any(a.startswith("-J-Xmx") for a in javac_cmd)
            assert "-J-XX:+UseSerialGC" in javac_cmd
            assert any(a.startswith("-Xmx") for a in plan.run_cmd)
            assert "-XX:MaxMetaspaceSize=128m" in plan.run_cmd
            assert "-XX:ReservedCodeCacheSize=64m" in plan.run_cmd
            assert "-XX:+UseSerialGC" in plan.run_cmd


def test_pdf_octet_stream_accepted_and_fake_rejected():
    import base64
    from exam_service import ServiceError, _normalize_question_paper_pdf

    valid_pdf = b"%PDF-1.4\n1 0 obj<<>>endobj\n%%EOF\n"
    norm, raw = _normalize_question_paper_pdf(
        "data:application/octet-stream;base64," + base64.b64encode(valid_pdf).decode("ascii")
    )
    assert norm.startswith("data:application/pdf;base64,")
    assert raw == valid_pdf

    fake_pdf = b"NOT_A_PDF_AT_ALL_1234567890"
    with pytest.raises(ServiceError):
        _normalize_question_paper_pdf(
            "data:application/octet-stream;base64," + base64.b64encode(fake_pdf).decode("ascii")
        )
