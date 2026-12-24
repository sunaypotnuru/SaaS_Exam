"""Targeted tests for macOS installer aliases, EventHub Redis fallback, and env-configurable scaling."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))


def test_macos_installer_arch_aliases():
    import main as m

    for alias, exp_os, exp_arch in (
        ("macos-intel", "macos", "x86_64"),
        ("macos-arm64", "macos", "arm64"),
        ("faculty-macos-intel", "faculty-macos", "x86_64"),
        ("faculty-macos-arm64", "faculty-macos", "arm64"),
    ):
        clean_os, _fmt, _fp = m._resolve_native_installer(alias, arch="", format="pkg")
        assert clean_os == exp_os, f"{alias} -> {clean_os} != {exp_os}"


def test_event_hub_tenant_isolation_and_redis_fallback():
    from events import EventHub

    async def _run():
        hub = EventHub()
        hub._redis_url = "redis://127.0.0.1:1/0"
        hub.bind_loop(asyncio.get_running_loop())
        sub_a = hub.subscribe_faculty(tenant_id="tenant-a")
        sub_b = hub.subscribe_faculty(tenant_id="tenant-b")
        hub.publish_faculty("telemetry", slot_id="slot-1", tenant_id="tenant-a", msg="only-a")
        hub.publish_faculty("telemetry", slot_id="slot-2", tenant_id="", msg="untagged")
        await asyncio.sleep(0.05)
        assert sub_a.queue.qsize() == 1
        assert sub_b.queue.qsize() == 0
        got = sub_a.queue.get_nowait()
        assert got["tenant_id"] == "tenant-a"
        assert got["msg"] == "only-a"
        if hub._redis_task is not None:
            hub._redis_task.cancel()
            try:
                await hub._redis_task
            except asyncio.CancelledError:
                pass

    asyncio.run(_run())


def test_docker_compose_cpu_mem_env_configurable():
    txt = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "${EXAM_SERVER_CPUS:-4.5}" in txt
    assert "${EXAM_SERVER_MEM_LIMIT:-6G}" in txt
    assert "${UVICORN_WORKERS:-3}" in txt
    assert "${MAX_CONCURRENT_PASSWORD_HASHES:-2}" in txt
    assert 'max-size: "10m"' in txt


def test_no_stale_ip_or_domain_in_runtime_code():
    targets = [
        ROOT / "backend" / "config.py",
        ROOT / "backend" / "main.py",
        ROOT / "backend" / "tenant_context.py",
        ROOT / "client_agent" / "app_main.py",
        ROOT / "docker-compose.yml",
    ]
    stale_ip = "10.0.11." + "154"
    stale_domain = "examproctor." + "in"
    for p in targets:
        content = p.read_text(encoding="utf-8")
        assert stale_ip not in content, f"Stale IP in {p}"
        assert stale_domain not in content, f"Stale domain in {p}"
