import ctypes
import io
import socket
import sys
import threading
import urllib.error
from collections import deque
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "client_agent"))

import proctor_agent as pa


@pytest.mark.parametrize("vk_name", ["LEFT", "RIGHT", "UP", "DOWN"])
def test_ctrl_alt_arrow_swallowed_silently(vk_name, monkeypatch):
    events = []

    class FakeAgent:
        enforcing = True

        def is_browser_foreground(self):
            return True

        def record_blocked_key(self, ev, desc, warn=""):
            events.append((ev, desc))

        def clear_clipboard(self):
            pass

    def fake_down(vk):
        return vk in (pa.VK["CONTROL"], pa.VK["MENU"])

    monkeypatch.setattr(pa, "_agent", FakeAgent())
    monkeypatch.setattr(pa, "_down", fake_down)
    monkeypatch.setattr(pa.user32, "CallNextHookEx", lambda h, n, w, l: 0)

    kb = pa.KBDLLHOOKSTRUCT(pa.VK[vk_name], 0, 0x20, 0, 0)
    rc = pa._keyboard_proc(0, pa.WM_KEYDOWN, ctypes.byref(kb))
    assert rc == 1
    assert events == []


@pytest.mark.parametrize("vk_name", ["LEFT", "RIGHT"])
def test_alt_arrow_still_blocked_without_ctrl(vk_name, monkeypatch):
    events = []

    class FakeAgent:
        enforcing = True

        def is_browser_foreground(self):
            return True

        def record_blocked_key(self, ev, desc, warn=""):
            events.append((ev, desc))

        def clear_clipboard(self):
            pass

    def fake_down(vk):
        return vk == pa.VK["MENU"]

    monkeypatch.setattr(pa, "_agent", FakeAgent())
    monkeypatch.setattr(pa, "_down", fake_down)
    monkeypatch.setattr(pa.user32, "CallNextHookEx", lambda h, n, w, l: 0)

    kb = pa.KBDLLHOOKSTRUCT(pa.VK[vk_name], 0, 0x20, 0, 0)
    rc = pa._keyboard_proc(0, pa.WM_KEYDOWN, ctypes.byref(kb))
    assert rc == 1
    assert len(events) == 1
    assert events[0][0] == "KEYBOARD_TRAP_BLOCKED"


def test_shift_f10_is_context_menu_and_plain_f10_is_function_key(monkeypatch):
    events = []

    class FakeAgent:
        enforcing = True

        def is_browser_foreground(self):
            return True

        def record_blocked_key(self, ev, desc, warn=""):
            events.append((ev, desc))

        def clear_clipboard(self):
            pass

    monkeypatch.setattr(pa, "_agent", FakeAgent())
    monkeypatch.setattr(pa.user32, "CallNextHookEx", lambda h, n, w, l: 0)

    monkeypatch.setattr(pa, "_down", lambda vk: vk == pa.VK["SHIFT"])
    kb_shift_f10 = pa.KBDLLHOOKSTRUCT(pa.VK["F10"], 0, 0, 0, 0)
    assert pa._keyboard_proc(0, pa.WM_KEYDOWN, ctypes.byref(kb_shift_f10)) == 1
    assert events[-1] == ("KEYBOARD_TRAP_BLOCKED", "Context menu blocked")

    monkeypatch.setattr(pa, "_down", lambda vk: False)
    kb_f10 = pa.KBDLLHOOKSTRUCT(pa.VK["F10"], 0, 0, 0, 0)
    assert pa._keyboard_proc(0, pa.WM_KEYDOWN, ctypes.byref(kb_f10)) == 1
    assert events[-1][0] == "FUNCTION_KEY_ATTEMPT"


@pytest.mark.parametrize(
    "body,expected_calls",
    [
        (b'{"detail":"tenant suspended"}', 1),
        (b'{"detail":"module_disabled"}', 1),
        (b'{"detail":"denied"}', 5),
    ],
)
def test_heartbeat_403_exit_releases_lock_and_terminates_browser(body, expected_calls, monkeypatch):
    wd = object.__new__(pa.Watchdog)
    wd.running = True
    wd.enforcing = True
    wd._exam_started = True
    wd._clean_exit = False
    wd._lock = threading.Lock()
    wd.events = deque()
    wd.info = {}
    wd.server = "http://127.0.0.1:18473"
    wd.slot_id = "slot-1"
    wd.roll = "WINQA001"
    wd.key = "agent-key"
    wd.ca_cert = ""
    wd.state_dir = ""
    wd._offline_since = None
    wd._offline_last_probe_ts = 0.0
    wd._offline_probe_count = 0
    wd._offline_restore_timeout = 300.0
    wd._wake_event = threading.Event()
    wd._hb_403_count = 0

    calls = []
    wd._flush_final = lambda: calls.append("flush")
    wd._terminate_kiosk_browser = lambda reason="": calls.append(("terminate", reason))

    def fake_stop():
        calls.append("stop")
        wd.running = False

    wd.stop = fake_stop

    attempts = [0]

    def fake_post_json(*args, **kwargs):
        attempts[0] += 1
        raise urllib.error.HTTPError(
            "http://127.0.0.1:18473/api/agent/heartbeat",
            403,
            "Forbidden",
            {},
            io.BytesIO(body),
        )

    monkeypatch.setattr(pa, "post_json", fake_post_json)
    monkeypatch.setattr(pa.time, "sleep", lambda _s: None)

    wd.heartbeat_loop()

    assert attempts[0] == expected_calls
    assert wd._clean_exit is True
    assert wd.enforcing is False
    assert wd._exam_started is False
    assert calls == ["flush", "stop", ("terminate", "session_denied")]


def test_clear_candidate_keep_evacuated_preserves_flag():
    sys.path.insert(0, str(ROOT / "backend"))
    from main_state import Presence

    pres = Presence()
    pres.set_evacuated("slot-evac", "ROLL01", True)
    pres.agent_seen("slot-evac", "ROLL01", {"os": "Windows"})
    pres.clear_candidate("slot-evac", "ROLL01", keep_evacuated=True)
    assert pres.is_evacuated("slot-evac", "ROLL01") is True
    assert pres.get("slot-evac", "ROLL01")["agent_online"] is False
    pres.clear_candidate("slot-evac", "ROLL01")
    assert pres.is_evacuated("slot-evac", "ROLL01") is False


def _isolate_detect_vm_env(monkeypatch, scsi_identifier=None, addrs_override=None):
    import winreg

    class FakeKey:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    fk_scsi = FakeKey()

    def f_open(key, sub_key, *args, **kwargs):
        if scsi_identifier is not None and "scsi port 0\\scsi bus 0\\target id 0\\logical unit id 0" in str(sub_key).lower():
            return fk_scsi
        raise FileNotFoundError(sub_key)

    def f_qval(key, name):
        if key is fk_scsi and name == "Identifier":
            return (scsi_identifier, 1)
        raise FileNotFoundError(name)

    monkeypatch.setattr(winreg, "OpenKey", f_open)
    monkeypatch.setattr(winreg, "QueryValueEx", f_qval)
    monkeypatch.setattr(pa.os.path, "exists", lambda _p: False)
    monkeypatch.setattr(pa.getpass, "getuser", lambda: "student")
    monkeypatch.setattr(pa.uuid, "getnode", lambda: 0x14CB19BCF5C4)
    monkeypatch.setattr(pa.kernel32, "CreateToolhelp32Snapshot", lambda *_a: -1)
    if addrs_override is not None:
        monkeypatch.setattr(pa.psutil, "net_if_addrs", addrs_override)
    else:
        monkeypatch.setattr(pa.psutil, "net_if_addrs", lambda: {})


@pytest.mark.skipif(sys.platform != "win32", reason="winreg SCSI probe is Windows-only")
def test_detect_vm_matches_space_padded_hyperv_scsi_identifier(monkeypatch):
    _isolate_detect_vm_env(monkeypatch, scsi_identifier="Msft    Virtual Disk    1.0")
    detected = pa.Watchdog._detect_vm()
    assert "Hyper-V Virtual Disk" in detected


@pytest.mark.skipif(sys.platform != "win32", reason="Windows _detect_vm NIC check")
def test_detect_vm_step11_filters_to_link_family(monkeypatch):
    link_fam = getattr(pa.psutil, "AF_LINK", None) or getattr(socket, "AF_PACKET", None)
    assert link_fam is not None

    _isolate_detect_vm_env(
        monkeypatch,
        addrs_override=lambda: {
            "fake_ip": [SimpleNamespace(family=socket.AF_INET6, address="0800:2711:2233::")],
        },
    )
    assert pa.Watchdog._detect_vm() == ""

    _isolate_detect_vm_env(
        monkeypatch,
        addrs_override=lambda: {
            "eth0": [SimpleNamespace(family=link_fam, address="08:00:27:11:22:33")],
        },
    )
    assert "VirtualBox Virtual NIC" in pa.Watchdog._detect_vm()
