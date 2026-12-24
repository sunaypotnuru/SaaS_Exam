"""
===============================================================================
EXAMPROCTOR — REAL-TIME EVENT HUB
===============================================================================
In-process publish/subscribe used by the WebSocket channels:
  * faculty subscribers receive anomalies, presence, status and submission
    events (optionally filtered by slot) the moment they happen;
  * student channels receive commands (lock, unlock, pause, time extension,
    broadcast messages, forced submit, session revoked).

publish_* functions are thread-safe: they may be called from FastAPI's worker
thread-pool (synchronous DB code) or from the event loop itself.
===============================================================================
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
import time
import uuid
from typing import Any, Dict, Optional, Set, Tuple

from database import utcnow

logger = logging.getLogger(__name__)
_REDIS_CHANNEL = os.environ.get("REDIS_EVENT_CHANNEL", "examproctor:events:v1").strip() or "examproctor:events:v1"


class _Subscriber:
    __slots__ = ("queue", "slot_id", "tenant_id")

    def __init__(self, slot_id: Optional[str], tenant_id: Optional[str] = None):
        self.queue: asyncio.Queue = asyncio.Queue(maxsize=1000)
        self.slot_id = slot_id
        self.tenant_id = str(tenant_id).strip() if tenant_id else None


class EventHub:
    def __init__(self):
        self.loop: Optional[asyncio.AbstractEventLoop] = None
        self._node_id: str = uuid.uuid4().hex
        self._faculty: Set[_Subscriber] = set()
        self._students: Dict[Tuple[str, str], Set[_Subscriber]] = {}
        self._lock = threading.Lock()
        self.dropped_events: int = 0
        self._redis_url: str = ""
        self._redis_pub: Any = None
        self._redis_pub_url: str = ""
        self._redis_pub_fail_until: float = 0.0
        self._redis_pub_lock = threading.Lock()
        self._redis_task: Optional[asyncio.Task] = None
        self._redis_ready: bool = False

    @staticmethod
    def _k(slot_id: str, roll: str) -> Tuple[str, str]:
        return (str(slot_id).strip(), (roll or "").strip().upper())

    def _effective_redis_url(self) -> str:
        if self._redis_url:
            return self._redis_url
        return (os.environ.get("REDIS_URL") or "").strip()

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop
        url = self._effective_redis_url()
        if url and (self._redis_task is None or self._redis_task.done()):
            try:
                self._redis_task = loop.create_task(self._redis_listen_loop())
            except Exception as exc:
                logger.warning("Valkey event listener unavailable, using in-memory hub: %s", exc)

    def _publish_redis_sync(self, target: str, payload: Dict[str, Any]) -> None:
        url = self._effective_redis_url()
        if not url:
            return
        now = time.monotonic()
        if now < self._redis_pub_fail_until:
            return
        envelope = json.dumps({"origin": self._node_id, "target": target, "payload": payload})
        with self._redis_pub_lock:
            if time.monotonic() < self._redis_pub_fail_until:
                return
            if self._redis_pub is None or self._redis_pub_url != url:
                try:
                    import redis

                    self._redis_pub = redis.from_url(
                        url,
                        decode_responses=True,
                        socket_connect_timeout=0.5,
                        socket_timeout=0.5,
                        retry_on_timeout=False,
                    )
                    self._redis_pub_url = url
                except Exception as exc:
                    self._redis_pub_fail_until = time.monotonic() + 10.0
                    logger.debug("Valkey client unavailable: %s", exc)
                    return
            client = self._redis_pub
        try:
            client.publish(_REDIS_CHANNEL, envelope)
        except Exception as exc:
            with self._redis_pub_lock:
                self._redis_pub = None
                self._redis_pub_fail_until = time.monotonic() + 10.0
            logger.debug("Valkey publish failed (local dispatch still delivered): %s", exc)

    def _publish_redis(self, target: str, payload: Dict[str, Any]) -> None:
        if not self._effective_redis_url():
            return
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            self._publish_redis_sync(target, payload)
            return
        running.run_in_executor(None, self._publish_redis_sync, target, payload)

    async def _redis_listen_loop(self) -> None:
        try:
            import redis.asyncio as aioredis
        except Exception:
            logger.info("REDIS_URL set but redis package not installed; using in-memory EventHub.")
            return
        backoff = 1.0
        while True:
            url = self._effective_redis_url()
            if not url:
                return
            pubsub = None
            client = None
            try:
                client = aioredis.from_url(url, decode_responses=True)
                pubsub = client.pubsub()
                await pubsub.subscribe(_REDIS_CHANNEL)
                self._redis_ready = True
                backoff = 1.0
                logger.info("EventHub subscribed to Valkey channel %s", _REDIS_CHANNEL)
                async for raw in pubsub.listen():
                    if not raw or raw.get("type") != "message":
                        continue
                    try:
                        env = json.loads(raw["data"])
                    except Exception:
                        continue
                    if env.get("origin") == self._node_id:
                        continue
                    target = env.get("target")
                    p = env.get("payload") or {}
                    if target == "faculty":
                        self._do_publish_faculty(p.get("msg") or {})
                    elif target == "student":
                        self._do_send_student(p.get("slot_id", ""), p.get("roll", ""), p.get("msg") or {})
                    elif target == "slot":
                        self._do_broadcast_slot(p.get("slot_id", ""), p.get("msg") or {})
                    elif target == "all":
                        msg = p.get("msg") or {}
                        with self._lock:
                            subs = [s for group in self._students.values() for s in group]
                        for sub in subs:
                            self._put(sub, msg)
            except asyncio.CancelledError:
                self._redis_ready = False
                raise
            except Exception as exc:
                self._redis_ready = False
                logger.warning("EventHub Valkey loop disconnected (retrying in %.1fs): %s", backoff, exc)
                await asyncio.sleep(backoff)
                backoff = min(10.0, backoff * 2.0)
            finally:
                try:
                    if pubsub is not None:
                        await pubsub.close()
                except Exception:
                    pass
                try:
                    if client is not None:
                        await client.aclose()
                except Exception:
                    pass

    # ---- subscription management (event-loop thread) -------------------------
    def subscribe_faculty(
        self, slot_id: Optional[str] = None, tenant_id: Optional[str] = None
    ) -> _Subscriber:
        clean_sid = str(slot_id).strip() if slot_id else None
        clean_tid = str(tenant_id).strip() if tenant_id else None
        sub = _Subscriber(clean_sid, clean_tid)
        with self._lock:
            self._faculty.add(sub)
        return sub

    def unsubscribe_faculty(self, sub: _Subscriber) -> None:
        with self._lock:
            self._faculty.discard(sub)

    def subscribe_student(
        self, slot_id: str, roll: str, tenant_id: Optional[str] = None
    ) -> _Subscriber:
        key = self._k(slot_id, roll)
        clean_tid = str(tenant_id).strip() if tenant_id else None
        sub = _Subscriber(key[0], clean_tid)
        with self._lock:
            self._students.setdefault(key, set()).add(sub)
        return sub

    def unsubscribe_student(self, slot_id: str, roll: str, sub: _Subscriber) -> None:
        key = self._k(slot_id, roll)
        with self._lock:
            subs = self._students.get(key)
            if subs:
                subs.discard(sub)
                if not subs:
                    self._students.pop(key, None)

    def student_connection_count(self, slot_id: str, roll: str) -> int:
        key = self._k(slot_id, roll)
        with self._lock:
            return len(self._students.get(key, ()))

    def connection_counts(self) -> Dict[str, int]:
        """Return aggregate active WebSocket counts (no PII)."""
        with self._lock:
            fac = len(self._faculty)
            stu = sum(len(s) for s in self._students.values())
        return {"faculty_ws": fac, "student_ws": stu, "total_ws": fac + stu}

    # ---- publishing -------------------------------------------------------------
    def _put(self, sub: _Subscriber, msg: Dict[str, Any]) -> None:
        try:
            sub.queue.put_nowait(msg)
        except asyncio.QueueFull:
            self.dropped_events += 1
            try:
                sub.queue.get_nowait()
                sub.queue.put_nowait(msg)
            except Exception:
                pass

    def _dispatch(self, fn, *args) -> None:
        if self.loop is None or self.loop.is_closed():
            return
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is self.loop:
            fn(*args)
        else:
            try:
                self.loop.call_soon_threadsafe(fn, *args)
            except RuntimeError:
                pass

    def _do_publish_faculty(self, msg: Dict[str, Any]) -> None:
        with self._lock:
            subs = list(self._faculty)
        msg_sid = str(msg.get("slot_id") or "").strip()
        msg_tid = str(msg.get("tenant_id") or "").strip()
        for sub in subs:
            if sub.tenant_id and msg_tid and sub.tenant_id != msg_tid:
                continue
            if sub.tenant_id and not msg_tid:
                # Tenant-scoped subscriber must never receive untagged cross-tenant broadcasts
                continue
            if sub.slot_id and sub.slot_id != msg_sid:
                continue
            self._put(sub, msg)

    def _do_send_student(self, slot_id: str, roll: str, msg: Dict[str, Any]) -> None:
        key = self._k(slot_id, roll)
        with self._lock:
            subs = list(self._students.get(key, ()))
        for sub in subs:
            self._put(sub, msg)

    def _do_broadcast_slot(self, slot_id: str, msg: Dict[str, Any]) -> None:
        clean_sid = str(slot_id).strip()
        msg_tid = str(msg.get("tenant_id") or "").strip()
        with self._lock:
            targets = list(
                {
                    s
                    for (sid, _), subs in self._students.items()
                    if sid == clean_sid
                    for s in subs
                    if (not s.tenant_id) or (bool(msg_tid) and s.tenant_id == msg_tid)
                }
            )
        for sub in targets:
            self._put(sub, msg)

    def _resolve_req_tid(self, explicit_tid: str = "") -> str:
        eff_tid = str(explicit_tid or "").strip()
        if not eff_tid:
            try:
                from tenant_context import _REQ_TENANT_ID

                eff_tid = str(_REQ_TENANT_ID.get("") or "").strip()
            except Exception:
                pass
        return eff_tid

    def publish_faculty(
        self, event: str, slot_id: str = "", tenant_id: str = "", **data: Any
    ) -> None:
        eff_tid = self._resolve_req_tid(str(tenant_id or data.get("tenant_id") or ""))
        msg = {**data, "event": event, "slot_id": slot_id, "tenant_id": eff_tid, "at": utcnow()}
        self._dispatch(self._do_publish_faculty, msg)
        self._publish_redis("faculty", {"msg": msg})

    def send_student(self, slot_id: str, roll: str, command: str, **data: Any) -> None:
        eff_tid = self._resolve_req_tid(str(data.get("tenant_id") or ""))
        msg = {**data, "type": command, "tenant_id": eff_tid, "at": utcnow()}
        self._dispatch(self._do_send_student, slot_id, roll, msg)
        self._publish_redis("student", {"slot_id": slot_id, "roll": roll, "msg": msg})

    def broadcast_slot(self, slot_id: str, command: str, **data: Any) -> None:
        eff_tid = self._resolve_req_tid(str(data.get("tenant_id") or ""))
        msg = {**data, "type": command, "tenant_id": eff_tid, "at": utcnow()}
        self._dispatch(self._do_broadcast_slot, slot_id, msg)
        self._publish_redis("slot", {"slot_id": slot_id, "msg": msg})

    async def broadcast_all(self, command: str, **data: Any) -> None:
        msg = {**data, "type": command, "at": utcnow()}
        with self._lock:
            subs = [s for group in self._students.values() for s in group]
        for sub in subs:
            self._put(sub, msg)
        self._publish_redis("all", {"msg": msg})


hub = EventHub()
