import asyncio
import importlib.util
import os
import sqlite3
import sys
import time
from pathlib import Path
from unittest.mock import patch

import pytest

REPO = Path(__file__).resolve().parents[1]
BACKEND = REPO / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import events
import main_state
import security
import shared_state

_spec = importlib.util.spec_from_file_location(
    "reencrypt_slot_pins", REPO / "scripts" / "reencrypt_slot_pins.py"
)
_rot = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_rot)


def test_reencrypt_slot_pins_dry_run_upgrade_and_rotate(tmp_path):
    db_path = tmp_path / "pins.sqlite3"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE exam_slots (id TEXT PRIMARY KEY, entry_password TEXT, viva_password TEXT, viva_end_password TEXT, finish_password TEXT)"
    )
    old_key = _rot.derive_pin_key("OldSecretKey#2026")
    new_key = _rot.derive_pin_key("NewSecretKey#2027")
    old_enc_entry = _rot.encrypt_with_key("encEntry#1", old_key)
    conn.execute(
        "INSERT INTO exam_slots VALUES (?, ?, ?, ?, ?)",
        ("slot-plain", "plainEntry", "plainViva", "", "plainFin"),
    )
    conn.execute(
        "INSERT INTO exam_slots VALUES (?, ?, ?, ?, ?)",
        ("slot-enc", old_enc_entry, "NO_VIVA_1234", "", _rot.encrypt_with_key("encFin#1", old_key)),
    )
    conn.commit()
    conn.close()

    dry = _rot.run_sqlite(str(db_path), old_key, new_key, dry_run=True)
    assert dry == {"scanned": 2, "updated": 2, "plaintext_upgraded": 2, "rotated": 1}

    conn = sqlite3.connect(str(db_path))
    assert conn.execute("SELECT entry_password FROM exam_slots WHERE id='slot-plain'").fetchone()[0] == "plainEntry"
    conn.close()

    applied = _rot.run_sqlite(str(db_path), old_key, new_key, dry_run=False)
    assert applied == {"scanned": 2, "updated": 2, "plaintext_upgraded": 2, "rotated": 1}

    conn = sqlite3.connect(str(db_path))
    r1 = conn.execute("SELECT entry_password, viva_password, viva_end_password, finish_password FROM exam_slots WHERE id='slot-plain'").fetchone()
    r2 = conn.execute("SELECT entry_password, viva_password, viva_end_password, finish_password FROM exam_slots WHERE id='slot-enc'").fetchone()
    conn.close()

    assert r1[0].startswith("enc:v1:") and _rot.decrypt_with_key(r1[0], new_key) == "plainEntry"
    assert _rot.decrypt_with_key(r1[1], new_key) == "plainViva"
    assert r1[2] == ""
    assert _rot.decrypt_with_key(r1[3], new_key) == "plainFin"
    assert _rot.decrypt_with_key(r2[0], new_key) == "encEntry#1"
    assert _rot.decrypt_with_key(r2[1], new_key) == "NO_VIVA_1234"
    assert _rot.decrypt_with_key(r2[3], new_key) == "encFin#1"
    with pytest.raises(Exception):
        _rot.decrypt_with_key(r2[0], old_key)


def test_reencrypt_refuses_encrypted_without_old_key():
    old_key = _rot.derive_pin_key("Old#1")
    new_key = _rot.derive_pin_key("New#2")
    row = {"id": "s1", "entry_password": _rot.encrypt_with_key("abc", old_key)}
    with pytest.raises(ValueError, match="no old secret"):
        _rot.reencrypt_row_pins(row, None, new_key)


def test_valkey_multiworker_lockout_jobs_cache_presence_and_pubsub():
    url = os.environ.get("TEST_REDIS_URL", "").strip()
    if not url:
        pytest.skip("TEST_REDIS_URL not set")

    with patch.dict(os.environ, {"REDIS_URL": url}), patch.object(security, "REDIS_URL", url):
        shared_state.reset_redis_client()
        assert shared_state.get_redis_client() is not None

        key = f"P7LOCK-{time.time_ns()}"
        l1 = security.AccountLockout(max_failures=3, lockout_minutes=5)
        l2 = security.AccountLockout(max_failures=3, lockout_minutes=5)
        l1.clear_lockout(key)
        l1.record_failure(key)
        l2.record_failure(key)
        assert l1.is_locked(key) is False
        assert l2.get_failure_count(key) == 2
        l1.record_failure(key)
        assert l2.is_locked(key) is True
        assert l2.get_remaining_lockout_seconds(key) > 0
        l2.clear_lockout(key)
        assert l1.is_locked(key) is False

        jid = f"p7job-{time.time_ns()}"
        assert shared_state.job_set("eval", jid, {"job_id": jid, "status": "PROCESSING", "done": 1}) is True
        assert shared_state.job_get("eval", jid)["status"] == "PROCESSING"
        shared_state.job_delete("eval", jid)
        assert shared_state.job_get("eval", jid) is None

        ck = f"t1|p7prof-{time.time_ns()}@a.edu"
        g0 = shared_state.cache_gen_get(ck)
        g1 = shared_state.cache_gen_bump(ck)
        assert g1 == (g0 or 0) + 1
        assert shared_state.cache_gen_get(ck) == g1

        p1 = main_state.Presence()
        p2 = main_state.Presence()
        p1.set_evacuated("slot-p7", "R01", True)
        assert p2.is_evacuated("slot-p7", "R01") is True
        p1.browser_connected("slot-p7", "R01", 1)
        assert p2.get("slot-p7", "R01")["browser_online"] is True
        p1.clear_candidate("slot-p7", "R01")
        assert p2.is_evacuated("slot-p7", "R01") is False

        async def _pubsub_check():
            hub_a = events.EventHub()
            hub_b = events.EventHub()
            hub_a._redis_url = url
            hub_b._redis_url = url
            loop = asyncio.get_running_loop()
            hub_a.bind_loop(loop)
            hub_b.bind_loop(loop)
            for _ in range(30):
                if hub_a._redis_ready and hub_b._redis_ready:
                    break
                await asyncio.sleep(0.1)
            assert hub_a._redis_ready and hub_b._redis_ready
            sub_fac_c1 = hub_b.subscribe_faculty(slot_id="s-c1", tenant_id="tenant-c1")
            sub_fac_c2 = hub_b.subscribe_faculty(slot_id="s-c1", tenant_id="tenant-c2")
            sub_stu_c1 = hub_b.subscribe_student("s-c1", "R1", tenant_id="tenant-c1")
            sub_stu_c2 = hub_b.subscribe_student("s-c1", "R1", tenant_id="tenant-c2")

            hub_a.publish_faculty("candidate_changed", "s-c1", tenant_id="tenant-c1", roll="R1")
            hub_a.broadcast_slot("s-c1", "broadcast", tenant_id="tenant-c1", message="hello c1")

            msg_f = await asyncio.wait_for(sub_fac_c1.queue.get(), timeout=3.0)
            msg_s = await asyncio.wait_for(sub_stu_c1.queue.get(), timeout=3.0)
            assert msg_f["event"] == "candidate_changed" and msg_f["tenant_id"] == "tenant-c1"
            assert msg_s["type"] == "broadcast" and msg_s["message"] == "hello c1"
            assert sub_fac_c2.queue.empty()
            assert sub_stu_c2.queue.empty()

            hub_a._redis_task.cancel()
            hub_b._redis_task.cancel()
            await asyncio.gather(hub_a._redis_task, hub_b._redis_task, return_exceptions=True)

        asyncio.run(_pubsub_check())
        shared_state.reset_redis_client()
