"""
===============================================================================
EXAMPROCTOR — PLATFORM PLANE API (`/api/platform/*`)
===============================================================================
Accessible ONLY on `admin.<base_domain>` by authenticated platform `SUPER_ADMIN`
(`tenant_id IS NULL`). College `ADMIN` and all tenant roles receive `403`.
===============================================================================
"""

from __future__ import annotations

import csv
import io
import os
import re
import time
import uuid
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from config import (
    BILLING_UNIT_PAISE,
    DATA_DIR,
    DEFAULT_SEMESTER_CODE,
    GST_RATE_BPS,
)
from database import ConflictError, repo, utcnow
from events import hub
from main_state import presence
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

APP_VER = "2.0.0"

router = APIRouter(prefix="/api/platform", tags=["platform"])


def _platform_guard(request: Request) -> Dict[str, Any]:
    """Resolve and verify platform SUPER_ADMIN (`tenant_id IS NULL`) on platform host."""
    if not is_platform_context():
        raise HTTPException(403, "Platform APIs are restricted to the platform admin domain.")
    import main as _main

    user = _main.faculty_auth(request)
    if user.get("role") != "SUPER_ADMIN" or user.get("tenant_id") is not None:
        raise HTTPException(403, "Only the platform Super Administrator can access this resource.")
    return user


class TenantCreateReq(BaseModel):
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


class TenantUpdateReq(BaseModel):
    display_name: Optional[str] = None
    status: Optional[str] = None
    plan_type: Optional[str] = None
    unit_price_paise: Optional[int] = None
    gst_rate_bps: Optional[int] = None
    seat_quota: Optional[int] = None
    active_semester_code: Optional[str] = None
    is_sandbox: Optional[bool] = None
    custom_domain: Optional[str] = None


class CollegeAdminCreateReq(BaseModel):
    email: str
    full_name: str
    password: str
    department: Optional[str] = "Administration"
    designation: Optional[str] = "College Exam Administrator"


@router.get("/health")
def platform_health(user=Depends(_platform_guard)):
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
    return {
        "status": "ok" if (db_ok and not monitor_stale and data_writable) else "degraded",
        "version": APP_VER,
        "database": repo.name,
        "database_ok": db_ok,
        "data_dir_writable": data_writable,
        "monitor": "stale" if monitor_stale else "healthy",
        "monitor_last_tick": presence.monitor_last_tick or None,
        "dropped_events": hub.dropped_events,
        "tenants_count": repo.count("tenants"),
        "time": utcnow(),
    }


@router.get("/tenants")
def list_tenants(user=Depends(_platform_guard)):
    tenants = repo.select("tenants", order=[("created_at", True)])
    out = []
    for t in tenants:
        item = dict(t)
        item["student_count"] = repo.count("academic_students", {"tenant_id": t["id"], "is_active": True})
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
    plan = (req.plan_type or "PAYG").strip().upper()
    if plan not in ALLOWED_PLAN_TYPES:
        raise HTTPException(400, "plan_type must be PAYG or SEAT_PACK.")
    custom_dom = (req.custom_domain or "").strip().lower() or None
    if custom_dom and not re.match(r"^[a-z0-9.-]+\.[a-z]{2,}$", custom_dom):
        raise HTTPException(400, "Invalid custom domain format.")
    tid = f"tenant-{uuid.uuid4().hex[:12]}"
    now = utcnow()
    row = {
        "id": tid,
        "slug": slug,
        "display_name": (req.display_name or "").strip()[:120],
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
        "gst_rate_bps": max(0, min(10000, int(req.gst_rate_bps if req.gst_rate_bps is not None else GST_RATE_BPS))),
        "seat_quota": int(req.seat_quota) if req.seat_quota is not None else None,
        "active_semester_code": (req.active_semester_code or DEFAULT_SEMESTER_CODE).strip().upper()[:32],
        "is_sandbox": bool(req.is_sandbox),
        "custom_domain": custom_dom,
        "created_at": now,
        "updated_at": now,
    }
    try:
        repo.insert("tenants", row)
    except ConflictError:
        raise HTTPException(409, f"Subdomain '{slug}' or custom domain already exists.")
    invalidate_tenant_cache(tid, slug)
    from exam_service import service
    service.audit(user["email"], "SUPER_ADMIN", "TENANT_CREATED", "", tid, {"slug": slug, "display_name": row["display_name"]})
    return {"tenant": row}


@router.get("/tenants/{tenant_id}")
def get_tenant(tenant_id: str, user=Depends(_platform_guard)):
    tenant = get_tenant_by_id(tenant_id)
    if not tenant:
        raise HTTPException(404, "Tenant not found.")
    return {"tenant": tenant}


@router.patch("/tenants/{tenant_id}")
def update_tenant(tenant_id: str, req: TenantUpdateReq, user=Depends(_platform_guard)):
    tenant = get_tenant_by_id(tenant_id)
    if not tenant:
        raise HTTPException(404, "Tenant not found.")
    patch: Dict[str, Any] = {}
    if req.display_name is not None:
        patch["display_name"] = req.display_name.strip()[:120]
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
        patch["gst_rate_bps"] = max(0, min(10000, int(req.gst_rate_bps)))
    if req.seat_quota is not None:
        patch["seat_quota"] = max(0, int(req.seat_quota))
    if req.active_semester_code is not None:
        patch["active_semester_code"] = req.active_semester_code.strip().upper()[:32]
    if req.is_sandbox is not None:
        patch["is_sandbox"] = bool(req.is_sandbox)
    if req.custom_domain is not None:
        cd = req.custom_domain.strip().lower() or None
        if cd and not re.match(r"^[a-z0-9.-]+\.[a-z]{2,}$", cd):
            raise HTTPException(400, "Invalid custom domain format.")
        patch["custom_domain"] = cd
    if not patch:
        return {"tenant": tenant}
    patch["updated_at"] = utcnow()
    repo.update("tenants", patch, {"id": tenant_id})
    invalidate_tenant_cache(tenant_id, tenant.get("slug") or "")
    updated = get_tenant_by_id(tenant_id)
    from exam_service import service
    service.audit(user["email"], "SUPER_ADMIN", "TENANT_UPDATED", "", tenant_id, patch)
    return {"tenant": updated}


@router.get("/tenants/{tenant_id}/branding")
def get_tenant_branding(tenant_id: str, user=Depends(_platform_guard)):
    tenant = get_tenant_by_id(tenant_id)
    if not tenant:
        raise HTTPException(404, "Tenant not found.")
    return format_public_branding(tenant)


@router.put("/tenants/{tenant_id}/branding")
def update_tenant_branding(
    tenant_id: str, req: Dict[str, Any], request: Request, user=Depends(_platform_guard)
):
    tenant = get_tenant_by_id(tenant_id)
    if not tenant:
        raise HTTPException(404, "Tenant not found.")
    try:
        patch = validate_branding_patch(req, tenant)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    if not patch:
        return format_public_branding(tenant)
    patch["updated_at"] = utcnow()
    repo.update("tenants", patch, {"id": tenant_id})
    invalidate_tenant_cache(tenant_id, tenant.get("slug") or "")
    updated = get_tenant_by_id(tenant_id) or tenant
    formatted = format_public_branding(updated)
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
            "has_logo": bool(formatted["logo_url"]),
            "has_favicon": bool(formatted["favicon_url"]),
            "login_bg_mode": formatted["login_bg_mode"],
            "has_login_bg_image": bool(formatted["login_bg_url"]),
            "login_bg_color": formatted["login_bg_color"],
        },
    )
    return formatted


@router.post("/tenants/{tenant_id}/admins")
def create_tenant_admin(
    tenant_id: str, req: CollegeAdminCreateReq, user=Depends(_platform_guard)
):
    tenant = get_tenant_by_id(tenant_id)
    if not tenant:
        raise HTTPException(404, "Tenant not found.")
    email = (req.email or "").strip().lower()
    if not email or "@" not in email:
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
    repo.insert("faculty_users", row)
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


@router.get("/tenants/{tenant_id}/billing")
def get_tenant_billing(
    tenant_id: str, semester_code: Optional[str] = None, user=Depends(_platform_guard)
):
    if not get_tenant_by_id(tenant_id):
        raise HTTPException(404, "Tenant not found.")
    return compute_billing_summary(tenant_id, semester_code=semester_code)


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
            summary["slug"],
            r.get("semester_code"),
            r.get("student_id"),
            r.get("roll_number_snapshot"),
            r.get("first_slot_id"),
            r.get("billable_at"),
            f"{unit_p / 100:.2f}",
            f"{gst_bps / 100:.2f}",
            f"{(unit_p + line_gst) / 100:.2f}",
        ])
    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="billing_{summary["slug"]}.csv"'},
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


@router.get("/audit")
def platform_audit(
    limit: int = 300,
    tenant_id: Optional[str] = None,
    user=Depends(_platform_guard),
):
    where: Dict[str, Any] = {}
    if tenant_id:
        where["tenant_id"] = tenant_id.strip()
    rows = repo.select(
        "audit_log",
        where=where or None,
        order=[("created_at", True)],
        limit=max(1, min(limit, 1000)),
    )
    return {"audit": rows}
