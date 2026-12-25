"""
===============================================================================
EXAMPROCTOR — PLATFORM PLANE API (`/api/platform/*`)
===============================================================================
Accessible ONLY on `admin.<base_domain>` by authenticated platform `SUPER_ADMIN`
(`tenant_id IS NULL`). College `ADMIN` and all tenant roles receive `403`.
Hardened against OWASP API3 (mass assignment via `extra="forbid"`), API5 (BFLA),
CSV formula injection, last-SUPER_ADMIN lockout, and silent duplicate conflicts.
===============================================================================
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict

from config import (
    ADMIN_SUBDOMAIN,
    BASE_DOMAIN,
    BILLING_CURRENCY_CODE,
    BILLING_CURRENCY_SYMBOL,
    BILLING_UNIT_PAISE,
    BUSINESS_TIMEZONE,
    DATA_DIR,
    DEFAULT_COUNTRY,
    DEFAULT_MAX_STORAGE_MB,
    DEFAULT_SEMESTER_CODE,
    GST_RATE_BPS,
    RESERVED_TENANT_SLUGS,
    SELLER_STATE_CODE,
)
from database import ConflictError, repo, utcnow
from entitlements import (
    EMAIL_RE,
    ENTITLEMENT_CATALOG,
    ENTITLEMENT_PRESETS,
    ENTITLEMENT_RUNTIME_NOTES,
    NEW_TENANT_DEFAULT_FALSE_KEYS,
    PROFILE_FIELDS,
    VALID_INDIA_STATE_CODES,
    default_entitlements_for_new_tenant,
    effective_tenant_status,
    is_contract_expired,
    parse_entitlements,
    validate_entitlements_patch,
    validate_profile_patch,
)
from events import hub
from main_state import presence
import polyglot_sandbox as sandbox
from security import hash_password
from tenant_context import (
    ALLOWED_PLAN_TYPES,
    ALLOWED_TENANT_STATUSES,
    compute_billing_summary,
    format_public_branding,
    get_tenant_by_id,
    invalidate_tenant_cache,
    is_platform_context,
    is_valid_tenant_slug,
    validate_branding_patch,
)

def _resolve_app_version() -> str:
    env_ver = os.environ.get("APP_VERSION", "").strip()
    if env_ver:
        return env_ver
    try:
        meta_path = Path(__file__).resolve().parent.parent / "release-assets" / "release-meta.json"
        if meta_path.is_file():
            data = json.loads(meta_path.read_text(encoding="utf-8"))
            ver = str(data.get("version") or "").strip()
            if ver:
                return ver
    except Exception:
        pass
    return "0.0.0"


APP_VER = _resolve_app_version()
BOOT_TIME = time.time()
_PLATFORM_ADMIN_LOCK = threading.Lock()
_DOMAIN_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


def _validate_custom_domain(raw: Optional[str]) -> Optional[str]:
    cd = (raw or "").strip().lower().rstrip(".") or None
    if not cd:
        return None
    if len(cd) > 253 or "." not in cd:
        raise HTTPException(400, "Invalid custom domain format.")
    labels = cd.split(".")
    if not all(_DOMAIN_LABEL_RE.match(lbl) for lbl in labels):
        raise HTTPException(400, "Invalid custom domain format.")
    if labels[-1].isdigit() or len(labels[-1]) < 2:
        raise HTTPException(400, "Invalid custom domain TLD.")
    if cd in ("localhost", "127.0.0.1") or (BASE_DOMAIN and cd == f"{ADMIN_SUBDOMAIN}.{BASE_DOMAIN}"):
        raise HTTPException(400, "Custom domain cannot collide with a reserved platform host.")
    return cd


def _format_admin_branding(tenant: Dict[str, Any]) -> Dict[str, Any]:
    raw_feats = parse_entitlements(tenant.get("entitlements"), default_if_empty=True)
    pub = format_public_branding(tenant)
    theme = tenant.get("theme_colors") or {}
    if isinstance(theme, str):
        try:
            import json as _json
            theme = _json.loads(theme)
        except Exception:
            theme = {}
    staged_hidden: List[str] = []
    if not raw_feats.get("custom_branding", True) and (
        tenant.get("logo_url") or tenant.get("favicon_url") or (theme if isinstance(theme, dict) else {})
    ):
        staged_hidden.append("custom_branding")
    if not raw_feats.get("custom_login_bg", True) and (
        (tenant.get("login_bg_mode") or "default") != "default"
        or tenant.get("login_bg_url")
        or tenant.get("login_bg_color")
    ):
        staged_hidden.append("custom_login_bg")
    out = dict(pub)
    out.update({
        "logo_url": tenant.get("logo_url") or "",
        "favicon_url": tenant.get("favicon_url") or "",
        "theme_colors": theme if isinstance(theme, dict) else {},
        "login_bg_mode": tenant.get("login_bg_mode") or "default",
        "login_bg_url": tenant.get("login_bg_url") or "",
        "login_bg_color": tenant.get("login_bg_color") or "",
    })
    if staged_hidden:
        out["staged_hidden_modules"] = staged_hidden
        out["staged_notice"] = "Staged — hidden until module enabled: " + ", ".join(staged_hidden)
    return out

router = APIRouter(prefix="/api/platform", tags=["platform"])


def _csv_safe(val: Any) -> Any:
    if val is None:
        return ""
    s = str(val)
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + s
    return s


def _platform_guard(request: Request) -> Dict[str, Any]:
    """Resolve and verify platform SUPER_ADMIN (`tenant_id IS NULL`) on platform host."""
    if not is_platform_context():
        raise HTTPException(403, "Platform APIs are restricted to the platform admin domain.")
    import main as _main

    user = _main.faculty_auth(request)
    if user.get("role") != "SUPER_ADMIN" or user.get("tenant_id") is not None:
        raise HTTPException(403, "Only the platform Super Administrator can access this resource.")
    return user


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TenantCreateReq(_StrictModel):
    slug: str
    display_name: str
    portal_title: Optional[str] = "Online Examination System"
    short_name: Optional[str] = "EXAM"
    active_semester_code: Optional[str] = DEFAULT_SEMESTER_CODE
    plan_type: Optional[str] = "PAYG"
    unit_price_paise: Optional[int] = BILLING_UNIT_PAISE
    gst_rate_bps: Optional[int] = GST_RATE_BPS
    seat_quota: Optional[int] = None
    is_sandbox: Optional[bool] = False
    custom_domain: Optional[str] = None
    # Institutional Onboarding & Reference Profile
    legal_name: Optional[str] = None
    institution_type: Optional[str] = None
    affiliation_body: Optional[str] = None
    affiliation_code: Optional[str] = None
    website_url: Optional[str] = None
    address_line1: Optional[str] = None
    address_line2: Optional[str] = None
    city: Optional[str] = None
    district: Optional[str] = None
    state: Optional[str] = None
    state_code: Optional[str] = None
    postal_code: Optional[str] = None
    country: Optional[str] = "India"
    primary_contact_name: Optional[str] = None
    primary_contact_designation: Optional[str] = None
    primary_contact_email: Optional[str] = None
    primary_contact_phone: Optional[str] = None
    tech_contact_name: Optional[str] = None
    tech_contact_email: Optional[str] = None
    tech_contact_phone: Optional[str] = None
    billing_contact_name: Optional[str] = None
    billing_contact_email: Optional[str] = None
    billing_contact_phone: Optional[str] = None
    billing_same_as_address: Optional[bool] = True
    billing_address: Optional[str] = None
    gstin: Optional[str] = None
    pan: Optional[str] = None
    tan: Optional[str] = None
    mou_reference: Optional[str] = None
    contract_start_date: Optional[str] = None
    contract_end_date: Optional[str] = None
    auto_expire_to_read_only: Optional[bool] = False
    onboarding_status: Optional[str] = "APPROVED"
    internal_notes: Optional[str] = None
    max_students: Optional[int] = None
    max_faculty: Optional[int] = None
    max_concurrent_candidates: Optional[int] = None
    max_storage_mb: Optional[int] = None
    entitlements: Optional[Dict[str, bool]] = None
    preset: Optional[str] = None


class TenantUpdateReq(_StrictModel):
    display_name: Optional[str] = None
    slug: Optional[str] = None
    status: Optional[str] = None
    plan_type: Optional[str] = None
    unit_price_paise: Optional[int] = None
    gst_rate_bps: Optional[int] = None
    seat_quota: Optional[int] = None
    active_semester_code: Optional[str] = None
    is_sandbox: Optional[bool] = None
    custom_domain: Optional[str] = None
    # Institutional Onboarding & Reference Profile
    legal_name: Optional[str] = None
    institution_type: Optional[str] = None
    affiliation_body: Optional[str] = None
    affiliation_code: Optional[str] = None
    website_url: Optional[str] = None
    address_line1: Optional[str] = None
    address_line2: Optional[str] = None
    city: Optional[str] = None
    district: Optional[str] = None
    state: Optional[str] = None
    state_code: Optional[str] = None
    postal_code: Optional[str] = None
    country: Optional[str] = None
    primary_contact_name: Optional[str] = None
    primary_contact_designation: Optional[str] = None
    primary_contact_email: Optional[str] = None
    primary_contact_phone: Optional[str] = None
    tech_contact_name: Optional[str] = None
    tech_contact_email: Optional[str] = None
    tech_contact_phone: Optional[str] = None
    billing_contact_name: Optional[str] = None
    billing_contact_email: Optional[str] = None
    billing_contact_phone: Optional[str] = None
    billing_same_as_address: Optional[bool] = None
    billing_address: Optional[str] = None
    gstin: Optional[str] = None
    pan: Optional[str] = None
    tan: Optional[str] = None
    mou_reference: Optional[str] = None
    contract_start_date: Optional[str] = None
    contract_end_date: Optional[str] = None
    auto_expire_to_read_only: Optional[bool] = None
    onboarding_status: Optional[str] = None
    internal_notes: Optional[str] = None
    max_students: Optional[int] = None
    max_faculty: Optional[int] = None
    max_concurrent_candidates: Optional[int] = None
    max_storage_mb: Optional[int] = None


class TenantBrandingUpdateReq(_StrictModel):
    display_name: Optional[str] = None
    institution_name: Optional[str] = None
    portal_title: Optional[str] = None
    short_name: Optional[str] = None
    logo_url: Optional[str] = None
    favicon_url: Optional[str] = None
    theme_colors: Optional[Dict[str, str]] = None
    login_bg_mode: Optional[str] = None
    login_bg_url: Optional[str] = None
    login_bg_color: Optional[str] = None


class TenantEntitlementsUpdateReq(_StrictModel):
    entitlements: Optional[Dict[str, bool]] = None
    preset: Optional[str] = None


class CollegeAdminCreateReq(_StrictModel):
    email: str
    full_name: str
    password: str
    department: Optional[str] = "Administration"
    designation: Optional[str] = "College Exam Administrator"


class PlatformAdminCreateReq(_StrictModel):
    email: str
    full_name: str
    password: str


_PLATFORM_BRANDING_KEY = "platform_branding"
DEFAULT_PLATFORM_NAME = "ExamProctor"
DEFAULT_CONSOLE_SUBTITLE = "Super Admin Console"


def get_platform_branding() -> Dict[str, str]:
    out = {
        "platform_name": DEFAULT_PLATFORM_NAME,
        "console_subtitle": DEFAULT_CONSOLE_SUBTITLE,
        "logo_url": "",
        "favicon_url": "",
    }
    try:
        rows = repo.select("system_settings", {"key": _PLATFORM_BRANDING_KEY}, limit=1)
        if rows and rows[0].get("value"):
            import json as _json

            parsed = _json.loads(rows[0]["value"])
            if isinstance(parsed, dict):
                pn = str(parsed.get("platform_name") or "").strip()[:80]
                cs = str(parsed.get("console_subtitle") or "").strip()[:120]
                if pn:
                    out["platform_name"] = pn
                if cs:
                    out["console_subtitle"] = cs
                out["logo_url"] = str(parsed.get("logo_url") or "").strip()
                out["favicon_url"] = str(parsed.get("favicon_url") or "").strip()
    except Exception:
        pass
    return out


def save_platform_branding(payload: Dict[str, Any]) -> Dict[str, str]:
    import json as _json
    from tenant_context import MAX_FAVICON_URL_CHARS, MAX_LOGO_URL_CHARS, validate_safe_image_url

    cur = get_platform_branding()
    if "platform_name" in payload:
        pn = str(payload.get("platform_name") or "").strip()[:80]
        if not pn:
            raise ValueError("Platform name cannot be empty.")
        if any(ch in pn for ch in ("<", ">", "\r", "\n", "\x00")):
            raise ValueError("Platform name contains disallowed characters.")
        cur["platform_name"] = pn
    if "console_subtitle" in payload:
        cs = str(payload.get("console_subtitle") or "").strip()[:120]
        if not cs:
            cs = DEFAULT_CONSOLE_SUBTITLE
        if any(ch in cs for ch in ("<", ">", "\r", "\n", "\x00")):
            raise ValueError("Console subtitle contains disallowed characters.")
        cur["console_subtitle"] = cs
    if "logo_url" in payload:
        cur["logo_url"] = validate_safe_image_url(payload.get("logo_url"), "logo_url", MAX_LOGO_URL_CHARS)
    if "favicon_url" in payload:
        cur["favicon_url"] = validate_safe_image_url(payload.get("favicon_url"), "favicon_url", MAX_FAVICON_URL_CHARS)
    repo.upsert(
        "system_settings",
        {"key": _PLATFORM_BRANDING_KEY, "value": _json.dumps(cur), "updated_at": utcnow()},
        on_conflict="key",
    )
    return cur


class PlatformBrandingUpdateReq(_StrictModel):
    platform_name: Optional[str] = None
    console_subtitle: Optional[str] = None
    logo_url: Optional[str] = None
    favicon_url: Optional[str] = None


class PlatformAdminUpdateReq(_StrictModel):
    full_name: Optional[str] = None
    is_active: Optional[bool] = None
    password: Optional[str] = None


class CollegeAdminUpdateReq(_StrictModel):
    full_name: Optional[str] = None
    is_active: Optional[bool] = None
    password: Optional[str] = None


def _enrich_tenant(t: Dict[str, Any]) -> Dict[str, Any]:
    item = dict(t)
    raw_tc = item.get("theme_colors")
    if isinstance(raw_tc, str):
        import json as _json
        try:
            raw_tc = _json.loads(raw_tc)
        except Exception:
            raw_tc = {}
    item["theme_colors"] = raw_tc if isinstance(raw_tc, dict) else {}
    item["entitlements"] = parse_entitlements(t.get("entitlements"), default_if_empty=True)
    item["effective_status"] = effective_tenant_status(t)
    item["contract_expired"] = is_contract_expired(t)
    return item


@router.get("/health")
def platform_health(user=Depends(_platform_guard)):
    from shared_state import redis_health_status

    now_ts = time.time()
    monitor_stale = (
        presence.monitor_last_tick > 0 and (now_ts - presence.monitor_last_tick) > 30.0
    )
    db_ok = True
    try:
        repo.ping()
    except Exception:
        db_ok = False
    data_writable = os.path.isdir(DATA_DIR) and os.access(DATA_DIR, os.W_OK)
    redis_info = redis_health_status()
    return {
        "status": "ok" if (db_ok and not monitor_stale and data_writable) else "degraded",
        "version": APP_VER,
        "migration_version": "011",
        "database": repo.name,
        "database_ok": db_ok,
        "data_dir_writable": data_writable,
        "redis": redis_info,
        "monitor": "stale" if monitor_stale else "healthy",
        "monitor_last_tick": presence.monitor_last_tick or None,
        "dropped_events": hub.dropped_events,
        "tenants_count": repo.count("tenants"),
        "active_slots_count": repo.count("exam_slots", {"status": "LAUNCHED"}),
        "entitlement_modules_count": len(ENTITLEMENT_CATALOG),
        "uptime_seconds": max(0, int(now_ts - BOOT_TIME)),
        "languages": sandbox.available_languages(),
        "time": utcnow(),
    }


@router.get("/branding")
def get_platform_console_branding(user=Depends(_platform_guard)):
    return {"branding": get_platform_branding()}


@router.put("/branding")
def put_platform_console_branding(req: PlatformBrandingUpdateReq, user=Depends(_platform_guard)):
    payload = req.model_dump(exclude_unset=True)
    try:
        saved = save_platform_branding(payload)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    from exam_service import service

    service.audit(
        user["email"],
        "SUPER_ADMIN",
        "PLATFORM_BRANDING_UPDATED",
        "",
        "system_settings",
        {
            "platform_name": saved["platform_name"],
            "console_subtitle": saved["console_subtitle"],
            "has_logo": bool(saved["logo_url"]),
            "has_favicon": bool(saved["favicon_url"]),
        },
    )
    return {"branding": saved}


@router.get("/config")
def get_platform_config(user=Depends(_platform_guard)):
    from invoice_service import ALLOWED_SAC_CODES
    from tenant_context import MAX_FAVICON_URL_CHARS, MAX_LOGIN_BG_CHARS, MAX_LOGO_URL_CHARS
    return {
        "base_domain": BASE_DOMAIN,
        "admin_subdomain": ADMIN_SUBDOMAIN,
        "reserved_slugs": sorted(RESERVED_TENANT_SLUGS),
        "default_semester_code": DEFAULT_SEMESTER_CODE,
        "default_unit_price_paise": BILLING_UNIT_PAISE,
        "default_gst_rate_bps": GST_RATE_BPS,
        "default_max_storage_mb": DEFAULT_MAX_STORAGE_MB,
        "default_country": DEFAULT_COUNTRY,
        "currency_code": BILLING_CURRENCY_CODE,
        "currency_symbol": BILLING_CURRENCY_SYMBOL,
        "business_timezone": BUSINESS_TIMEZONE,
        "seller_state_code": SELLER_STATE_CODE,
        "max_logo_chars": MAX_LOGO_URL_CHARS,
        "max_favicon_chars": MAX_FAVICON_URL_CHARS,
        "max_login_bg_chars": MAX_LOGIN_BG_CHARS,
        "allowed_sac_codes": sorted(ALLOWED_SAC_CODES),
        "valid_india_state_codes": sorted(VALID_INDIA_STATE_CODES),
        "entitlement_count": len(ENTITLEMENT_CATALOG),
        "new_tenant_default_false_keys": sorted(NEW_TENANT_DEFAULT_FALSE_KEYS),
        "audit_roles": ["SUPER_ADMIN", "ADMIN", "EXAM_DEPT", "FACULTY", "INVIGILATOR", "STUDENT"],
        "app_version": APP_VER,
        "migration_version": "011",
    }


@router.get("/entitlements/catalog")
def get_entitlements_catalog(user=Depends(_platform_guard)):
    return {
        "modules": ENTITLEMENT_CATALOG,
        "presets": ENTITLEMENT_PRESETS,
        "runtime_notes": ENTITLEMENT_RUNTIME_NOTES,
        "new_tenant_default_false_keys": sorted(NEW_TENANT_DEFAULT_FALSE_KEYS),
    }


@router.get("/metrics")
def platform_metrics(user=Depends(_platform_guard)):
    """Aggregate platform observability metrics (NO emails, roll numbers, or secrets)."""
    from main_state import get_http_metrics_snapshot
    ws_counts = hub.connection_counts()
    sandbox_snap = sandbox.tenant_concurrency_snapshot()
    # Active candidate counts grouped strictly by tenant_id (zero PII)
    tenants = repo.select("tenants", columns="id,slug,status", order=[("slug", False)])
    per_tenant: List[Dict[str, Any]] = []
    for t in tenants:
        tid = t["id"]
        per_tenant.append({
            "tenant_id": tid,
            "slug": t.get("slug") or "",
            "status": t.get("status") or "ACTIVE",
            "active_candidates": repo.count("candidates", {"tenant_id": tid, "status": "ACTIVE"}),
            "active_runs": sandbox_snap["active_runs_by_tenant"].get(tid, 0),
            "active_interactive": sandbox_snap["active_interactive_by_tenant"].get(tid, 0),
        })
    return {
        "http": get_http_metrics_snapshot(),
        "websockets": ws_counts,
        "dropped_events": hub.dropped_events,
        "tenants": per_tenant,
        "time": utcnow(),
    }


def _paginate_list(
    items: List[Any],
    response: Response,
    limit: Optional[int] = None,
    offset: int = 0,
    max_limit: int = 500,
    default_limit: Optional[int] = None,
) -> List[Any]:
    total = len(items)
    response.headers["X-Total-Count"] = str(total)
    safe_off = max(0, int(offset or 0))
    eff_lim = int(default_limit if default_limit is not None else max_limit) if limit is None else int(limit)
    eff_lim = max(1, min(eff_lim, max_limit))
    return items[safe_off : safe_off + eff_lim]


@router.get("/admins")
def list_platform_admins(
    response: Response,
    limit: Optional[int] = None,
    offset: int = 0,
    user=Depends(_platform_guard),
):
    rows = [
        r for r in repo.select("faculty_users", {"role": "SUPER_ADMIN"})
        if not r.get("tenant_id")
    ]
    rows.sort(key=lambda r: (str(r.get("created_at") or ""), str(r.get("id") or "")))
    active_count = sum(1 for r in rows if bool(r.get("is_active", True)))
    safe = [
        {
            "id": r.get("id"),
            "email": r.get("email"),
            "full_name": r.get("full_name"),
            "is_active": bool(r.get("is_active", True)),
            "is_sole_active": bool(r.get("is_active", True)) and active_count <= 1,
            "token_version": int(r.get("token_version") or 1),
            "last_login_at": r.get("last_login_at"),
            "created_at": r.get("created_at"),
        }
        for r in rows
    ]
    return {
        "admins": _paginate_list(safe, response, limit=limit, offset=offset, max_limit=200),
        "active_count": active_count,
    }


@router.post("/admins")
def create_platform_admin(req: PlatformAdminCreateReq, user=Depends(_platform_guard)):
    email = (req.email or "").strip().lower()
    if not email or not EMAIL_RE.match(email):
        raise HTTPException(400, "Valid email address is required.")
    existing = [
        r for r in repo.select("faculty_users", {"email": email, "tenant_id": None}, limit=5)
        if not r.get("tenant_id")
    ]
    if existing:
        raise HTTPException(409, "A platform SUPER_ADMIN with this email already exists.")
    try:
        pw_hash = hash_password(req.password, validate_strength=True)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    now = utcnow()
    row = {
        "id": f"plat-{uuid.uuid4().hex[:12]}",
        "tenant_id": None,
        "email": email,
        "password_hash": pw_hash,
        "full_name": (req.full_name or email).strip()[:120],
        "designation": "Platform Administrator",
        "department": "Platform Operations",
        "role": "SUPER_ADMIN",
        "can_publish_transcripts": True,
        "profile_pic_b64": "",
        "is_active": True,
        "token_version": 1,
        "created_by": user["email"],
        "created_at": now,
        "updated_at": now,
    }
    try:
        repo.insert("faculty_users", row)
    except ConflictError:
        raise HTTPException(409, "Platform SUPER_ADMIN already exists.")
    from exam_service import service
    service.audit(user["email"], "SUPER_ADMIN", "PLATFORM_ADMIN_CREATED", "", email, {"id": row["id"]})
    return {
        "admin": {
            "id": row["id"],
            "email": email,
            "full_name": row["full_name"],
            "role": "SUPER_ADMIN",
            "is_active": True,
        }
    }


@router.patch("/admins/{admin_id}")
def update_platform_admin(
    admin_id: str, req: PlatformAdminUpdateReq, user=Depends(_platform_guard)
):
    from shared_state import candidate_lock

    rows = repo.select("faculty_users", {"id": admin_id}, limit=1)
    if not rows or rows[0].get("tenant_id") is not None or rows[0].get("role") != "SUPER_ADMIN":
        raise HTTPException(404, "Platform SUPER_ADMIN account not found.")
    target = rows[0]
    patch: Dict[str, Any] = {}
    bump_tv = False
    if req.full_name is not None:
        clean_name = req.full_name.strip()[:120]
        if not clean_name:
            raise HTTPException(400, "full_name cannot be empty.")
        patch["full_name"] = clean_name
    if req.password is not None:
        try:
            patch["password_hash"] = hash_password(req.password, validate_strength=True)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        patch["password_changed_at"] = utcnow()
        bump_tv = True
    deactivating = req.is_active is False and bool(target.get("is_active", True))
    if deactivating:
        with _PLATFORM_ADMIN_LOCK, candidate_lock("plat_admin", "__plat__", "global", "admins", ttl_seconds=10.0, wait_seconds=5.0):
            active_plat = [
                r for r in repo.select("faculty_users", {"role": "SUPER_ADMIN"})
                if not r.get("tenant_id") and bool(r.get("is_active", True))
            ]
            if len(active_plat) <= 1:
                raise HTTPException(409, "Cannot deactivate the last active platform SUPER_ADMIN.")
            patch["is_active"] = False
            patch["token_version"] = int(target.get("token_version") or 1) + 1
            patch["updated_at"] = utcnow()
            repo.update("faculty_users", patch, {"id": admin_id})
    else:
        if req.is_active is True:
            patch["is_active"] = True
        if bump_tv:
            patch["token_version"] = int(target.get("token_version") or 1) + 1
        if not patch:
            return {"admin": {"id": target["id"], "email": target["email"], "is_active": bool(target.get("is_active", True))}}
        patch["updated_at"] = utcnow()
        repo.update("faculty_users", patch, {"id": admin_id})
    import main as _main
    _main._invalidate_faculty_cache(target["email"], None)
    from exam_service import service
    service.audit(
        user["email"],
        "SUPER_ADMIN",
        "PLATFORM_ADMIN_UPDATED",
        "",
        target["email"],
        {k: ("***" if k == "password_hash" else v) for k, v in patch.items() if k != "updated_at"},
    )
    return {
        "admin": {
            "id": target["id"],
            "email": target["email"],
            "full_name": patch.get("full_name", target["full_name"]),
            "is_active": bool(patch.get("is_active", target.get("is_active", True))),
            "token_version": patch.get("token_version", target.get("token_version", 1)),
        }
    }


@router.get("/tenants")
def list_tenants(
    response: Response,
    limit: Optional[int] = None,
    offset: int = 0,
    user=Depends(_platform_guard),
):
    tenants = repo.select("tenants", order=[("created_at", True), ("id", True)])
    total = len(tenants)
    response.headers["X-Total-Count"] = str(total)
    safe_off = max(0, int(offset or 0))
    eff_lim = max(1, min(int(limit) if limit is not None else 200, 200))
    page_tenants = tenants[safe_off : safe_off + eff_lim]
    out = []
    for t in page_tenants:
        item = _enrich_tenant(t)
        item["student_count"] = repo.count("academic_students", {"tenant_id": t["id"], "is_active": True})
        item["faculty_count"] = repo.count("faculty_users", {"tenant_id": t["id"], "is_active": True})
        item["admin_count"] = repo.count("faculty_users", {"tenant_id": t["id"], "role": "ADMIN", "is_active": True})
        item["slot_count"] = repo.count("exam_slots", {"tenant_id": t["id"]})
        item["billable_current_sem"] = repo.count(
            "semester_billing_ledger",
            {"tenant_id": t["id"], "semester_code": t.get("active_semester_code") or DEFAULT_SEMESTER_CODE},
        )
        out.append(item)
    return {"tenants": out}


@router.post("/tenants")
def create_tenant(req: TenantCreateReq, request: Request, user=Depends(_platform_guard)):
    slug = (req.slug or "").strip().lower()
    if not is_valid_tenant_slug(slug):
        raise HTTPException(
            400,
            "Invalid or reserved subdomain slug. Use 2-63 lowercase letters, digits, or hyphens.",
        )
    if repo.select("tenants", {"slug": slug}, limit=1):
        raise HTTPException(409, f"Subdomain slug '{slug}' is already registered.")
    clean_disp = (req.display_name or "").strip()[:120]
    if not clean_disp:
        raise HTTPException(400, "display_name is required.")
    plan = (req.plan_type or "PAYG").strip().upper()
    if plan not in ALLOWED_PLAN_TYPES:
        raise HTTPException(400, "plan_type must be PAYG or SEAT_PACK.")
    custom_dom = _validate_custom_domain(req.custom_domain)

    raw_profile = {k: getattr(req, k) for k in PROFILE_FIELDS if hasattr(req, k) and getattr(req, k) is not None}
    try:
        profile_patch = validate_profile_patch(raw_profile, {})
    except ValueError as exc:
        raise HTTPException(400, str(exc))

    if req.preset and req.entitlements is not None:
        raise HTTPException(400, "Provide either 'preset' or 'entitlements', not both.")
    if req.preset:
        p_key = req.preset.strip().lower()
        if p_key not in ENTITLEMENT_PRESETS:
            raise HTTPException(400, f"Invalid preset '{req.preset}'. Allowed: {', '.join(sorted(ENTITLEMENT_PRESETS))}.")
        ent = dict(ENTITLEMENT_PRESETS[p_key]["modules"])
    elif req.entitlements is not None:
        try:
            ent = validate_entitlements_patch(req.entitlements, default_entitlements_for_new_tenant())
        except ValueError as exc:
            raise HTTPException(400, str(exc))
    else:
        ent = default_entitlements_for_new_tenant()

    tid = f"tenant-{uuid.uuid4().hex[:12]}"
    now = utcnow()
    onb_status = profile_patch.get("onboarding_status") or "APPROVED"
    raw_gst_bps = req.gst_rate_bps if req.gst_rate_bps is not None else GST_RATE_BPS
    if int(raw_gst_bps) < 0 or int(raw_gst_bps) > 10000:
        raise HTTPException(400, "gst_rate_bps must be between 0 and 10000 (0% to 100%).")
    if req.seat_quota is not None and int(req.seat_quota) < 0:
        raise HTTPException(400, "seat_quota cannot be negative.")
    create_fields_set = req.model_fields_set if hasattr(req, "model_fields_set") else set()
    if "max_storage_mb" in create_fields_set:
        default_storage_mb = int(req.max_storage_mb) if req.max_storage_mb is not None else None
    else:
        default_storage_mb = DEFAULT_MAX_STORAGE_MB
    row: Dict[str, Any] = {
        "id": tid,
        "slug": slug,
        "display_name": clean_disp,
        "portal_title": (req.portal_title or "Online Examination System").strip()[:120],
        "short_name": (req.short_name or slug.upper()[:8]).strip()[:20],
        "logo_url": "",
        "favicon_url": "",
        "theme_colors": {},
        "login_bg_mode": "default",
        "login_bg_url": "",
        "login_bg_color": "",
        "status": "ACTIVE",
        "plan_type": plan,
        "unit_price_paise": max(0, int(req.unit_price_paise if req.unit_price_paise is not None else BILLING_UNIT_PAISE)),
        "gst_rate_bps": int(raw_gst_bps),
        "seat_quota": int(req.seat_quota) if req.seat_quota is not None else None,
        "max_storage_mb": default_storage_mb,
        "active_semester_code": (req.active_semester_code or DEFAULT_SEMESTER_CODE).strip().upper()[:32],
        "is_sandbox": bool(req.is_sandbox),
        "custom_domain": custom_dom,
        "entitlements": ent,
        "onboarding_status": onb_status,
        "approved_by": user["email"] if onb_status in ("APPROVED", "LIVE") else "",
        "approved_at": now if onb_status in ("APPROVED", "LIVE") else None,
        "created_at": now,
        "updated_at": now,
    }
    row.update(profile_patch)
    try:
        repo.insert("tenants", row)
    except ConflictError:
        raise HTTPException(409, f"Subdomain '{slug}' or custom domain already exists.")
    invalidate_tenant_cache(tid, slug)
    from exam_service import service
    service.audit(
        user["email"],
        "SUPER_ADMIN",
        "TENANT_CREATED",
        "",
        tid,
        {
            "slug": slug,
            "display_name": row["display_name"],
            "plan_type": plan,
            "onboarding_status": onb_status,
            "enabled_modules": [k for k, v in ent.items() if v],
        },
    )
    return {"tenant": _enrich_tenant(row)}


@router.get("/tenants/{tenant_id}")
def get_tenant(tenant_id: str, user=Depends(_platform_guard)):
    tenant = get_tenant_by_id(tenant_id)
    if not tenant:
        raise HTTPException(404, "Tenant not found.")
    return {"tenant": _enrich_tenant(tenant)}


@router.patch("/tenants/{tenant_id}")
def update_tenant(tenant_id: str, req: TenantUpdateReq, user=Depends(_platform_guard)):
    tenant = get_tenant_by_id(tenant_id)
    if not tenant:
        raise HTTPException(404, "Tenant not found.")
    patch: Dict[str, Any] = {}
    old_slug = str(tenant.get("slug") or "")
    if req.display_name is not None:
        dn = req.display_name.strip()[:120]
        if not dn:
            raise HTTPException(400, "display_name cannot be empty.")
        patch["display_name"] = dn
    if req.slug is not None:
        new_slug = req.slug.strip().lower()
        if new_slug != old_slug:
            if not is_valid_tenant_slug(new_slug):
                raise HTTPException(400, "Invalid or reserved subdomain slug.")
            if repo.select("tenants", {"slug": new_slug}, limit=1):
                raise HTTPException(409, f"Subdomain slug '{new_slug}' is already registered.")
            patch["slug"] = new_slug
    if req.status is not None:
        st = req.status.strip().upper()
        if st not in ALLOWED_TENANT_STATUSES:
            raise HTTPException(400, f"Invalid status. Allowed: {sorted(ALLOWED_TENANT_STATUSES)}")
        patch["status"] = st
    if req.plan_type is not None:
        pt = req.plan_type.strip().upper()
        if pt not in ALLOWED_PLAN_TYPES:
            raise HTTPException(400, "plan_type must be PAYG or SEAT_PACK.")
        patch["plan_type"] = pt
    if req.unit_price_paise is not None:
        patch["unit_price_paise"] = max(0, int(req.unit_price_paise))
    if req.gst_rate_bps is not None:
        if int(req.gst_rate_bps) < 0 or int(req.gst_rate_bps) > 10000:
            raise HTTPException(400, "gst_rate_bps must be between 0 and 10000 (0% to 100%).")
        patch["gst_rate_bps"] = int(req.gst_rate_bps)
    sent_fields = req.model_fields_set if hasattr(req, "model_fields_set") else set()
    if "seat_quota" in sent_fields:
        if req.seat_quota is None:
            patch["seat_quota"] = None
        elif int(req.seat_quota) < 0:
            raise HTTPException(400, "seat_quota cannot be negative.")
        else:
            patch["seat_quota"] = int(req.seat_quota)
    if req.active_semester_code is not None:
        patch["active_semester_code"] = req.active_semester_code.strip().upper()[:32]
    if req.is_sandbox is not None:
        patch["is_sandbox"] = bool(req.is_sandbox)
    if "custom_domain" in sent_fields:
        patch["custom_domain"] = _validate_custom_domain(req.custom_domain)
    raw_profile = {k: getattr(req, k) for k in PROFILE_FIELDS if k in sent_fields}
    if raw_profile:
        try:
            patch.update(validate_profile_patch(raw_profile, tenant))
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    if not patch:
        return {"tenant": _enrich_tenant(tenant)}

    if "onboarding_status" in patch and patch["onboarding_status"] in ("APPROVED", "LIVE") and not tenant.get("approved_by"):
        patch["approved_by"] = user["email"]
        patch["approved_at"] = utcnow()

    patch["updated_at"] = utcnow()
    try:
        repo.update("tenants", patch, {"id": tenant_id})
    except ConflictError:
        raise HTTPException(409, "Subdomain slug or custom domain is already in use by another tenant.")
    invalidate_tenant_cache(tenant_id, old_slug)
    if "slug" in patch:
        invalidate_tenant_cache(tenant_id, patch["slug"])
    updated = get_tenant_by_id(tenant_id) or tenant
    from exam_service import service
    diff = {
        k: {"before": tenant.get(k), "after": v}
        for k, v in patch.items()
        if k != "updated_at" and tenant.get(k) != v
    }
    if "status" in diff:
        action = "TENANT_STATUS_UPDATED"
    elif any(k in diff for k in ("contract_start_date", "contract_end_date", "mou_reference", "auto_expire_to_read_only", "plan_type", "unit_price_paise", "gst_rate_bps", "seat_quota")):
        action = "TENANT_CONTRACT_UPDATED"
    elif any(k in diff for k in PROFILE_FIELDS):
        action = "TENANT_PROFILE_UPDATED"
    else:
        action = "TENANT_UPDATED"
    service.audit(user["email"], "SUPER_ADMIN", action, "", tenant_id, {"changes": diff})
    if "status" in diff or "display_name" in diff or "auto_expire_to_read_only" in diff or "contract_end_date" in diff:
        hub.publish_faculty("branding_updated", tenant_id=tenant_id, branding=dict(format_public_branding(updated)))
    return {"tenant": _enrich_tenant(updated)}


@router.get("/tenants/{tenant_id}/entitlements")
def get_tenant_entitlements(tenant_id: str, user=Depends(_platform_guard)):
    tenant = get_tenant_by_id(tenant_id)
    if not tenant:
        raise HTTPException(404, "Tenant not found.")
    return {
        "tenant_id": tenant_id,
        "slug": tenant.get("slug") or "",
        "entitlements": parse_entitlements(tenant.get("entitlements"), default_if_empty=True),
        "modules": ENTITLEMENT_CATALOG,
        "presets": ENTITLEMENT_PRESETS,
    }


@router.put("/tenants/{tenant_id}/entitlements")
def update_tenant_entitlements(
    tenant_id: str, req: TenantEntitlementsUpdateReq, user=Depends(_platform_guard)
):
    tenant = get_tenant_by_id(tenant_id)
    if not tenant:
        raise HTTPException(404, "Tenant not found.")
    before = parse_entitlements(tenant.get("entitlements"), default_if_empty=True)
    if req.preset is not None and req.entitlements is not None:
        raise HTTPException(400, "Provide either 'preset' or 'entitlements', not both.")
    if req.preset is not None:
        pk = req.preset.strip().lower()
        if pk not in ENTITLEMENT_PRESETS:
            raise HTTPException(400, f"Invalid preset '{req.preset}'. Allowed: {', '.join(sorted(ENTITLEMENT_PRESETS))}.")
        after = dict(ENTITLEMENT_PRESETS[pk]["modules"])
    elif req.entitlements is not None:
        try:
            after = validate_entitlements_patch(req.entitlements, before)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
    else:
        raise HTTPException(400, "Provide either 'entitlements' map or 'preset'.")

    changes = {k: {"before": before.get(k), "after": after.get(k)} for k in after if before.get(k) != after.get(k)}
    if changes:
        repo.update("tenants", {"entitlements": after, "updated_at": utcnow()}, {"id": tenant_id})
        invalidate_tenant_cache(tenant_id, tenant.get("slug") or "")
        updated = get_tenant_by_id(tenant_id) or tenant
        hub.publish_faculty("branding_updated", tenant_id=tenant_id, branding=dict(format_public_branding(updated)))
        from exam_service import service
        service.audit(
            user["email"],
            "SUPER_ADMIN",
            "TENANT_ENTITLEMENTS_UPDATED",
            "",
            tenant_id,
            {"preset": req.preset, "changes": changes},
        )
    return {
        "tenant_id": tenant_id,
        "slug": tenant.get("slug") or "",
        "entitlements": after,
        "changed_count": len(changes),
        "changes": changes,
    }


@router.get("/tenants/{tenant_id}/branding")
def get_tenant_branding(tenant_id: str, user=Depends(_platform_guard)):
    tenant = get_tenant_by_id(tenant_id)
    if not tenant:
        raise HTTPException(404, "Tenant not found.")
    return _format_admin_branding(tenant)


@router.put("/tenants/{tenant_id}/branding")
def update_tenant_branding(
    tenant_id: str, req: TenantBrandingUpdateReq, request: Request, user=Depends(_platform_guard)
):
    tenant = get_tenant_by_id(tenant_id)
    if not tenant:
        raise HTTPException(404, "Tenant not found.")
    payload = req.model_dump(exclude_unset=True)
    try:
        patch = validate_branding_patch(payload, tenant)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    if not patch:
        return _format_admin_branding(tenant)
    delta_bytes = 0
    for k in ("logo_url", "favicon_url", "login_bg_url"):
        if k in patch:
            new_s = str(patch[k] or "")
            old_s = str(tenant.get(k) or "")
            new_b = len(new_s.encode("utf-8", "ignore")) if new_s.startswith("data:") else 0
            old_b = len(old_s.encode("utf-8", "ignore")) if old_s.startswith("data:") else 0
            delta_bytes += max(0, new_b - old_b)
    if delta_bytes > 0:
        from tenant_context import check_storage_quota, invalidate_storage_cache
        ok_st, err_st = check_storage_quota(tenant_id, adding_bytes=delta_bytes)
        if not ok_st:
            raise HTTPException(413, err_st)
        invalidate_storage_cache(tenant_id)
    patch["updated_at"] = utcnow()
    repo.update("tenants", patch, {"id": tenant_id})
    invalidate_tenant_cache(tenant_id, tenant.get("slug") or "")
    updated = get_tenant_by_id(tenant_id) or tenant
    formatted = format_public_branding(updated)
    admin_view = _format_admin_branding(updated)
    hub.publish_faculty("branding_updated", tenant_id=tenant_id, branding=dict(formatted))
    from exam_service import service
    service.audit(
        user["email"],
        "SUPER_ADMIN",
        "BRANDING_UPDATED",
        "",
        tenant_id,
        {
            "display_name": formatted["display_name"],
            "portal_title": formatted["portal_title"],
            "short_name": formatted["short_name"],
            "has_logo": bool(admin_view["logo_url"]),
            "has_favicon": bool(admin_view["favicon_url"]),
            "login_bg_mode": admin_view["login_bg_mode"],
            "has_login_bg_image": bool(admin_view["login_bg_url"]),
            "login_bg_color": admin_view["login_bg_color"],
        },
    )
    return admin_view


@router.post("/tenants/{tenant_id}/admins")
def create_tenant_admin(
    tenant_id: str, req: CollegeAdminCreateReq, user=Depends(_platform_guard)
):
    tenant = get_tenant_by_id(tenant_id)
    if not tenant:
        raise HTTPException(404, "Tenant not found.")
    email = (req.email or "").strip().lower()
    if not email or not EMAIL_RE.match(email):
        raise HTTPException(400, "Valid email address is required.")
    if repo.select("faculty_users", {"tenant_id": tenant_id, "email": email}, limit=1):
        raise HTTPException(409, "A staff user with this email already exists in this college.")
    try:
        pw_hash = hash_password(req.password, validate_strength=True)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    now = utcnow()
    row = {
        "id": f"fac-{uuid.uuid4().hex[:12]}",
        "tenant_id": tenant_id,
        "email": email,
        "password_hash": pw_hash,
        "full_name": (req.full_name or email).strip()[:120],
        "designation": (req.designation or "College Exam Administrator").strip()[:80],
        "department": (req.department or "Administration").strip()[:80],
        "role": "ADMIN",
        "can_publish_transcripts": True,
        "profile_pic_b64": "",
        "is_active": True,
        "token_version": 1,
        "created_by": user["email"],
        "created_at": now,
        "updated_at": now,
    }
    try:
        repo.insert("faculty_users", row)
    except ConflictError:
        raise HTTPException(409, "A staff user with this email already exists in this college.")
    from exam_service import service
    service.audit(user["email"], "SUPER_ADMIN", "TENANT_ADMIN_CREATED", "", tenant_id, {"email": email})
    return {
        "admin": {
            "id": row["id"],
            "tenant_id": tenant_id,
            "email": email,
            "full_name": row["full_name"],
            "role": "ADMIN",
            "is_active": True,
        }
    }


@router.get("/tenants/{tenant_id}/admins")
def list_tenant_admins(tenant_id: str, user=Depends(_platform_guard)):
    if not get_tenant_by_id(tenant_id):
        raise HTTPException(404, "Tenant not found.")
    rows = repo.select("faculty_users", {"tenant_id": tenant_id, "role": "ADMIN"})
    rows.sort(key=lambda r: str(r.get("created_at") or ""), reverse=True)
    return {
        "admins": [
            {
                "id": r.get("id"),
                "tenant_id": tenant_id,
                "email": r.get("email"),
                "full_name": r.get("full_name"),
                "department": r.get("department") or "",
                "designation": r.get("designation") or "",
                "role": r.get("role") or "ADMIN",
                "is_active": bool(r.get("is_active", True)),
                "last_login_at": r.get("last_login_at"),
                "created_at": r.get("created_at"),
            }
            for r in rows
        ]
    }


@router.patch("/tenants/{tenant_id}/admins/{admin_id}")
def update_tenant_admin(
    tenant_id: str, admin_id: str, req: CollegeAdminUpdateReq, user=Depends(_platform_guard)
):
    if not get_tenant_by_id(tenant_id):
        raise HTTPException(404, "Tenant not found.")
    rows = repo.select("faculty_users", {"id": admin_id, "tenant_id": tenant_id}, limit=1)
    if not rows or rows[0].get("role") != "ADMIN":
        raise HTTPException(404, "College ADMIN account not found.")
    target = rows[0]
    patch: Dict[str, Any] = {}
    if req.full_name is not None:
        clean_name = req.full_name.strip()[:120]
        if not clean_name:
            raise HTTPException(400, "full_name cannot be empty.")
        patch["full_name"] = clean_name
    if req.is_active is not None:
        patch["is_active"] = bool(req.is_active)
        if not req.is_active:
            patch["token_version"] = int(target.get("token_version") or 1) + 1
    if req.password is not None:
        try:
            patch["password_hash"] = hash_password(req.password, validate_strength=True)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        patch["password_changed_at"] = utcnow()
        patch["token_version"] = int(target.get("token_version") or 1) + 1
    if not patch:
        return {"admin": {"id": target["id"], "email": target["email"], "is_active": bool(target.get("is_active", True))}}
    patch["updated_at"] = utcnow()
    repo.update("faculty_users", patch, {"id": admin_id, "tenant_id": tenant_id})
    import main as _main
    _main._invalidate_faculty_cache(target["email"], tenant_id)
    from exam_service import service
    service.audit(
        user["email"],
        "SUPER_ADMIN",
        "TENANT_ADMIN_UPDATED",
        "",
        tenant_id,
        {"admin_id": admin_id, "email": target["email"], "fields": sorted(k for k in patch if k not in ("updated_at", "password_hash"))},
    )
    return {
        "admin": {
            "id": target["id"],
            "tenant_id": tenant_id,
            "email": target["email"],
            "full_name": patch.get("full_name", target["full_name"]),
            "is_active": bool(patch.get("is_active", target.get("is_active", True))),
        }
    }


@router.get("/tenants/{tenant_id}/billing")
def get_tenant_billing(
    tenant_id: str,
    response: Response,
    semester_code: Optional[str] = None,
    limit: Optional[int] = None,
    offset: int = 0,
    user=Depends(_platform_guard),
):
    if not get_tenant_by_id(tenant_id):
        raise HTTPException(404, "Tenant not found.")
    summary = compute_billing_summary(tenant_id, semester_code=semester_code)
    entries = list(summary.get("entries") or [])
    entries.sort(key=lambda r: (str(r.get("billable_at") or ""), str(r.get("id") or "")), reverse=True)
    summary["entries"] = _paginate_list(entries, response, limit=limit, offset=offset, max_limit=1000)
    return summary


@router.get("/tenants/{tenant_id}/billing.csv")
def export_tenant_billing_csv(
    tenant_id: str, semester_code: Optional[str] = None, user=Depends(_platform_guard)
):
    if not get_tenant_by_id(tenant_id):
        raise HTTPException(404, "Tenant not found.")
    summary = compute_billing_summary(tenant_id, semester_code=semester_code)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Tenant", "Semester", "Student ID", "Roll Number", "First Slot ID", "Billable At", "Unit Price (INR)", "GST (%)", "Line Total (INR)"])
    for r in summary["entries"]:
        unit_p = int(r.get("unit_price_paise") or 0)
        gst_bps = int(r.get("gst_rate_bps") or 0)
        line_gst = (unit_p * gst_bps + 5000) // 10000
        w.writerow([
            _csv_safe(summary["slug"]),
            _csv_safe(r.get("semester_code")),
            _csv_safe(r.get("student_id")),
            _csv_safe(r.get("roll_number_snapshot")),
            _csv_safe(r.get("first_slot_id")),
            _csv_safe(r.get("billable_at")),
            f"{unit_p / 100:.2f}",
            f"{gst_bps / 100:.2f}",
            f"{(unit_p + line_gst) / 100:.2f}",
        ])
    from exam_service import service
    service.audit(
        user["email"],
        "SUPER_ADMIN",
        "BILLING_CSV_EXPORTED",
        "",
        tenant_id,
        {"semester_code": semester_code or "ALL", "rows": len(summary["entries"])},
    )
    safe_slug = re.sub(r"[^a-z0-9_-]", "", str(summary["slug"] or "tenant"))
    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="billing_{safe_slug}.csv"'},
    )


@router.get("/billing/summary")
def platform_billing_summary(
    semester_code: Optional[str] = None, user=Depends(_platform_guard)
):
    tenants = repo.select("tenants", order=[("slug", False)])
    items = []
    tot_base = 0
    tot_gst = 0
    tot_students = 0
    for t in tenants:
        s = compute_billing_summary(t["id"], semester_code=semester_code)
        s.pop("entries", None)
        items.append(s)
        if not t.get("is_sandbox"):
            tot_base += s["base_amount_paise"]
            tot_gst += s["gst_amount_paise"]
            tot_students += s["billable_students"]
    return {
        "semester_filter": (semester_code or "").strip().upper() or None,
        "total_billable_students": tot_students,
        "total_base_inr": round(tot_base / 100.0, 2),
        "total_gst_inr": round(tot_gst / 100.0, 2),
        "total_inr": round((tot_base + tot_gst) / 100.0, 2),
        "tenants": items,
    }


# -----------------------------------------------------------------------------
# GST Invoices (DRAFT -> ISSUED -> PAID / VOID; DELETE permanently blocked)
# -----------------------------------------------------------------------------
class InvoiceCreateReq(BaseModel):
    model_config = ConfigDict(extra="forbid")
    semester_code: Optional[str] = None
    due_date: str = ""
    notes: str = ""
    financial_year: Optional[str] = None
    sac_code: Optional[str] = None
    reverse_charge: bool = False


class InvoicePaidReq(BaseModel):
    model_config = ConfigDict(extra="forbid")
    payment_reference: str = ""


class InvoiceVoidReq(BaseModel):
    model_config = ConfigDict(extra="forbid")
    void_reason: str
    credit_note_ref: str = ""


class InvoicePaymentCreateReq(BaseModel):
    model_config = ConfigDict(extra="forbid")
    utr_reference: str
    payment_mode: str = "NEFT"
    payment_date: str
    amount_received_paise: int
    tds_deducted_paise: int = 0
    tds_section_note: str = ""
    notes: str = ""


class SupplierBankDetailsReq(BaseModel):
    model_config = ConfigDict(extra="forbid")
    account_name: Optional[str] = None
    bank_name: Optional[str] = None
    account_no: Optional[str] = None
    ifsc: Optional[str] = None
    branch: Optional[str] = None
    upi: Optional[str] = None
    authorized_signatory: Optional[str] = None
    sac_code: Optional[str] = None


@router.get("/billing/bank-details")
def get_platform_bank_details(user=Depends(_platform_guard)):
    from invoice_service import ALLOWED_SAC_CODES, get_supplier_bank_details
    return {
        "bank_details": get_supplier_bank_details(),
        "allowed_sac_codes": sorted(ALLOWED_SAC_CODES),
        "currency_code": BILLING_CURRENCY_CODE,
        "currency_symbol": BILLING_CURRENCY_SYMBOL,
        "seller_state_code": SELLER_STATE_CODE,
    }


@router.put("/billing/bank-details")
def put_platform_bank_details(req: SupplierBankDetailsReq, user=Depends(_platform_guard)):
    from invoice_service import save_supplier_bank_details
    try:
        saved = save_supplier_bank_details(req.model_dump(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    from exam_service import service
    service.audit(
        user["email"],
        "SUPER_ADMIN",
        "SUPPLIER_BANK_UPDATED",
        "",
        "system_settings",
        {"bank_name": saved.get("bank_name"), "ifsc": saved.get("ifsc"), "sac_code": saved.get("sac_code")},
    )
    return {"bank_details": saved}


@router.get("/tenants/{tenant_id}/invoices")
def list_platform_tenant_invoices(
    tenant_id: str,
    response: Response,
    limit: Optional[int] = None,
    offset: int = 0,
    user=Depends(_platform_guard),
):
    if not get_tenant_by_id(tenant_id):
        raise HTTPException(404, "Tenant not found.")
    from invoice_service import list_tenant_invoices
    invs = list_tenant_invoices(tenant_id)
    invs.sort(key=lambda r: (str(r.get("created_at") or ""), str(r.get("id") or "")), reverse=True)
    return {"invoices": _paginate_list(invs, response, limit=limit, offset=offset, max_limit=500)}


@router.post("/tenants/{tenant_id}/invoices", status_code=201)
def create_platform_tenant_invoice(
    tenant_id: str, req: InvoiceCreateReq, user=Depends(_platform_guard)
):
    from invoice_service import generate_draft_invoice
    try:
        inv = generate_draft_invoice(
            tenant_id,
            req.semester_code,
            user["email"],
            due_date=req.due_date,
            notes=req.notes,
            financial_year=req.financial_year,
            sac_code=req.sac_code,
            reverse_charge=req.reverse_charge,
        )
    except ConflictError as exc:
        raise HTTPException(409, str(exc))
    except ValueError as exc:
        raise HTTPException(404 if "not found" in str(exc).lower() else 400, str(exc))
    from exam_service import service
    service.audit(
        user["email"],
        "SUPER_ADMIN",
        "INVOICE_DRAFT_CREATED",
        "",
        inv["id"],
        {"tenant_id": tenant_id, "invoice_number": inv["invoice_number"], "total_amount_paise": inv["total_amount_paise"]},
    )
    return {"invoice": inv}


@router.post("/invoices/{invoice_id}/issue")
def issue_platform_invoice(invoice_id: str, user=Depends(_platform_guard)):
    from invoice_service import transition_invoice
    try:
        inv = transition_invoice(invoice_id, "ISSUED")
    except LookupError as exc:
        raise HTTPException(404, str(exc))
    except ConflictError as exc:
        raise HTTPException(409, str(exc))
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    from exam_service import service
    service.audit(
        user["email"], "SUPER_ADMIN", "INVOICE_ISSUED", "", inv["id"],
        {"tenant_id": inv["tenant_id"], "invoice_number": inv["invoice_number"]},
    )
    return {"invoice": inv}


@router.post("/invoices/{invoice_id}/mark-paid")
def mark_paid_platform_invoice(
    invoice_id: str, req: InvoicePaidReq, user=Depends(_platform_guard)
):
    from invoice_service import transition_invoice
    try:
        inv = transition_invoice(invoice_id, "PAID", payment_reference=req.payment_reference, actor_email=user["email"])
    except LookupError as exc:
        raise HTTPException(404, str(exc))
    except ConflictError as exc:
        raise HTTPException(409, str(exc))
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    from exam_service import service
    service.audit(
        user["email"], "SUPER_ADMIN", "INVOICE_MARKED_PAID", "", inv["id"],
        {"tenant_id": inv["tenant_id"], "invoice_number": inv["invoice_number"], "payment_reference": req.payment_reference},
    )
    return {"invoice": inv}


@router.get("/invoices/{invoice_id}/payments")
def get_platform_invoice_payments(invoice_id: str, user=Depends(_platform_guard)):
    from invoice_service import get_invoice, list_invoice_payments
    inv = get_invoice(invoice_id)
    if not inv:
        raise HTTPException(404, "Invoice not found.")
    return {"payments": list_invoice_payments(invoice_id, tenant_id=inv["tenant_id"])}


@router.post("/invoices/{invoice_id}/payments", status_code=201)
def record_platform_invoice_payment(
    invoice_id: str, req: InvoicePaymentCreateReq, user=Depends(_platform_guard)
):
    from invoice_service import record_invoice_payment
    try:
        res = record_invoice_payment(
            invoice_id,
            utr_reference=req.utr_reference,
            payment_mode=req.payment_mode,
            payment_date=req.payment_date,
            amount_received_paise=req.amount_received_paise,
            tds_deducted_paise=req.tds_deducted_paise,
            tds_section_note=req.tds_section_note,
            notes=req.notes,
            recorded_by=user["email"],
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc))
    except ConflictError as exc:
        raise HTTPException(409, str(exc))
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    from exam_service import service
    service.audit(
        user["email"],
        "SUPER_ADMIN",
        "INVOICE_PAYMENT_RECORDED",
        "",
        invoice_id,
        {
            "tenant_id": res["invoice"]["tenant_id"],
            "invoice_number": res["invoice"]["invoice_number"],
            "payment_mode": res["payment"]["payment_mode"],
            "amount_received_paise": res["payment"]["amount_received_paise"],
            "tds_deducted_paise": res["payment"]["tds_deducted_paise"],
            "status": res["invoice"]["status"],
        },
    )
    return res


@router.post("/invoices/{invoice_id}/void")
def void_platform_invoice(
    invoice_id: str, req: InvoiceVoidReq, user=Depends(_platform_guard)
):
    from invoice_service import transition_invoice
    try:
        inv = transition_invoice(
            invoice_id,
            "VOID",
            void_reason=req.void_reason,
            credit_note_ref=req.credit_note_ref,
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc))
    except ConflictError as exc:
        raise HTTPException(409, str(exc))
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    from exam_service import service
    service.audit(
        user["email"], "SUPER_ADMIN", "INVOICE_VOIDED", "", inv["id"],
        {"tenant_id": inv["tenant_id"], "invoice_number": inv["invoice_number"], "void_reason": req.void_reason, "credit_note_ref": inv.get("credit_note_ref") or ""},
    )
    return {"invoice": inv}


@router.get("/invoices/{invoice_id}/print")
def print_platform_invoice(invoice_id: str, user=Depends(_platform_guard)):
    from invoice_service import get_invoice, invoice_print_headers, render_invoice_html
    inv = get_invoice(invoice_id)
    if not inv:
        raise HTTPException(404, "Invoice not found.")
    return Response(
        content=render_invoice_html(inv),
        media_type="text/html; charset=utf-8",
        headers=invoice_print_headers(),
    )


@router.get("/audit")
def platform_audit(
    response: Response,
    limit: int = 300,
    offset: int = 0,
    tenant_id: Optional[str] = None,
    user=Depends(_platform_guard),
):
    lim = max(1, min(limit, 1000))
    off = max(0, int(offset or 0))
    if tenant_id:
        tid = tenant_id.strip()
        direct = repo.select("audit_log", where={"tenant_id": tid}, order=[("created_at", True), ("id", True)], limit=lim + off)
        sv = repo.select("audit_log", where={"support_view_tenant_id": tid}, order=[("created_at", True), ("id", True)], limit=lim + off)
        tgt = repo.select("audit_log", where={"target": tid}, order=[("created_at", True), ("id", True)], limit=lim + off)
        seen = set()
        merged: List[Dict[str, Any]] = []
        for r in direct + sv + tgt:
            rid = r.get("id")
            if rid in seen:
                continue
            seen.add(rid)
            merged.append(r)
        merged.sort(key=lambda r: (str(r.get("created_at") or ""), str(r.get("id") or "")), reverse=True)
        return {"audit": _paginate_list(merged, response, limit=lim, offset=off, max_limit=1000)}
    total = repo.count("audit_log", {})
    response.headers["X-Total-Count"] = str(total)
    rows = repo.select(
        "audit_log",
        order=[("created_at", True), ("id", True)],
        limit=lim,
        offset=off,
    )
    return {"audit": rows}
