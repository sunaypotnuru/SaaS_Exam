"""
Runtime (in-memory) state shared by the API, WebSockets and the background
proctoring monitor: browser / agent presence per candidate.
"""

from __future__ import annotations

import threading
import time
from typing import Any, Dict, Optional, Tuple

from config import AGENT_TIMEOUT_SECONDS, HEARTBEAT_TIMEOUT_SECONDS

BOOT_TIME = time.time()


class Presence:
    def __init__(self):
        self._browser: Dict[Tuple[str, str], float] = {}
        self._browser_conns: Dict[Tuple[str, str], int] = {}
        self._agent: Dict[Tuple[str, str], float] = {}
        self._agent_info: Dict[Tuple[str, str], Dict[str, Any]] = {}
        self._evacuated: Dict[Tuple[str, str], bool] = {}
        self._browser_focus: Dict[Tuple[str, str], bool] = {}
        self._browser_visible: Dict[Tuple[str, str], bool] = {}
        self._browser_fs: Dict[Tuple[str, str], bool] = {}
        self._lock = threading.Lock()
        # last reported state, used by the monitor to emit transitions once
        self.reported_browser: Dict[Tuple[str, str], bool] = {}
        self.reported_agent: Dict[Tuple[str, str], bool] = {}
        self.monitor_last_tick: float = 0.0

    @staticmethod
    def _k(slot_id: str, roll: str, tenant_id: str = "") -> Tuple[str, str]:
        tid = str(tenant_id or "").strip()
        if not tid:
            try:
                from tenant_context import effective_tenant_id
                tid = effective_tenant_id()
            except Exception:
                tid = ""
        sid = str(slot_id).strip()
        ns_sid = f"{tid}|{sid}" if (tid and "|" not in sid) else sid
        return (ns_sid, (roll or "").strip().upper())

    def record_monitor_tick(self) -> None:
        self.monitor_last_tick = time.time()

    def get_reported_agent(self, slot_id: str, roll: str) -> Optional[bool]:
        with self._lock:
            return self.reported_agent.get(self._k(slot_id, roll))

    def set_reported_agent(self, slot_id: str, roll: str, val: bool) -> None:
        with self._lock:
            self.reported_agent[self._k(slot_id, roll)] = val

    def get_reported_browser(
        self, slot_id: str, roll: str, default: bool = True
    ) -> bool:
        with self._lock:
            return self.reported_browser.get(self._k(slot_id, roll), default)

    def set_reported_browser(self, slot_id: str, roll: str, val: bool) -> None:
        with self._lock:
            self.reported_browser[self._k(slot_id, roll)] = val

    def browser_seen(self, slot_id: str, roll: str) -> None:
        key = self._k(slot_id, roll)
        ts = time.time()
        with self._lock:
            self._browser[key] = ts
        self._sync_shared(key, {"b_ts": ts})

    def browser_heartbeat(
        self,
        slot_id: str,
        roll: str,
        focus: bool = True,
        visible: bool = True,
        fs: bool = True,
    ) -> None:
        key = self._k(slot_id, roll)
        ts = time.time()
        with self._lock:
            self._browser[key] = ts
            self._browser_focus[key] = bool(focus)
            self._browser_visible[key] = bool(visible)
            self._browser_fs[key] = bool(fs)
        self._sync_shared(key, {"b_ts": ts, "focus": bool(focus), "visible": bool(visible), "fs": bool(fs)})

    def _sync_shared(self, key: Tuple[str, str], fields: Dict[str, Any]) -> None:
        try:
            from shared_state import presence_update

            presence_update(key[0], key[1], fields, ttl_seconds=max(120, int(max(AGENT_TIMEOUT_SECONDS, HEARTBEAT_TIMEOUT_SECONDS) * 4)))
        except Exception:
            pass

    def browser_connected(self, slot_id: str, roll: str, delta: int) -> None:
        key = self._k(slot_id, roll)
        ts = time.time()
        with self._lock:
            if delta < 0 and key not in self._browser_conns and key not in self._browser:
                return
            self._browser_conns[key] = max(0, self._browser_conns.get(key, 0) + delta)
            if delta > 0 or self._browser.get(key, 0.0) > 0.0:
                self._browser[key] = ts
            cur = self._browser_conns[key]
        if delta > 0:
            self._sync_shared(key, {"b_ts": ts, "b_online": True})
        elif cur == 0:
            self._sync_shared(key, {"b_online": False})

    def init_offline(self, slot_id: str, roll: str) -> None:
        with self._lock:
            key = self._k(slot_id, roll)
            if key not in self._browser_conns:
                self._browser_conns[key] = 0
            if key not in self._browser:
                self._browser[key] = 0.0

    def agent_seen(self, slot_id: str, roll: str, info: Dict[str, Any]) -> None:
        key = self._k(slot_id, roll)
        ts = time.time()
        with self._lock:
            self._agent[key] = ts
            self._agent_info[key] = info
        self._sync_shared(key, {"a_ts": ts, "a_info": info or {}})

    def agent_gone(self, slot_id: str, roll: str) -> None:
        key = self._k(slot_id, roll)
        with self._lock:
            self._agent.pop(key, None)
            self._agent_info.pop(key, None)
            self.reported_agent.pop(key, None)
        self._sync_shared(key, {"a_ts": 0})

    def set_evacuated(self, slot_id: str, roll: str, val: bool) -> None:
        key = self._k(slot_id, roll)
        with self._lock:
            if val:
                self._evacuated[key] = True
            else:
                self._evacuated.pop(key, None)
        self._sync_shared(key, {"evac": bool(val)})

    def is_evacuated(self, slot_id: str, roll: str) -> bool:
        key = self._k(slot_id, roll)
        with self._lock:
            local = self._evacuated.get(key, False)
        if local:
            return True
        try:
            from shared_state import presence_get

            raw = presence_get(key[0], key[1])
            if raw and "evac" in raw:
                return str(raw["evac"]).lower() == "true"
        except Exception:
            pass
        return False

    def clear_candidate(self, slot_id: str, roll: str, keep_evacuated: bool = False) -> None:
        key = self._k(slot_id, roll)
        with self._lock:
            self._browser.pop(key, None)
            self._browser_conns.pop(key, None)
            self._browser_focus.pop(key, None)
            self._browser_visible.pop(key, None)
            self._browser_fs.pop(key, None)
            self._agent.pop(key, None)
            self._agent_info.pop(key, None)
            evac_active = bool(keep_evacuated and self._evacuated.get(key))
            if not evac_active:
                self._evacuated.pop(key, None)
            self.reported_browser.pop(key, None)
            self.reported_agent.pop(key, None)
        if evac_active:
            self._sync_shared(key, {"evac": True, "a_ts": 0, "b_online": False})
            return
        try:
            from shared_state import presence_delete

            presence_delete(key[0], key[1])
        except Exception:
            pass

    # Alias for backwards compatibility
    student_left = clear_candidate

    def clear_slot(self, slot_id: str, tenant_id: str = "") -> None:
        clean_sid = str(slot_id).strip()
        tid = str(tenant_id or "").strip()
        target_ns = f"{tid}|{clean_sid}" if (tid and "|" not in clean_sid) else ""
        with self._lock:
            keys_to_del = [
                k
                for k in (
                    set(self._browser.keys())
                    | set(self._agent.keys())
                    | set(self._browser_conns.keys())
                    | set(self._evacuated.keys())
                    | set(self.reported_browser.keys())
                    | set(self.reported_agent.keys())
                    | set(self._browser_focus.keys())
                    | set(self._browser_visible.keys())
                    | set(self._browser_fs.keys())
                    | set(self._agent_info.keys())
                )
                if (k[0] == target_ns if target_ns else (k[0] == clean_sid or k[0].split("|", 1)[-1] == clean_sid))
            ]
            for k in keys_to_del:
                self._browser.pop(k, None)
                self._browser_conns.pop(k, None)
                self._browser_focus.pop(k, None)
                self._browser_visible.pop(k, None)
                self._browser_fs.pop(k, None)
                self._agent.pop(k, None)
                self._agent_info.pop(k, None)
                self._evacuated.pop(k, None)
                self.reported_browser.pop(k, None)
                self.reported_agent.pop(k, None)

    def get(self, slot_id: str, roll: str) -> Dict[str, Any]:
        now = time.time()
        key = self._k(slot_id, roll)
        with self._lock:
            b = self._browser.get(key, 0)
            conns = self._browser_conns.get(key, 0)
            a = self._agent.get(key, 0)
            info = dict(self._agent_info.get(key) or {})
            evac = self._evacuated.get(key, False)
            focus = self._browser_focus.get(key, True)
            visible = self._browser_visible.get(key, True)
            fullscreen = self._browser_fs.get(key, True)
        try:
            import json as _json
            from shared_state import presence_get

            raw = presence_get(key[0], key[1])
            remote_online = False
            if raw:
                rb = float(raw.get("b_ts") or 0)
                if rb > b:
                    b = rb
                remote_online = str(raw.get("b_online") or "").lower() == "true"
                ra = float(raw.get("a_ts") or 0)
                if ra > a:
                    a = ra
                    if raw.get("a_info"):
                        info = _json.loads(raw["a_info"])
                if "evac" in raw and not evac:
                    evac = str(raw["evac"]).lower() == "true"
        except Exception:
            remote_online = False
        return {
            "browser_online": (conns > 0 or remote_online) and now - b < HEARTBEAT_TIMEOUT_SECONDS,
            "browser_last_seen": b or None,
            "agent_online": now - a < AGENT_TIMEOUT_SECONDS,
            "agent_last_seen": a or None,
            "agent_info": info,
            "is_evacuated": evac,
            "focus": focus,
            "visible": visible,
            "fullscreen": fullscreen,
        }

    def ws_conns_count(self, slot_id: str, roll: str) -> int:
        with self._lock:
            return self._browser_conns.get(self._k(slot_id, roll), 0)

    def online_count(self, slot_ids: Optional[Any] = None, tenant_id: str = "") -> int:
        now = time.time()
        tid = str(tenant_id or "").strip()
        if slot_ids is not None:
            allowed_raw = {str(s).strip() for s in slot_ids}
            allowed_ns = {
                f"{tid}|{s}" if (tid and "|" not in s) else s for s in allowed_raw
            }
        else:
            allowed_raw = None
            allowed_ns = None
        with self._lock:
            def _match(ns_sid: str) -> bool:
                if allowed_ns is None:
                    return (not tid) or ns_sid.startswith(f"{tid}|")
                if tid:
                    return ns_sid in allowed_ns
                return ns_sid in allowed_raw or ns_sid.split("|", 1)[-1] in allowed_raw
            return sum(
                1
                for k, t in self._browser.items()
                if _match(k[0])
                and self._browser_conns.get(k, 0) > 0
                and now - t < HEARTBEAT_TIMEOUT_SECONDS
            )

    def keys(self):
        with self._lock:
            return set(self._browser.keys()) | set(self._agent.keys())


presence = Presence()


# -----------------------------------------------------------------------------
# Aggregate in-process HTTP metrics (zero PII / tokens / emails)
# -----------------------------------------------------------------------------
from collections import deque

_http_metrics_lock = threading.Lock()
_http_requests_total = 0
_http_errors_4xx = 0
_http_errors_5xx = 0
_http_latency_ms_sum = 0.0
_http_latency_ms_max = 0.0
_http_latency_samples: deque = deque(maxlen=2048)


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = (len(sorted_vals) - 1) * pct
    lo = int(idx)
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = idx - lo
    return round(sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * frac, 2)


def record_http_metric(status_code: int, duration_ms: float) -> None:
    global _http_requests_total, _http_errors_4xx, _http_errors_5xx
    global _http_latency_ms_sum, _http_latency_ms_max
    with _http_metrics_lock:
        _http_requests_total += 1
        if 400 <= status_code < 500:
            _http_errors_4xx += 1
        elif status_code >= 500:
            _http_errors_5xx += 1
        _http_latency_ms_sum += duration_ms
        if duration_ms > _http_latency_ms_max:
            _http_latency_ms_max = duration_ms
        _http_latency_samples.append(float(duration_ms))
    try:
        from shared_state import http_metric_record

        http_metric_record(status_code, duration_ms)
    except Exception:
        pass


def get_http_metrics_snapshot() -> Dict[str, Any]:
    with _http_metrics_lock:
        total = _http_requests_total
        samples = sorted(_http_latency_samples)
        snap: Dict[str, Any] = {
            "requests_total": total,
            "errors_4xx": _http_errors_4xx,
            "errors_5xx": _http_errors_5xx,
            "latency_ms_avg": round(_http_latency_ms_sum / total, 2) if total else 0.0,
            "latency_ms_max": round(_http_latency_ms_max, 2),
            "latency_ms_p50": _percentile(samples, 0.50),
            "latency_ms_p95": _percentile(samples, 0.95),
            "latency_ms_p99": _percentile(samples, 0.99),
            "latency_sample_count": len(samples),
            "metrics_scope": "worker",
        }
    try:
        from shared_state import http_metrics_cluster_snapshot

        cluster = http_metrics_cluster_snapshot()
        if cluster is not None:
            snap["cluster"] = cluster
            snap["metrics_scope"] = "worker+cluster"
    except Exception:
        pass
    return snap
