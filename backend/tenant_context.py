"""
===============================================================================
EXAMPROCTOR — OPTION B MULTI-TENANCY, BRANDING & BILLING CORE
===============================================================================
Centralizes:
  * Request-scoped ContextVars (`tenant_id`, `tenant_slug`, `is_platform`,
    `support_view_tenant_id`)
  * Strict Host-to-tenant resolution supporting `*.<base_domain>`,
    `admin.<base_domain>`, `*.sslip.io`, custom domains, and local fallback
  * TTL-cached tenant lookups with instant invalidation
  * Strict branding validation (logo, favicon, theme colors, login background)
    — allows PNG/JPEG/WebP data URLs or https:// URLs; rejects SVG/JS/HTML
  * Immutable semester billing ledger recorder & GST summary calculator
===============================================================================
"""

from __future__ import annotations

import contextvars
import json
import logging
import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from config import (
    ADMIN_SUBDOMAIN,
    ALLOWED_BASE_DOMAINS,
    BILLING_UNIT_PAISE,
    DEFAULT_SEMESTER_CODE,
    DEFAULT_TENANT_ID,
    GST_RATE_BPS,
    MULTI_TENANT_STRICT,
    RESERVED_TENANT_SLUGS,
    SINGLE_TENANT_FALLBACK_SLUG,
)
from database import ConflictError, DatabaseError, repo, utcnow
from entitlements import (
    effective_tenant_status,
    is_contract_expired,
    is_module_enabled,
    module_disabled_payload,
    parse_entitlements,
)

logger = logging.getLogger("examproctor.tenant")

# Request-scoped ContextVars (reset in middleware finally block)
_REQ_TENANT_ID: contextvars.ContextVar[str] = contextvars.ContextVar(
    "req_tenant_id", default=""
)
_REQ_TENANT_SLUG: contextvars.ContextVar[str] = contextvars.ContextVar(
    "req_tenant_slug", default=""
)
_REQ_IS_PLATFORM: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "req_is_platform", default=False
)
_REQ_SUPPORT_TENANT_ID: contextvars.ContextVar[str] = contextvars.ContextVar(
    "req_support_tenant_id", default=""
)

SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
SAFE_IMAGE_DATA_URL_RE = re.compile(
    r"^data:image/(?:png|jpeg|jpg|webp);base64,[A-Za-z0-9+/=\s]+$",
    re.IGNORECASE,
)
ALLOWED_THEME_KEYS = frozenset(
    {"primary", "primary_dark", "accent", "sidebar_bg", "surface_bg"}
)
ALLOWED_LOGIN_BG_MODES = frozenset({"default", "color", "image"})
ALLOWED_TENANT_STATUSES = frozenset({"ACTIVE", "GRACE", "READ_ONLY", "SUSPENDED"})
ALLOWED_PLAN_TYPES = frozenset({"PAYG", "SEAT_PACK"})

MAX_LOGO_URL_CHARS = 2_500_000
MAX_FAVICON_URL_CHARS = 500_000
MAX_LOGIN_BG_CHARS = 4_000_000  # Safely under FloodProtectionMiddleware 8 MB JSON cap

_tenant_cache_lock = threading.RLock()
_tenant_by_slug: Dict[str, Tuple[float, Optional[Dict[str, Any]]]] = {}
_tenant_by_id: Dict[str, Tuple[float, Optional[Dict[str, Any]]]] = {}
_tenant_by_domain: Dict[str, Tuple[float, Optional[Dict[str, Any]]]] = {}
_CACHE_TTL_S = 30.0
_CACHE_MAX_ENTRIES = 2048
_billing_locks_guard = threading.Lock()
_billing_locks: Dict[str, threading.Lock] = {}
_BILLING_LOCKS_MAX = 2048


def get_tenant_billing_lock(tenant_id: str) -> threading.Lock:
    tid = (tenant_id or DEFAULT_TENANT_ID).strip()
    with _billing_locks_guard:
        lk = _billing_locks.get(tid)
        if lk is None:
            if len(_billing_locks) >= _BILLING_LOCKS_MAX:
                for k, existing in list(_billing_locks.items()):
                    if not existing.locked():
                        _billing_locks.pop(k, None)
                        if len(_billing_locks) < _BILLING_LOCKS_MAX:
                            break
            lk = threading.Lock()
            _billing_locks[tid] = lk
        return lk


def current_tenant_id() -> str:
    return _REQ_TENANT_ID.get("") or DEFAULT_TENANT_ID


def current_tenant_id_strict() -> str:
    return _REQ_TENANT_ID.get("")


def current_tenant_slug() -> str:
    return _REQ_TENANT_SLUG.get("") or SINGLE_TENANT_FALLBACK_SLUG


def is_platform_context() -> bool:
    return bool(_REQ_IS_PLATFORM.get(False))


def current_support_tenant_id() -> str:
    return _REQ_SUPPORT_TENANT_ID.get("")


def effective_tenant_id() -> str:
    """For read paths: target tenant when in audited Support View, else active tenant."""
    sv = _REQ_SUPPORT_TENANT_ID.get("")
    if sv:
        return sv
    return _REQ_TENANT_ID.get("") or DEFAULT_TENANT_ID


def set_request_context(
    *,
    tenant_id: str = "",
    tenant_slug: str = "",
    is_platform: bool = False,
    support_view_tenant_id: str = "",
) -> Tuple[Any, Any, Any, Any]:
    return (
        _REQ_TENANT_ID.set(tenant_id or ""),
        _REQ_TENANT_SLUG.set(tenant_slug or ""),
        _REQ_IS_PLATFORM.set(bool(is_platform)),
        _REQ_SUPPORT_TENANT_ID.set(support_view_tenant_id or ""),
    )


def reset_request_context(tokens: Tuple[Any, Any, Any, Any]) -> None:
    t_id, t_slug, t_plat, t_sup = tokens
    _REQ_TENANT_ID.reset(t_id)
    _REQ_TENANT_SLUG.reset(t_slug)
    _REQ_IS_PLATFORM.reset(t_plat)
    _REQ_SUPPORT_TENANT_ID.reset(t_sup)


def is_valid_tenant_slug(slug: str) -> bool:
    clean = (slug or "").strip().lower()
    return bool(clean and SLUG_RE.match(clean) and clean not in RESERVED_TENANT_SLUGS)


_tenant_cache_epoch: int = 0
_tenant_remote_epoch: Optional[int] = None


def _sync_remote_tenant_epoch() -> None:
    global _tenant_remote_epoch, _tenant_cache_epoch
    try:
        import shared_state

        remote = shared_state.cache_gen_get("__tenant__")
    except Exception:
        remote = None
    if remote is None:
        return
    with _tenant_cache_lock:
        if _tenant_remote_epoch is None:
            _tenant_remote_epoch = remote
        elif remote != _tenant_remote_epoch:
            _tenant_remote_epoch = remote
            _tenant_cache_epoch += 1
            _tenant_by_id.clear()
            _tenant_by_slug.clear()
            _tenant_by_domain.clear()


def invalidate_tenant_cache(tenant_id: str = "", slug: str = "") -> None:
    global _tenant_cache_epoch, _tenant_remote_epoch
    with _tenant_cache_lock:
        _tenant_cache_epoch += 1
        if tenant_id:
            _tenant_by_id.pop(tenant_id, None)
        if slug:
            _tenant_by_slug.pop(slug.lower(), None)
        if not tenant_id and not slug:
            _tenant_by_id.clear()
            _tenant_by_slug.clear()
            _tenant_by_domain.clear()
        else:
            _tenant_by_domain.clear()
    try:
        import shared_state

        bumped = shared_state.cache_gen_bump("__tenant__")
        if bumped is not None:
            with _tenant_cache_lock:
                _tenant_remote_epoch = bumped
    except Exception:
        pass


def get_tenant_by_id(tenant_id: str) -> Optional[Dict[str, Any]]:
    tid = (tenant_id or "").strip()
    if not tid:
        return None
    _sync_remote_tenant_epoch()
    now = time.monotonic()
    with _tenant_cache_lock:
        hit = _tenant_by_id.get(tid)
        if hit and (now - hit[0]) < _CACHE_TTL_S:
            return dict(hit[1]) if hit[1] else None
        epoch = _tenant_cache_epoch
    rows = repo.select("tenants", {"id": tid}, limit=1)
    row = dict(rows[0]) if rows else None
    with _tenant_cache_lock:
        if _tenant_cache_epoch == epoch:
            if len(_tenant_by_id) >= _CACHE_MAX_ENTRIES:
                _tenant_by_id.clear()
            _tenant_by_id[tid] = (now, row)
            if row and row.get("slug"):
                _tenant_by_slug[str(row["slug"]).lower()] = (now, row)
    return dict(row) if row else None


def get_tenant_by_slug(slug: str) -> Optional[Dict[str, Any]]:
    clean = (slug or "").strip().lower()
    if not clean:
        return None
    _sync_remote_tenant_epoch()
    now = time.monotonic()
    with _tenant_cache_lock:
        hit = _tenant_by_slug.get(clean)
        if hit and (now - hit[0]) < _CACHE_TTL_S:
            return dict(hit[1]) if hit[1] else None
        epoch = _tenant_cache_epoch
    rows = repo.select("tenants", {"slug": clean}, limit=1)
    row = dict(rows[0]) if rows else None
    with _tenant_cache_lock:
        if _tenant_cache_epoch == epoch:
            if len(_tenant_by_slug) >= _CACHE_MAX_ENTRIES:
                _tenant_by_slug.clear()
            _tenant_by_slug[clean] = (now, row)
            if row and row.get("id"):
                _tenant_by_id[str(row["id"])] = (now, row)
    return dict(row) if row else None


def get_tenant_by_custom_domain(hostname: str) -> Optional[Dict[str, Any]]:
    clean = (hostname or "").strip().lower()
    if not clean:
        return None
    _sync_remote_tenant_epoch()
    now = time.monotonic()
    with _tenant_cache_lock:
        hit = _tenant_by_domain.get(clean)
        if hit and (now - hit[0]) < _CACHE_TTL_S:
            return dict(hit[1]) if hit[1] else None
        epoch = _tenant_cache_epoch
    rows = repo.select("tenants", {"custom_domain": clean}, limit=1)
    row = dict(rows[0]) if rows else None
    with _tenant_cache_lock:
        if _tenant_cache_epoch == epoch:
            if len(_tenant_by_domain) >= _CACHE_MAX_ENTRIES:
                _tenant_by_domain.clear()
            _tenant_by_domain[clean] = (now, row)
    return dict(row) if row else None


def strip_port(host_header: str) -> str:
    raw = (host_header or "").strip().lower()
    if not raw:
        return ""
    if raw.startswith("["):
        end = raw.find("]")
        return raw[: end + 1] if end != -1 else raw
    return raw.split(":", 1)[0].rstrip(".")


def _is_ip_or_local(hostname: str) -> bool:
    if hostname in ("localhost", "127.0.0.1", "[::1]", "::1", "testserver"):
        return True
    if re.match(r"^\d{1,3}(?:\.\d{1,3}){3}$", hostname):
        return True
    return False


def _match_subdomain_for_bases(hostname: str, bases: List[str]) -> Optional[str]:
    """Return single-label subdomain if hostname matches `<label>.<base>`, else None."""
    for base in bases:
        b = base.strip().lower().strip(".")
        if not b:
            continue
        suffix = f".{b}"
        if hostname.endswith(suffix):
            sub = hostname[: -len(suffix)]
            if "." in sub or not sub:
                # Reject nested multi-level subdomains or empty label
                return ""
            return sub
    return None


def is_private_or_lan_host(hostname: str) -> bool:
    h = strip_port(hostname)
    if not h:
        return True
    if h in ("localhost", "127.0.0.1", "[::1]", "::1", "testserver"):
        return True
    if h.endswith((".sslip.io", ".nip.io", ".local", ".test", ".example", ".internal")):
        return True
    if h.startswith("[") and h.endswith("]"):
        h = h[1:-1]
    import ipaddress

    try:
        ip = ipaddress.ip_address(h)
        return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
    except ValueError:
        return False


def _is_bare_public_ip_or_local(hostname: str) -> bool:
    if hostname in ("localhost", "127.0.0.1", "[::1]", "::1"):
        return True
    if re.match(r"^\d{1,3}(?:\.\d{1,3}){3}$", hostname):
        return True
    return False


def resolve_host(host_header: str) -> Tuple[str, Optional[Dict[str, Any]], str]:
    hostname = strip_port(host_header)
    if not hostname:
        if not MULTI_TENANT_STRICT:
            t = get_tenant_by_slug(SINGLE_TENANT_FALLBACK_SLUG) or get_tenant_by_id(DEFAULT_TENANT_ID)
            if t:
                return "tenant", t, ""
        return "not_found", None, "Missing Host header."

    candidate_bases = list(ALLOWED_BASE_DOMAINS)
    if (not MULTI_TENANT_STRICT) and ".sslip.io" in hostname and hostname.endswith(".sslip.io"):
        parts = hostname.split(".")
        if (
            len(parts) >= 7
            and parts[-2:] == ["sslip", "io"]
            and all(p.isascii() and p.isdigit() and 0 <= int(p) <= 255 for p in parts[-6:-2])
        ):
            if len(parts) > 7:
                return "not_found", None, "Nested or invalid subdomain."
            sslip_base = ".".join(parts[1:])
            if sslip_base not in candidate_bases:
                candidate_bases.append(sslip_base)

    for base in candidate_bases:
        b = base.strip().lower().strip(".")
        if b and (hostname == b or hostname == f"www.{b}"):
            return "public", None, ""

    sub = _match_subdomain_for_bases(hostname, candidate_bases)
    if sub is not None:
        if not sub:
            return "not_found", None, "Nested or invalid subdomain."
        if sub == ADMIN_SUBDOMAIN:
            return "platform", None, ""
        if not SLUG_RE.match(sub) or sub in RESERVED_TENANT_SLUGS:
            return "not_found", None, f"Reserved or invalid tenant subdomain '{sub}'."
        tenant = get_tenant_by_slug(sub)
        if not tenant:
            return "not_found", None, f"No institution registered for subdomain '{sub}'."
        return "tenant", tenant, ""

    if not _is_ip_or_local(hostname):
        custom = get_tenant_by_custom_domain(hostname)
        if custom:
            return "tenant", custom, ""
        if MULTI_TENANT_STRICT:
            return "not_found", None, f"Unknown host '{hostname}'."

    if MULTI_TENANT_STRICT and _is_bare_public_ip_or_local(hostname):
        return "public", None, ""

    if not MULTI_TENANT_STRICT:
        tenant = get_tenant_by_slug(SINGLE_TENANT_FALLBACK_SLUG) or get_tenant_by_id(DEFAULT_TENANT_ID)
        if tenant:
            return "tenant", tenant, ""
        return "not_found", None, "Default tenant is not configured."

    return "not_found", None, f"Host '{hostname}' is not bound to any tenant."


# -----------------------------------------------------------------------------
# Strict Branding & Login Background Validation
# -----------------------------------------------------------------------------
def validate_safe_image_url(
    raw: Any, field_name: str, max_chars: int
) -> str:
    """Allow strictly PNG/JPEG/WebP data URLs or https:// URLs. Reject SVG/JS/HTML."""
    val = str(raw or "").strip()
    if not val:
        return ""
    if len(val) > max_chars:
        mb = round(max_chars / 1_000_000, 1)
        raise ValueError(f"{field_name} exceeds maximum allowed size ({mb} MB encoded).")
    low = val.lower()
    url_path = low.split("?", 1)[0].split("#", 1)[0]
    if low.startswith(("javascript:", "vbscript:", "data:text/", "data:image/svg")) or (
        low.startswith("https://") and url_path.endswith(".svg")
    ):
        raise ValueError(f"{field_name} must be a PNG, JPEG, WebP image or https:// URL (SVG/script prohibited).")
    if low.startswith("data:"):
        if not SAFE_IMAGE_DATA_URL_RE.match(val):
            raise ValueError(f"{field_name} must be a base64 PNG, JPEG, or WebP data URL.")
        return re.sub(r"\s+", "", val)
    if low.startswith("https://"):
        if any(ch in val for ch in ('"', "'", "<", ">", "\r", "\n", "\x00")):
            raise ValueError(f"{field_name} contains disallowed characters.")
        authority = val[8:].split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
        if "@" in authority:
            raise ValueError(f"{field_name} must not contain embedded URL credentials.")
        return val
    # Allow relative safe static path (e.g. /uai-logo.jpg) without traversal
    if val.startswith("/") and not val.startswith("//") and ".." not in val and not any(ch in val for ch in ('"', "'", "<", ">")):
        return val
    raise ValueError(f"{field_name} must be a PNG/JPEG/WebP data URL or https:// URL.")


def validate_hex_color(raw: Any, field_name: str) -> str:
    val = str(raw or "").strip()
    if not val:
        return ""
    if not HEX_COLOR_RE.match(val):
        raise ValueError(f"{field_name} must be a valid 6-digit hex color (e.g. #0F172A).")
    return val.upper()


def validate_theme_colors(raw: Any) -> Dict[str, str]:
    if not raw:
        return {}
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except Exception as exc:
            raise ValueError("theme_colors must be valid JSON object.") from exc
    if not isinstance(raw, dict):
        raise ValueError("theme_colors must be an object.")
    out: Dict[str, str] = {}
    for k, v in raw.items():
        if k not in ALLOWED_THEME_KEYS:
            continue
        clean_v = validate_hex_color(v, f"theme_colors.{k}")
        if clean_v:
            out[k] = clean_v
    return out


def validate_branding_patch(data: Dict[str, Any], current: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    if "display_name" in data or "institution_name" in data:
        raw_name = data.get("display_name") if "display_name" in data else data.get("institution_name")
        clean_dn = str(raw_name or "").strip()[:120]
        if not clean_dn:
            raise ValueError("display_name cannot be empty.")
        out["display_name"] = clean_dn
    if "portal_title" in data:
        out["portal_title"] = str(data.get("portal_title") or "").strip()[:120] or "Online Examination System"
    if "short_name" in data:
        out["short_name"] = str(data.get("short_name") or "").strip()[:20] or "EXAM"
    if "logo_url" in data:
        out["logo_url"] = validate_safe_image_url(data.get("logo_url"), "logo_url", MAX_LOGO_URL_CHARS)
    if "favicon_url" in data:
        out["favicon_url"] = validate_safe_image_url(data.get("favicon_url"), "favicon_url", MAX_FAVICON_URL_CHARS)
    if "theme_colors" in data:
        out["theme_colors"] = validate_theme_colors(data.get("theme_colors"))
    if "login_bg_mode" in data:
        mode = str(data.get("login_bg_mode") or "default").strip().lower()
        if mode not in ALLOWED_LOGIN_BG_MODES:
            raise ValueError("login_bg_mode must be 'default', 'color', or 'image'.")
        out["login_bg_mode"] = mode
    if "login_bg_url" in data:
        out["login_bg_url"] = validate_safe_image_url(data.get("login_bg_url"), "login_bg_url", MAX_LOGIN_BG_CHARS)
    if "login_bg_color" in data:
        out["login_bg_color"] = validate_hex_color(data.get("login_bg_color"), "login_bg_color")

    # Enforce consistency when mode is switched
    eff_mode = out.get("login_bg_mode", current.get("login_bg_mode") or "default")
    if eff_mode == "image":
        eff_url = out.get("login_bg_url", current.get("login_bg_url") or "")
        if not eff_url:
            raise ValueError("login_bg_url is required when login_bg_mode is 'image'.")
    elif eff_mode == "color":
        eff_col = out.get("login_bg_color", current.get("login_bg_color") or "")
        if not eff_col:
            raise ValueError("login_bg_color is required when login_bg_mode is 'color'.")
    return out


def format_public_branding(tenant: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Strictly public display-only branding payload for unauthenticated login/portal shells.
    NEVER leaks GSTIN, PAN, TAN, internal_notes, contact emails/phones, addresses, or MOU refs.
    Respects `custom_branding` and `custom_login_bg` entitlements at serve time.
    """
    t = tenant or {}
    feats = parse_entitlements(t.get("entitlements"), default_if_empty=True)
    allow_brand = bool(feats.get("custom_branding", True))
    allow_bg = bool(feats.get("custom_login_bg", True))
    theme = t.get("theme_colors") or {}
    if isinstance(theme, str):
        try:
            theme = json.loads(theme)
        except Exception:
            theme = {}
    return {
        "tenant_id": t.get("id") or DEFAULT_TENANT_ID,
        "slug": t.get("slug") or SINGLE_TENANT_FALLBACK_SLUG,
        "institution_name": t.get("display_name") or "",
        "display_name": t.get("display_name") or "",
        "portal_title": t.get("portal_title") or "Online Examination System",
        "short_name": t.get("short_name") or "EXAM",
        "logo_url": (t.get("logo_url") or "") if allow_brand else "",
        "favicon_url": (t.get("favicon_url") or "") if allow_brand else "",
        "theme_colors": (theme if isinstance(theme, dict) else {}) if allow_brand else {},
        "login_bg_mode": (t.get("login_bg_mode") or "default") if allow_bg else "default",
        "login_bg_url": (t.get("login_bg_url") or "") if allow_bg else "",
        "login_bg_color": (t.get("login_bg_color") or "") if allow_bg else "",
        "status": effective_tenant_status(t),
        "raw_status": t.get("status") or "ACTIVE",
        "contract_expired": is_contract_expired(t),
        "active_semester_code": t.get("active_semester_code") or DEFAULT_SEMESTER_CODE,
        "features": feats,
        **_turnstile_pub(),
    }


def _turnstile_pub() -> Dict[str, Any]:
    try:
        from turnstile import public_turnstile_config

        return public_turnstile_config()
    except Exception as exc:
        logger.warning("Turnstile config lookup failed: %s", exc)
        return {"turnstile_enabled": False, "turnstile_site_key": ""}


def check_entitlement(tenant_id_or_row: Any, key: str) -> Tuple[bool, Optional[Dict[str, Any]]]:
    """Return (allowed, error_payload) for a tenant module entitlement check (fail-closed)."""
    tenant = (
        tenant_id_or_row
        if isinstance(tenant_id_or_row, dict)
        else get_tenant_by_id(str(tenant_id_or_row or effective_tenant_id()))
    )
    if not tenant:
        return False, module_disabled_payload(key)
    if is_module_enabled(tenant, key):
        return True, None
    return False, module_disabled_payload(key)


def check_student_directory_quota(tenant_id: str, adding_count: int = 1) -> Tuple[bool, str]:
    tenant = get_tenant_by_id(tenant_id)
    if not tenant:
        return True, ""
    lim = tenant.get("max_students")
    if lim is None:
        return True, ""
    try:
        lim_int = int(lim)
    except (TypeError, ValueError):
        return True, ""
    used = repo.count("academic_students", {"tenant_id": tenant_id, "is_active": True})
    if used + max(1, adding_count) > lim_int:
        return (
            False,
            f"Institution student limit ({lim_int} active students; currently {used}) would be exceeded. "
            "Contact the platform administrator to raise max_students.",
        )
    return True, ""


def check_faculty_directory_quota(tenant_id: str, adding_count: int = 1) -> Tuple[bool, str]:
    tenant = get_tenant_by_id(tenant_id)
    if not tenant:
        return True, ""
    lim = tenant.get("max_faculty")
    if lim is None:
        return True, ""
    try:
        lim_int = int(lim)
    except (TypeError, ValueError):
        return True, ""
    used = repo.count("faculty_users", {"tenant_id": tenant_id, "is_active": True})
    if used + max(1, adding_count) > lim_int:
        return (
            False,
            f"Institution faculty/staff limit ({lim_int} active accounts; currently {used}) would be exceeded. "
            "Contact the platform administrator to raise max_faculty.",
        )
    return True, ""


def check_concurrent_candidate_quota(
    tenant_id: str, slot: Dict[str, Any], cand: Dict[str, Any]
) -> Tuple[bool, str]:
    tenant = get_tenant_by_id(tenant_id)
    if not tenant or slot.get("is_test") or tenant.get("is_sandbox"):
        return True, ""
    lim = tenant.get("max_concurrent_candidates")
    if lim is None:
        return True, ""
    try:
        lim_int = int(lim)
    except (TypeError, ValueError):
        return True, ""
    if str(cand.get("status") or "").upper() == "ACTIVE":
        return True, ""
    active_now = repo.count("candidates", {"tenant_id": tenant_id, "status": "ACTIVE"})
    if active_now >= lim_int:
        return (
            False,
            f"Institution concurrent candidate limit ({lim_int} active exam takers) has been reached. "
            "Please wait for an active session to finish or contact the platform administrator.",
        )
    return True, ""


# -----------------------------------------------------------------------------
# Per-Tenant Storage Quota (cached 15s for efficiency)
# -----------------------------------------------------------------------------
_storage_cache: Dict[str, Tuple[float, int]] = {}
_storage_cache_lock = threading.Lock()
_STORAGE_CACHE_TTL_S = 15.0


def invalidate_storage_cache(tenant_id: str = "") -> None:
    with _storage_cache_lock:
        if tenant_id:
            _storage_cache.pop(tenant_id, None)
        else:
            _storage_cache.clear()


def _dir_size_bytes(path: Path) -> int:
    total = 0
    if not path.is_dir():
        return 0
    for root, _dirs, files in os.walk(path):
        for fname in files:
            fpath = os.path.join(root, fname)
            try:
                if not os.path.islink(fpath):
                    total += os.path.getsize(fpath)
            except OSError:
                continue
    return total


def get_tenant_storage_bytes(tenant_id: str, *, force: bool = False) -> int:
    """Compute approximate tenant storage usage across workspaces, snapshots, manifests, and branding blobs."""
    tid = (tenant_id or "").strip()
    if not tid:
        return 0
    now = time.monotonic()
    if not force:
        with _storage_cache_lock:
            hit = _storage_cache.get(tid)
            if hit and (now - hit[0]) < _STORAGE_CACHE_TTL_S:
                return hit[1]
    from config import DATA_DIR, WORKSPACES_DIR

    safe_tid = re.sub(r"[^A-Za-z0-9._\-]", "_", tid)[:128]
    total = 0
    for base in (WORKSPACES_DIR, DATA_DIR / "snapshots", WORKSPACES_DIR / ".manifests", DATA_DIR / ".manifests"):
        total += _dir_size_bytes(base / safe_tid)
        if safe_tid != tid:
            total += _dir_size_bytes(base / tid)
    tenant = get_tenant_by_id(tid) or {}
    for bkey in ("logo_url", "favicon_url", "login_bg_url"):
        val = str(tenant.get(bkey) or "")
        if val.startswith("data:"):
            total += len(val.encode("utf-8", errors="ignore"))
    db_scan_ok = True
    try:
        from database import repo as _repo

        def _sum_cols(table: str, cols: str, keys: tuple) -> int:
            subtotal = 0
            offset = 0
            page = 1000
            while True:
                batch = _repo.select(table, {"tenant_id": tid}, columns=cols, limit=page, offset=offset) or []
                for row in batch:
                    for k in keys:
                        val = row.get(k)
                        if val:
                            subtotal += len(str(val).encode("utf-8", errors="ignore"))
                if len(batch) < page:
                    break
                offset += page
            return subtotal

        total += _sum_cols("candidates", "first_snapshot_b64,latest_snapshot_b64", ("first_snapshot_b64", "latest_snapshot_b64"))
        total += _sum_cols("academic_students", "profile_pic_b64", ("profile_pic_b64",))
        total += _sum_cols("faculty_users", "profile_pic_b64", ("profile_pic_b64",))
    except Exception as exc:
        db_scan_ok = False
        logger.warning("Storage usage DB scan failed for tenant %s: %s", tid, exc)
    if db_scan_ok:
        with _storage_cache_lock:
            _storage_cache[tid] = (now, total)
    return total


def check_storage_quota(
    tenant_id: str, adding_bytes: int = 0, *, force: bool = False
) -> Tuple[bool, str]:
    """Return (allowed, error_message) against tenants.max_storage_mb (None = unlimited)."""
    tid = (tenant_id or "").strip()
    if not tid:
        return True, ""
    tenant = get_tenant_by_id(tid)
    if not tenant:
        return True, ""
    lim = tenant.get("max_storage_mb")
    if lim is None:
        return True, ""
    try:
        lim_mb = int(lim)
    except (TypeError, ValueError):
        return True, ""
    if lim_mb <= 0:
        return (
            False,
            f"Institution storage quota is set to {lim_mb} MB (no uploads allowed). "
            "Contact the platform administrator to raise max_storage_mb.",
        )
    limit_bytes = lim_mb * 1024 * 1024
    used_bytes = get_tenant_storage_bytes(tid, force=force)
    projected = used_bytes + max(0, int(adding_bytes or 0))
    if projected > limit_bytes:
        used_mb = round(used_bytes / (1024 * 1024), 2)
        return (
            False,
            f"Institution storage quota exceeded ({used_mb} MB used of {lim_mb} MB limit). "
            "Contact the platform administrator to raise max_storage_mb.",
        )
    return True, ""


# -----------------------------------------------------------------------------
# Immutable Semester Billing Ledger
# -----------------------------------------------------------------------------
def check_seat_quota_available(
    tenant_id: str, slot: Dict[str, Any], cand: Dict[str, Any]
) -> Tuple[bool, str]:
    """
    For SEAT_PACK tenants, verify a new billable student does not exceed seat_quota.
    Already-billed students for (tenant_id, semester_code) and sandbox/test runs are always allowed.
    """
    if not tenant_id or slot.get("is_test"):
        return True, ""
    tenant = get_tenant_by_id(tenant_id)
    if not tenant or tenant.get("is_sandbox"):
        return True, ""
    if str(tenant.get("plan_type") or "PAYG").upper() != "SEAT_PACK":
        return True, ""
    quota = tenant.get("seat_quota")
    if quota is None:
        return True, ""
    try:
        quota_int = int(quota)
    except (TypeError, ValueError):
        return True, ""
    semester_code = str(
        slot.get("semester_code") or tenant.get("active_semester_code") or DEFAULT_SEMESTER_CODE
    ).strip().upper()
    roll_norm = str(cand.get("roll_number") or "").strip().upper()
    student_id = str(cand.get("student_id") or "").strip() or f"roll:{roll_norm}"
    existing = repo.select(
        "semester_billing_ledger",
        {"tenant_id": tenant_id, "semester_code": semester_code, "student_id": student_id},
        columns="id",
        limit=1,
    )
    if existing:
        return True, ""
    used = repo.count(
        "semester_billing_ledger",
        {"tenant_id": tenant_id, "semester_code": semester_code},
    )
    if used >= quota_int:
        return (
            False,
            f"Institution seat quota ({quota_int} students for {semester_code}) has been reached. "
            "Contact the platform administrator to expand your SEAT_PACK quota.",
        )
    return True, ""


def record_billable_student_if_needed(
    tenant_id: str, slot: Dict[str, Any], cand: Dict[str, Any]
) -> bool:
    """
    Idempotently record one billable student-semester row on first REGISTERED -> ACTIVE.
    Returns True if a new ledger row was inserted, False if already billed or exempt.
    """
    if not tenant_id or slot.get("is_test"):
        return False
    tenant = get_tenant_by_id(tenant_id)
    if not tenant or tenant.get("is_sandbox"):
        return False
    semester_code = str(
        slot.get("semester_code") or tenant.get("active_semester_code") or DEFAULT_SEMESTER_CODE
    ).strip().upper()
    roll_norm = str(cand.get("roll_number") or "").strip().upper()
    student_id = str(cand.get("student_id") or "").strip() or f"roll:{roll_norm}"
    if not roll_norm:
        return False
    row = {
        "id": f"bill-{uuid.uuid4().hex}",
        "tenant_id": tenant_id,
        "semester_code": semester_code,
        "student_id": student_id,
        "roll_number_snapshot": roll_norm,
        "first_slot_id": str(slot.get("id") or ""),
        "billable_at": utcnow(),
        "unit_price_paise": int(
            tenant.get("unit_price_paise") if tenant.get("unit_price_paise") is not None else BILLING_UNIT_PAISE
        ),
        "gst_rate_bps": int(
            tenant.get("gst_rate_bps") if tenant.get("gst_rate_bps") is not None else GST_RATE_BPS
        ),
    }
    try:
        repo.insert("semester_billing_ledger", row)
        return True
    except ConflictError:
        return False
    except DatabaseError as exc:
        logger.warning("Billing ledger insert warning (%s/%s/%s): %s", tenant_id, semester_code, roll_norm, exc)
        return False


def compute_billing_summary(
    tenant_id: str, semester_code: Optional[str] = None
) -> Dict[str, Any]:
    tenant = get_tenant_by_id(tenant_id) or {}
    where: Dict[str, Any] = {"tenant_id": tenant_id}
    if semester_code:
        where["semester_code"] = semester_code.strip().upper()
    rows = repo.select(
        "semester_billing_ledger",
        where=where,
        order=[("billable_at", True)],
    )
    base_paise = sum(int(r.get("unit_price_paise") or 0) for r in rows)
    gst_paise = sum(
        (int(r.get("unit_price_paise") or 0) * int(r.get("gst_rate_bps") or 0) + 5000) // 10000
        for r in rows
    )
    total_paise = base_paise + gst_paise
    return {
        "tenant_id": tenant_id,
        "slug": tenant.get("slug") or "",
        "display_name": tenant.get("display_name") or "",
        "legal_name": tenant.get("legal_name") or "",
        "gstin": tenant.get("gstin") or "",
        "state_code": tenant.get("state_code") or "",
        "contract_end_date": tenant.get("contract_end_date") or "",
        "contract_expired": is_contract_expired(tenant),
        "status": tenant.get("status") or "ACTIVE",
        "effective_status": effective_tenant_status(tenant),
        "plan_type": tenant.get("plan_type") or "PAYG",
        "is_sandbox": bool(tenant.get("is_sandbox")),
        "active_semester_code": tenant.get("active_semester_code") or DEFAULT_SEMESTER_CODE,
        "semester_filter": (semester_code or "").strip().upper() or None,
        "unit_price_paise": int(tenant.get("unit_price_paise") if tenant.get("unit_price_paise") is not None else BILLING_UNIT_PAISE),
        "gst_rate_bps": int(tenant.get("gst_rate_bps") if tenant.get("gst_rate_bps") is not None else GST_RATE_BPS),
        "seat_quota": tenant.get("seat_quota"),
        "max_students": tenant.get("max_students"),
        "max_faculty": tenant.get("max_faculty"),
        "max_concurrent_candidates": tenant.get("max_concurrent_candidates"),
        "billable_students": len(rows),
        "base_amount_paise": base_paise,
        "gst_amount_paise": gst_paise,
        "total_amount_paise": total_paise,
        "base_amount_inr": round(base_paise / 100.0, 2),
        "gst_amount_inr": round(gst_paise / 100.0, 2),
        "total_amount_inr": round(total_paise / 100.0, 2),
        "entries": rows,
    }
