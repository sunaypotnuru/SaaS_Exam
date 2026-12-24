import asyncio
import base64
import pathlib
import sys
import types

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
AGENT = ROOT / "client_agent"
for _p in (str(BACKEND), str(AGENT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)


class _FakePipe:
    def __init__(self, store):
        self._store = store
        self._ops = []

    def hincrby(self, k, f, v):
        self._ops.append(("hincrby", k, f, v))
        return self

    def hincrbyfloat(self, k, f, v):
        self._ops.append(("hincrbyfloat", k, f, v))
        return self

    def expire(self, k, s):
        return self

    def execute(self):
        for op, k, f, v in self._ops:
            h = self._store.setdefault(k, {})
            if op == "hincrby":
                h[f] = int(h.get(f, 0)) + int(v)
            elif op == "hincrbyfloat":
                h[f] = float(h.get(f, 0.0)) + float(v)
        self._ops.clear()
        return []


class _FakeRedis:
    def __init__(self):
        self.kv = {}
        self.hashes = {}

    def get(self, k):
        return self.kv.get(k)

    def set(self, k, v, ex=None):
        self.kv[k] = str(v)
        return True

    def delete(self, k):
        self.kv.pop(k, None)
        return 1

    def pipeline(self):
        return _FakePipe(self.hashes)

    def hgetall(self, k):
        return {fk: str(fv) for fk, fv in self.hashes.get(k, {}).items()}


def test_rate_limiter_peek_and_get_count_use_redis():
    from security import RateLimiter

    rl = RateLimiter(limit=3, window=60)
    fake = _FakeRedis()
    rl._redis = fake
    assert rl.peek("u1") is True
    assert rl.get_count("u1") == 0
    fake.kv[rl._redis_key("u1")] = "2"
    assert rl.peek("u1") is True
    assert rl.get_count("u1") == 2
    fake.kv[rl._redis_key("u1")] = "3"
    assert rl.peek("u1") is False
    assert rl.get_count("u1") == 3


def test_shared_state_idle_and_http_metrics(monkeypatch):
    import shared_state

    fake = _FakeRedis()
    monkeypatch.setattr(shared_state, "get_redis_client", lambda: fake)
    shared_state.idle_set("plat|a@b.c|1", 1000.0, 600)
    assert shared_state.idle_touch("plat|a@b.c|1", 1200.0, 600) is True
    assert shared_state.idle_touch("plat|a@b.c|1", 2000.0, 600) is False
    assert shared_state.idle_touch("plat|new@b.c|1", 2000.0, 600) is True

    shared_state.http_metric_record(200, 12.5)
    shared_state.http_metric_record(404, 7.5)
    shared_state.http_metric_record(500, 40.0)
    snap = shared_state.http_metrics_cluster_snapshot()
    assert snap == {
        "requests_total": 3,
        "errors_4xx": 1,
        "errors_5xx": 1,
        "latency_ms_avg": 20.0,
    }


def test_event_hub_publish_redis_offloads_on_running_loop(monkeypatch):
    from events import EventHub

    hub = EventHub()
    called = []
    monkeypatch.setattr(hub, "_effective_redis_url", lambda: "redis://unit-test:6379/0")
    monkeypatch.setattr(hub, "_publish_redis_sync", lambda target, payload: called.append((target, payload)))

    async def _run():
        hub._publish_redis("faculty", {"event": "ping"})
        await asyncio.sleep(0.05)

    asyncio.run(_run())
    assert called == [("faculty", {"event": "ping"})]


def test_validate_profile_pic_b64_magic_bytes_and_mismatch():
    from exam_service import ServiceError, validate_profile_pic_b64

    assert validate_profile_pic_b64("") == ""

    png_1x1 = (
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    )
    ok_url = f"data:image/png;base64,{png_1x1}"
    assert validate_profile_pic_b64(ok_url) == ok_url

    with pytest.raises(ServiceError) as exc_mismatch:
        validate_profile_pic_b64(f"data:image/jpeg;base64,{png_1x1}")
    assert exc_mismatch.value.status == 400

    fake_png = base64.b64encode(b"not-an-image-at-all-bytes").decode("ascii")
    with pytest.raises(ServiceError) as exc_fake:
        validate_profile_pic_b64(f"data:image/png;base64,{fake_png}")
    assert exc_fake.value.status == 400


def test_rename_candidate_draft_sql_deletes_before_inserting():
    for rel in ("supabase_schema.sql", "migrations/010_rename_draft_fix.sql"):
        txt = (ROOT / rel).read_text(encoding="utf-8")
        idx = txt.index("FUNCTION public.rename_candidate_draft")
        body = txt[idx : idx + 1500]
        assert "old_prefix must not be empty" in body
        assert body.index("DELETE FROM public.code_drafts") < body.index("INSERT INTO public.code_drafts")


def test_client_agent_fixes_static_and_unit(monkeypatch):
    pa_src = (AGENT / "proctor_agent.py").read_text(encoding="utf-8")
    ws_src = (AGENT / "web_shell.py").read_text(encoding="utf-8")
    svc_src = (AGENT / "windows_service.py").read_text(encoding="utf-8")
    am_src = (AGENT / "app_main.py").read_text(encoding="utf-8")
    pd_src = (AGENT / "posix_daemon.py").read_text(encoding="utf-8")

    assert "link_fams" in pa_src and "AF_PACKET" in pa_src
    assert "link_fams" in ws_src and "import socket" in ws_src
    assert 'parts_low[-7] == "users"' in svc_src
    assert "_NoRedirectHandler" in am_src
    assert '"caller_pid": os.getpid()' in am_src
    assert 'req.get("caller_pid")' in pd_src

    import proctor_agent

    class _FakeAddr:
        def __init__(self, family, address):
            self.family = family
            self.address = address

    class _FakeStat:
        isup = True

    class _FakePsutil:
        AF_LINK = 17

        @staticmethod
        def net_if_stats():
            return {"eth0": _FakeStat()}

        @staticmethod
        def net_if_addrs():
            return {
                "eth0": [
                    _FakeAddr(2, "192.168.100.123"),
                    _FakeAddr(17, "AA:BB:CC:DD:EE:FF"),
                ]
            }

    monkeypatch.setattr(proctor_agent, "_HAVE_PSUTIL", True)
    monkeypatch.setattr(proctor_agent, "psutil", _FakePsutil)
    monkeypatch.setattr(proctor_agent, "_MAC_CACHE", None)
    assert proctor_agent.get_primary_mac_address() == "AA:BB:CC:DD:EE:FF"

    agent_dummy = types.SimpleNamespace(
        _offline_since=None,
        _offline_last_probe_ts=0.0,
        _offline_probe_count=0,
        _offline_restore_timeout=300.0,
    )
    fn = proctor_agent.Watchdog._handle_offline_heartbeat_failure
    assert fn(agent_dummy, 100.0) is False
    assert fn(agent_dummy, 110.0) is False
    assert fn(agent_dummy, 120.0) is False
    assert fn(agent_dummy, 500.0) is False


def test_main_ws_evacuate_filter_and_dpdp_scrub():
    main_src = (BACKEND / "main.py").read_text(encoding="utf-8")
    assert 'msg.get("type") in ("session_revoked", "evacuate_workstation")' in main_src
    assert "await run_in_threadpool(service.get_deleted_slot_acl, msg_sid)" in main_src
    assert "portal_lock_key = f\"portal|{req_tid}|{ident.upper()}\"" in main_src
    assert "except ServiceError as exc:" in main_src

    es_src = (BACKEND / "exam_service.py").read_text(encoding="utf-8")
    assert '"agent_info": {}' in es_src
    assert '"security_telemetry"' in es_src
    idx_dpdp = es_src.index("def anonymize_student_dpdp")
    dpdp_body = es_src[idx_dpdp : idx_dpdp + 4000]
    assert '"agent_info": {}' in dpdp_body
    assert 'repo.delete(\n                        "security_telemetry"' in dpdp_body

    idx_login = es_src.index("def student_portal_login")
    login_body = es_src[idx_login : idx_login + 1600]
    assert login_body.index("verify_password(") < login_body.index('is_active')


def test_prompt14_rpc_pillow_platform_asset_and_zero_invoice_guard(monkeypatch):
    from database import SupabaseBackend
    import public_site

    sb = SupabaseBackend("https://unit.test/rest/v1", "eyJhbGciOiJIUzI1NiJ9.e30.sig")
    seen = {}

    class _FakeResp:
        status_code = 200
        content = b'{"ok": true}'
        text = '{"ok": true}'

        def json(self):
            return {"ok": True}

    def _fake_post(url, json=None, headers=None, timeout=None):
        seen["url"] = url
        seen["json"] = json
        seen["headers"] = headers
        seen["timeout"] = timeout
        return _FakeResp()

    monkeypatch.setattr(sb.client, "post", _fake_post)
    out = sb._call_rpc("merge_mcq_response", {"p_slot_id": "s1"})
    assert out == {"ok": True}
    assert seen["url"] == "https://unit.test/rest/v1/rpc/merge_mcq_response"
    assert seen["json"] == {"p_slot_id": "s1"}

    png_1x1 = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    )
    assert public_site._detect_image_mime_and_size(png_1x1) == ("image/png", 1, 1)
    with pytest.raises(ValueError):
        public_site._detect_image_mime_and_size(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)

    url = public_site._platform_brand_asset_url("logo", "data:image/png;base64," + base64.b64encode(png_1x1).decode())
    assert url.startswith("/api/public/platform-asset/logo?v=")
    assert public_site._platform_brand_asset_url("favicon", "") == "/favicon.png"
    assert "ExamProctor desktop app" in (ROOT / "backend" / "public_site.py").read_text(encoding="utf-8")


