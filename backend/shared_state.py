from __future__ import annotations

import json
import logging
import os
import threading
import time
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

_client_lock = threading.Lock()
_client: Any = None
_client_url: str = ""
_last_err_ts: float = 0.0


def _current_redis_url() -> str:
    return (os.environ.get("REDIS_URL") or "").strip()


def get_redis_client() -> Any:
    global _client, _client_url, _last_err_ts
    url = _current_redis_url()
    if not url:
        return None
    if _client is not None and _client_url == url:
        return _client
    now = time.monotonic()
    if now - _last_err_ts < 5.0 and _client_url == url:
        return None
    with _client_lock:
        if _client is not None and _client_url == url:
            return _client
        try:
            import redis

            _client = redis.from_url(
                url,
                decode_responses=True,
                socket_connect_timeout=1.5,
                socket_timeout=1.5,
            )
            _client_url = url
            return _client
        except Exception as exc:
            _last_err_ts = now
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
    except Exception:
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
        return None


def job_delete(kind: str, job_id: str) -> None:
    cli = get_redis_client()
    if cli is None:
        return
    try:
        cli.delete(f"ep:job:{kind}:{job_id}")
    except Exception:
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
    except Exception:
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
    except Exception:
        pass


def presence_get(ns_sid: str, roll: str) -> Optional[Dict[str, Any]]:
    cli = get_redis_client()
    if cli is None:
        return None
    try:
        raw = cli.hgetall(f"ep:pres:{ns_sid}:{roll}")
        if not raw:
            return None
        return raw
    except Exception:
        return None


def presence_delete(ns_sid: str, roll: str) -> None:
    cli = get_redis_client()
    if cli is None:
        return
    try:
        cli.delete(f"ep:pres:{ns_sid}:{roll}")
    except Exception:
        pass
