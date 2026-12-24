from __future__ import annotations

import json
import logging
import os
import threading
import time
import uuid
from contextlib import contextmanager
from typing import Any, Dict, Iterator, List, Optional

logger = logging.getLogger(__name__)

_client_lock = threading.Lock()
_client: Any = None
_client_url: str = ""
_last_err_ts: float = 0.0


def _current_redis_url() -> str:
    return (os.environ.get("REDIS_URL") or "").strip()


def _mark_redis_failure(exc: Optional[BaseException] = None, url: str = "") -> None:
    if exc is not None and isinstance(exc, (json.JSONDecodeError, TypeError, ValueError)):
        return
    global _last_err_ts, _client_url, _client
    with _client_lock:
        _last_err_ts = time.monotonic()
        if url:
            _client_url = url
        _client = None


def get_redis_client() -> Any:
    global _client, _client_url, _last_err_ts
    url = _current_redis_url()
    if not url:
        return None
    if _client is not None and _client_url == url:
        return _client
    now = time.monotonic()
    if now - _last_err_ts < 10.0 and _client_url == url:
        return None
    with _client_lock:
        if _client is not None and _client_url == url:
            return _client
        if time.monotonic() - _last_err_ts < 10.0 and _client_url == url:
            return None
        try:
            import redis

            _client = redis.from_url(
                url,
                decode_responses=True,
                socket_connect_timeout=0.5,
                socket_timeout=0.5,
                retry_on_timeout=False,
            )
            _client_url = url
            return _client
        except Exception as exc:
            _last_err_ts = time.monotonic()
            _client_url = url
            logger.debug("Valkey client unavailable: %s", type(exc).__name__)
            return None


def reset_redis_client() -> None:
    global _client, _client_url, _last_err_ts
    with _client_lock:
        _client = None
        _client_url = ""
        _last_err_ts = 0.0


def job_set(kind: str, job_id: str, data: Dict[str, Any], ttl_seconds: int = 1800) -> bool:
    cli = get_redis_client()
    if cli is None:
        return False
    try:
        key = f"ep:job:{kind}:{job_id}"
        cli.setex(key, max(60, int(ttl_seconds)), json.dumps(data, default=str))
        return True
    except Exception as exc:
        _mark_redis_failure(exc)
        return False


def job_get(kind: str, job_id: str) -> Optional[Dict[str, Any]]:
    cli = get_redis_client()
    if cli is None:
        return None
    try:
        raw = cli.get(f"ep:job:{kind}:{job_id}")
        if not raw:
            return None
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        _mark_redis_failure()
        return None


def job_delete(kind: str, job_id: str) -> None:
    cli = get_redis_client()
    if cli is None:
        return
    try:
        cli.delete(f"ep:job:{kind}:{job_id}")
    except Exception as exc:
        _mark_redis_failure(exc)
        pass


def job_list(kind: str, max_items: int = 200) -> List[Dict[str, Any]]:
    cli = get_redis_client()
    if cli is None:
        return []
    out: List[Dict[str, Any]] = []
    try:
        pattern = f"ep:job:{kind}:*"
        for k in cli.scan_iter(match=pattern, count=100):
            if len(out) >= max_items:
                break
            raw = cli.get(k)
            if raw:
                try:
                    parsed = json.loads(raw)
                    if isinstance(parsed, dict):
                        out.append(parsed)
                except Exception:
                    pass
    except Exception as exc:
        _mark_redis_failure(exc)
        return []
    return out


def cache_gen_get(cache_key: str) -> Optional[int]:
    cli = get_redis_client()
    if cli is None:
        return None
    try:
        val = cli.get(f"ep:fcgen:{cache_key}")
        return int(val) if val is not None else 0
    except Exception:
        _mark_redis_failure()
        return None


def cache_gen_bump(cache_key: str) -> Optional[int]:
    cli = get_redis_client()
    if cli is None:
        return None
    try:
        pipe = cli.pipeline()
        rk = f"ep:fcgen:{cache_key}"
        pipe.incr(rk)
        pipe.expire(rk, 86400)
        return int(pipe.execute()[0])
    except Exception:
        _mark_redis_failure()
        return None


def presence_update(ns_sid: str, roll: str, fields: Dict[str, Any], ttl_seconds: int = 600) -> None:
    cli = get_redis_client()
    if cli is None:
        return
    try:
        rk = f"ep:pres:{ns_sid}:{roll}"
        mapping = {k: json.dumps(v) if isinstance(v, (dict, list, bool)) else str(v) for k, v in fields.items()}
        pipe = cli.pipeline()
        pipe.hset(rk, mapping=mapping)
        pipe.expire(rk, max(60, int(ttl_seconds)))
        pipe.execute()
    except Exception as exc:
        _mark_redis_failure(exc)
        pass


def presence_get(ns_sid: str, roll: str) -> Optional[Dict[str, Any]]:
    cli = get_redis_client()
    if cli is None:
        return None
    try:
        raw = cli.hgetall(f"ep:pres:{ns_sid}:{roll}")
        if not raw:
            return None
        decoded: Dict[str, Any] = {}
        for k, v in raw.items():
            if isinstance(v, str) and (v in ("true", "false") or (v[:1] in ("{", "[") and v[-1:] in ("}", "]"))):
                try:
                    decoded[k] = json.loads(v)
                    continue
                except Exception:
                    pass
            decoded[k] = v
        return decoded
    except Exception as exc:
        _mark_redis_failure(exc)
        return None


def presence_delete(ns_sid: str, roll: str) -> None:
    cli = get_redis_client()
    if cli is None:
        return
    try:
        cli.delete(f"ep:pres:{ns_sid}:{roll}")
    except Exception as exc:
        _mark_redis_failure(exc)
        pass


_RELEASE_LOCK_LUA = (
    "if redis.call('get', KEYS[1]) == ARGV[1] then "
    "return redis.call('del', KEYS[1]) else return 0 end"
)


@contextmanager
def candidate_lock(
    scope: str,
    tenant_id: str,
    slot_id: str,
    roll: str,
    ttl_seconds: float = 10.0,
    wait_seconds: float = 5.0,
) -> Iterator[bool]:
    cli = get_redis_client()
    if cli is None:
        yield False
        return
    rk = f"ep:lock:{scope}:{(tenant_id or 'default')}:{slot_id}:{(roll or '').upper()}"
    token = uuid.uuid4().hex
    ttl_ms = max(1000, int(ttl_seconds * 1000))
    deadline = time.monotonic() + max(0.5, float(wait_seconds))
    acquired = False
    try:
        while time.monotonic() < deadline:
            if cli.set(rk, token, nx=True, px=ttl_ms):
                acquired = True
                break
            time.sleep(0.02)
    except Exception as exc:
        _mark_redis_failure(exc)
        yield False
        return
    try:
        yield acquired
    finally:
        if acquired:
            try:
                cli.eval(_RELEASE_LOCK_LUA, 1, rk, token)
            except Exception:
                pass


def ticket_set(kind: str, token: str, payload: Dict[str, Any], ttl_seconds: int = 60) -> bool:
    cli = get_redis_client()
    if cli is None or not token:
        return False
    try:
        rk = f"ep:tkt:{kind}:{token}"
        cli.set(rk, json.dumps(payload), ex=max(5, int(ttl_seconds)))
        return True
    except Exception as exc:
        _mark_redis_failure(exc)
        return False


def ticket_pop(kind: str, token: str) -> Optional[Dict[str, Any]]:
    cli = get_redis_client()
    if cli is None or not token:
        return None
    rk = f"ep:tkt:{kind}:{token}"
    try:
        if hasattr(cli, "getdel"):
            raw = cli.getdel(rk)
        else:
            pipe = cli.pipeline()
            pipe.get(rk)
            pipe.delete(rk)
            raw = pipe.execute()[0]
        if not raw:
            return None
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else None
    except Exception as exc:
        _mark_redis_failure(exc)
        return None


def debounce_acquire(kind: str, key: str, ttl_seconds: int = 60) -> Optional[bool]:
    cli = get_redis_client()
    if cli is None or not key:
        return None
    rk = f"ep:dbnc:{kind}:{key}"
    try:
        return bool(cli.set(rk, "1", nx=True, ex=max(1, int(ttl_seconds))))
    except Exception as exc:
        _mark_redis_failure(exc)
        return None


def idle_touch(idle_key: str, now_ts: float, timeout_seconds: int) -> Optional[bool]:
    cli = get_redis_client()
    if cli is None or not idle_key:
        return None
    rk = f"ep:idle:{idle_key}"
    ttl = max(60, int(timeout_seconds) + 300)
    try:
        raw = cli.get(rk)
        if raw is not None:
            last_act = float(raw)
            if (now_ts - last_act) > timeout_seconds:
                cli.delete(rk)
                return False
        cli.set(rk, str(now_ts), ex=ttl)
        return True
    except Exception as exc:
        _mark_redis_failure(exc)
        return None


def idle_set(idle_key: str, now_ts: float, timeout_seconds: int) -> None:
    cli = get_redis_client()
    if cli is None or not idle_key:
        return
    try:
        cli.set(f"ep:idle:{idle_key}", str(now_ts), ex=max(60, int(timeout_seconds) + 300))
    except Exception as exc:
        _mark_redis_failure(exc)


def http_metric_record(status_code: int, duration_ms: float) -> None:
    cli = get_redis_client()
    if cli is None:
        return
    try:
        pipe = cli.pipeline()
        pipe.hincrby("ep:metrics:http", "total", 1)
        if 400 <= status_code < 500:
            pipe.hincrby("ep:metrics:http", "e4xx", 1)
        elif status_code >= 500:
            pipe.hincrby("ep:metrics:http", "e5xx", 1)
        pipe.hincrbyfloat("ep:metrics:http", "ms_sum", float(duration_ms))
        pipe.expire("ep:metrics:http", 86400)
        pipe.execute()
    except Exception as exc:
        _mark_redis_failure(exc)


def http_metrics_cluster_snapshot() -> Optional[Dict[str, Any]]:
    cli = get_redis_client()
    if cli is None:
        return None
    try:
        raw = cli.hgetall("ep:metrics:http")
        if not raw:
            return None
        total = int(float(raw.get("total") or 0))
        e4xx = int(float(raw.get("e4xx") or 0))
        e5xx = int(float(raw.get("e5xx") or 0))
        ms_sum = float(raw.get("ms_sum") or 0.0)
        return {
            "requests_total": total,
            "errors_4xx": e4xx,
            "errors_5xx": e5xx,
            "latency_ms_avg": round(ms_sum / total, 2) if total else 0.0,
        }
    except Exception as exc:
        _mark_redis_failure(exc)
        return None


def redis_health_status() -> Dict[str, Any]:
    url = _current_redis_url()
    if not url:
        return {"configured": False, "connected": False, "status": "not_configured"}
    cli = get_redis_client()
    if cli is None:
        return {"configured": True, "connected": False, "status": "unavailable"}
    try:
        pong = bool(cli.ping())
        return {"configured": True, "connected": pong, "status": "connected" if pong else "unavailable"}
    except Exception as exc:
        _mark_redis_failure(exc, url)
        return {"configured": True, "connected": False, "status": "unavailable"}
