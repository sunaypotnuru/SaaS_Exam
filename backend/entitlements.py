"""
===============================================================================
EXAMPROCTOR — GRANULAR MODULE ENTITLEMENTS & INSTITUTIONAL PROFILE VALIDATION
===============================================================================
Single source of truth for:
  1. Real, backend-enforced feature entitlement flags (17 modules, zero stubs).
  2. Onboarding preset bundles (`mcq_only`, `coding_standard`, `full_suite`).
  3. Strict India B2B SaaS institutional profile validation (GSTIN + valid
     state code, PAN + GSTIN cross-check, TAN, 6-digit PIN, E.164/IN phone,
     RFC-style email, URL scheme, ISO contract date ordering).
  4. Effective tenant billing/contract status (`contract_end_date` expiry).
===============================================================================
"""

from __future__ import annotations

import datetime as _dt
import json
import re
from typing import Any, Dict, FrozenSet, List, Optional, Tuple

# -----------------------------------------------------------------------------
# Entitlement Registry (every key maps to real backend enforcement!)
# -----------------------------------------------------------------------------
ENTITLEMENT_CATALOG: List[Dict[str, str]] = [
    {
        "key": "coding_lab",
        "group": "Assessments",
        "label": "Coding Lab Exams",
        "description": "Programming exams, editor code runs, test-case grading, and interactive terminal WebSockets. Note: Python 3 AI/ML libraries (NumPy, Pandas, Scikit-Learn, PyTorch, TensorFlow) share the Python 3 runtime with this module — no separate fake toggle is exposed.",
    },
    {
        "key": "mcq_exams",
        "group": "Assessments",
        "label": "MCQ / MSQ Exams",
        "description": "Multiple-choice / multi-select assessments, shuffling, choice groups, and auto-grading.",
    },
    {
        "key": "sql_mariadb",
        "group": "Databases & Runtimes",
        "label": "MariaDB / MySQL Lab",
        "description": "Per-candidate isolated MariaDB/MySQL exam database provisioning and resets.",
    },
    {
        "key": "sql_postgres",
        "group": "Databases & Runtimes",
        "label": "PostgreSQL Lab",
        "description": "Per-candidate isolated PostgreSQL exam database provisioning and resets.",
    },
    {
        "key": "sql_sqlite",
        "group": "Databases & Runtimes",
        "label": "SQLite Exam Engine",
        "description": "Lightweight embedded SQLite database lab execution.",
    },
    {
        "key": "web_preview",
        "group": "Databases & Runtimes",
        "label": "Web Preview (HTML/CSS/React)",
        "description": "Live browser preview artifacts for frontend/web-technology lab exams.",
    },
    {
        "key": "gpu_cuda",
        "group": "Databases & Runtimes",
        "label": "GPU / CUDA Acceleration",
        "description": "Dedicated NVIDIA GPU execution quota (separate infrastructure cost center).",
    },
    {
        "key": "camera_proctoring",
        "group": "Storage & Media Controls",
        "label": "Camera Proctoring & Snapshots",
        "description": "Webcam capture, periodic snapshot uploads, and faculty snapshot inspection. Defaults OFF for new colleges; changes apply to new slots created/edited afterward.",
    },
    {
        "key": "code_history_snapshots",
        "group": "Storage & Media Controls",
        "label": "Code History Snapshots (60s)",
        "description": "Stores periodic code_snapshots playback rows in the database. Defaults OFF; live drafts and final submissions stay preserved regardless.",
    },
    {
        "key": "student_avatars",
        "group": "Storage & Media Controls",
        "label": "Student Profile Avatars (DB)",
        "description": "Allows storing base64 student profile pictures in the database directory. Defaults OFF to keep DB footprint lean.",
    },
    {
        "key": "store_info_telemetry",
        "group": "Storage & Media Controls",
        "label": "Store 0-pt INFO Telemetry",
        "description": "Persists noisy 0-point INFO events inside security_telemetry and final submission metadata. Defaults OFF; all WARN/HIGH anomalies stay recorded.",
    },
    {
        "key": "audio_proctoring",
        "group": "Proctoring & Integrity",
        "label": "Audio Anomaly Monitoring",
        "description": "Acoustic/classroom anomaly monitoring during live exam sessions.",
    },
    {
        "key": "viva_pause",
        "group": "Proctoring & Integrity",
        "label": "Viva Voce Pause / Resume",
        "description": "Dual start/end viva password flow for pausing live lab exams.",
    },
    {
        "key": "similarity_check",
        "group": "Evaluation & Exports",
        "label": "Code Similarity / Plagiarism",
        "description": "AST/token similarity report across candidate submissions.",
    },
    {
        "key": "transcript_publishing",
        "group": "Evaluation & Exports",
        "label": "Transcript Publishing",
        "description": "Selective candidate transcript publishing and downloadable student transcripts.",
    },
    {
        "key": "exports_advanced",
        "group": "Evaluation & Exports",
        "label": "Advanced Exports (XLSX / ZIP)",
        "description": "Excel workbooks, async bulk evidence ZIP archives, and signed submission bundles.",
    },
    {
        "key": "bulk_student_import",
        "group": "Administration",
        "label": "Bulk Student CSV/XLSX Import",
        "description": "Batch JSON, CSV, and Excel uploads into the student directory.",
    },
    {
        "key": "api_audit_viewer",
        "group": "Administration",
        "label": "College Audit Log Viewer",
        "description": "Self-service read access for College ADMIN to their institution's audit trail.",
    },
    {
        "key": "custom_branding",
        "group": "Branding",
        "label": "Custom Logo, Favicon & Colors",
        "description": "Displays institution-specific logo, favicon, and theme palette on the tenant subdomain.",
    },
    {
        "key": "custom_login_bg",
        "group": "Branding",
        "label": "Custom Login Background",
        "description": "Displays institution-specific login background color or image instead of default.",
    },
]

ALL_ENTITLEMENT_KEYS: FrozenSet[str] = frozenset(item["key"] for item in ENTITLEMENT_CATALOG)
ENTITLEMENT_LABELS: Dict[str, str] = {item["key"]: item["label"] for item in ENTITLEMENT_CATALOG}
NEW_TENANT_DEFAULT_FALSE_KEYS: FrozenSet[str] = frozenset(
    {"camera_proctoring", "code_history_snapshots", "student_avatars", "store_info_telemetry"}
)
ENTITLEMENT_RUNTIME_NOTES: Dict[str, str] = {
    "ai_ml_python": (
        "Python 3 AI/ML packages (NumPy, Pandas, SciPy, Scikit-Learn, PyTorch, TensorFlow) "
        "share the same Python 3 runtime as 'coding_lab' and are therefore governed by 'coding_lab' "
        "(plus 'gpu_cuda' when CUDA acceleration is requested). No separate toggle is exposed."
    ),
}


def default_entitlements_all_enabled() -> Dict[str, bool]:
    return {k: True for k in ENTITLEMENT_LABELS}


def default_entitlements_for_new_tenant() -> Dict[str, bool]:
    return {k: (k not in NEW_TENANT_DEFAULT_FALSE_KEYS) for k in ENTITLEMENT_LABELS}


ENTITLEMENT_PRESETS: Dict[str, Dict[str, Any]] = {
    "mcq_only": {
        "label": "MCQ Only",
        "description": "Ideal for objective theory assessments without coding sandboxes.",
        "modules": {
            k: (k in {"mcq_exams", "transcript_publishing", "bulk_student_import", "api_audit_viewer", "custom_branding"})
            for k in ENTITLEMENT_LABELS
        },
    },
    "coding_standard": {
        "label": "Coding Lab Standard",
        "description": "Coding + MCQ + SQLite/MySQL + similarity + exports (media/storage extras OFF by default).",
        "modules": {
            k: (k not in {"gpu_cuda", "sql_postgres", "audio_proctoring"} | NEW_TENANT_DEFAULT_FALSE_KEYS)
            for k in ENTITLEMENT_LABELS
        },
    },
    "full_suite": {
        "label": "Full AI/ML + SQL Suite",
        "description": "All compute modules including PostgreSQL, MariaDB, GPU/CUDA, and custom branding (media/history toggles default OFF until opted in).",
        "modules": default_entitlements_for_new_tenant(),
    },
}


def parse_entitlements(raw: Any, default_if_empty: bool = True) -> Dict[str, bool]:
    """Normalize tenant entitlements JSON into a complete bool dict covering all registry keys."""
    base = default_entitlements_all_enabled() if default_if_empty else {k: False for k in ENTITLEMENT_LABELS}
    if raw is None or raw == "":
        return base
    parsed: Any = raw
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except Exception as exc:
            import logging
            logging.getLogger(__name__).warning("Corrupt tenant entitlements JSON; failing closed: %s", exc)
            return {k: False for k in ENTITLEMENT_LABELS}
    if not isinstance(parsed, dict):
        return {k: False for k in ENTITLEMENT_LABELS}
    if not parsed:
        return base
    for k in ENTITLEMENT_LABELS:
        if k in parsed:
            base[k] = bool(parsed[k])
        elif k in NEW_TENANT_DEFAULT_FALSE_KEYS:
            base[k] = False
    return base


def validate_entitlements_patch(raw: Any, current: Optional[Any] = None) -> Dict[str, bool]:
    """Validate an explicit entitlements payload (reject unknown keys and non-bool values)."""
    if not isinstance(raw, dict):
        raise ValueError("entitlements must be a JSON object mapping module keys to booleans.")
    unknown = sorted(set(raw.keys()) - ALL_ENTITLEMENT_KEYS)
    if unknown:
        raise ValueError(f"Unknown entitlement module key(s): {', '.join(unknown)}.")
    merged = parse_entitlements(current, default_if_empty=True)
    for k, v in raw.items():
        if not isinstance(v, bool):
            raise ValueError(f"Entitlement '{k}' must be a boolean (true or false).")
        merged[k] = v
    return merged


def is_module_enabled(tenant: Optional[Dict[str, Any]], key: str) -> bool:
    if key not in ALL_ENTITLEMENT_KEYS:
        return False
    if not tenant:
        return False
    return bool(parse_entitlements(tenant.get("entitlements"), default_if_empty=True).get(key, True))


def module_disabled_payload(key: str) -> Dict[str, Any]:
    label = ENTITLEMENT_LABELS.get(key, key)
    return {
        "detail": f"Module '{label}' is not enabled for this institution. Contact platform administrator.",
        "code": "MODULE_DISABLED",
        "module": key,
    }


def is_contract_expired(tenant: Optional[Dict[str, Any]], today: Optional[_dt.date] = None) -> bool:
    """Return True when auto_expire_to_read_only is enabled and contract_end_date has passed."""
    if not tenant:
        return False
    if not bool(tenant.get("auto_expire_to_read_only")):
        return False
    raw_end = str(tenant.get("contract_end_date") or "").strip()
    if not raw_end:
        return False
    try:
        end_dt = _dt.date.fromisoformat(raw_end[:10])
    except ValueError:
        return False
    if today is not None:
        ref = today
    else:
        try:
            from zoneinfo import ZoneInfo
            from config import BUSINESS_TIMEZONE
            ref = _dt.datetime.now(ZoneInfo(BUSINESS_TIMEZONE)).date()
        except Exception:
            ref = _dt.date.today()
    return ref > end_dt


def effective_tenant_status(tenant: Optional[Dict[str, Any]]) -> str:
    """Effective runtime status after accounting for automatic contract expiry."""
    if not tenant:
        return "ACTIVE"
    base = str(tenant.get("status") or "ACTIVE").strip().upper()
    if base in ("SUSPENDED", "READ_ONLY"):
        return base
    if is_contract_expired(tenant):
        return "READ_ONLY"
    return base


# -----------------------------------------------------------------------------
# Institutional Onboarding & Legal Profile Constants & Validation
# -----------------------------------------------------------------------------
ALLOWED_INSTITUTION_TYPES: FrozenSet[str] = frozenset(
    {
        "UNIVERSITY",
        "AUTONOMOUS_COLLEGE",
        "AFFILIATED_COLLEGE",
        "INSTITUTE",
        "COACHING",
        "OTHER",
    }
)
ALLOWED_ONBOARDING_STATUSES: FrozenSet[str] = frozenset(
    {"PENDING_REVIEW", "APPROVED", "LIVE", "SUSPENDED", "CHURNED"}
)

VALID_INDIA_STATE_CODES: FrozenSet[str] = frozenset(
    {
        "01", "02", "03", "04", "05", "06", "07", "08", "09", "10",
        "11", "12", "13", "14", "15", "16", "17", "18", "19", "20",
        "21", "22", "23", "24", "26", "27", "29", "30", "31", "32",
        "33", "34", "35", "36", "37", "38", "97", "99",
    }
)

GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$")
_GSTIN_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def compute_gstin_check_digit(first_14: str) -> str:
    """Compute Indian GSTIN 15th-character mod-36 Luhn-like check digit."""
    s = (first_14 or "").strip().upper()
    if len(s) != 14 or any(ch not in _GSTIN_ALPHABET for ch in s):
        raise ValueError("GSTIN prefix must be 14 alphanumeric characters.")
    total = 0
    for idx, ch in enumerate(s):
        factor = 2 if idx % 2 else 1
        prod = _GSTIN_ALPHABET.index(ch) * factor
        total += (prod // 36) + (prod % 36)
    return _GSTIN_ALPHABET[(36 - (total % 36)) % 36]


def is_valid_gstin_checksum(gstin: str) -> bool:
    s = (gstin or "").strip().upper()
    if not GSTIN_RE.match(s):
        return False
    return s[14] == compute_gstin_check_digit(s[:14])
PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]{1}$")
TAN_RE = re.compile(r"^[A-Z]{4}[0-9]{5}[A-Z]{1}$")
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
PHONE_RE = re.compile(r"^\+?[0-9][0-9\s\-()]{6,18}$")
IN_PIN_RE = re.compile(r"^[1-9][0-9]{5}$")
ALNUM_POSTAL_RE = re.compile(r"^[A-Za-z0-9\-\s]{3,12}$")
WEBSITE_RE = re.compile(r"^https?://[A-Za-z0-9.\-]+(?::\d{1,5})?(?:/[^\s\"'<>]*)?$", re.IGNORECASE)

PROFILE_FIELDS: Tuple[str, ...] = (
    "legal_name",
    "institution_type",
    "affiliation_body",
    "affiliation_code",
    "website_url",
    "address_line1",
    "address_line2",
    "city",
    "district",
    "state",
    "state_code",
    "postal_code",
    "country",
    "primary_contact_name",
    "primary_contact_designation",
    "primary_contact_email",
    "primary_contact_phone",
    "tech_contact_name",
    "tech_contact_email",
    "tech_contact_phone",
    "billing_contact_name",
    "billing_contact_email",
    "billing_contact_phone",
    "billing_same_as_address",
    "billing_address",
    "gstin",
    "pan",
    "tan",
    "mou_reference",
    "contract_start_date",
    "contract_end_date",
    "auto_expire_to_read_only",
    "onboarding_status",
    "internal_notes",
    "max_students",
    "max_faculty",
    "max_concurrent_candidates",
    "max_storage_mb",
)

# Fields strictly hidden from College ADMIN (platform SUPER_ADMIN only!)
PLATFORM_ONLY_FIELDS: FrozenSet[str] = frozenset({"internal_notes"})


def _clean_text(val: Any, max_len: int) -> Optional[str]:
    if val is None:
        return None
    s = str(val).strip()
    return s[:max_len] if s else ""


def validate_profile_patch(
    data: Dict[str, Any], current: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """Validate institutional onboarding, contact, GST/PAN/TAN, contract, and quota fields."""
    cur = current or {}
    out: Dict[str, Any] = {}

    text_limits = {
        "legal_name": 200,
        "affiliation_body": 160,
        "affiliation_code": 64,
        "address_line1": 200,
        "address_line2": 200,
        "city": 100,
        "district": 100,
        "state": 100,
        "country": 80,
        "primary_contact_name": 120,
        "primary_contact_designation": 100,
        "tech_contact_name": 120,
        "billing_contact_name": 120,
        "billing_address": 400,
        "mou_reference": 120,
        "internal_notes": 4000,
    }
    for k, lim in text_limits.items():
        if k in data and data[k] is not None:
            out[k] = _clean_text(data[k], lim) or ""

    if "institution_type" in data and data["institution_type"] is not None:
        it = str(data["institution_type"]).strip().upper()
        if it:
            if it not in ALLOWED_INSTITUTION_TYPES:
                raise ValueError(
                    f"Invalid institution_type. Allowed: {', '.join(sorted(ALLOWED_INSTITUTION_TYPES))}."
                )
            out["institution_type"] = it
        else:
            out["institution_type"] = ""

    if "onboarding_status" in data and data["onboarding_status"] is not None:
        os_val = str(data["onboarding_status"]).strip().upper()
        if os_val not in ALLOWED_ONBOARDING_STATUSES:
            raise ValueError(
                f"Invalid onboarding_status. Allowed: {', '.join(sorted(ALLOWED_ONBOARDING_STATUSES))}."
            )
        out["onboarding_status"] = os_val

    if "website_url" in data and data["website_url"] is not None:
        wu = str(data["website_url"]).strip()
        if wu and not WEBSITE_RE.match(wu):
            raise ValueError("website_url must be a valid http:// or https:// URL.")
        out["website_url"] = wu[:300]

    for ek in ("primary_contact_email", "tech_contact_email", "billing_contact_email"):
        if ek in data and data[ek] is not None:
            em = str(data[ek]).strip().lower()
            if em and not EMAIL_RE.match(em):
                raise ValueError(f"{ek} is not a valid email address.")
            out[ek] = em[:160]

    for pk in ("primary_contact_phone", "tech_contact_phone", "billing_contact_phone"):
        if pk in data and data[pk] is not None:
            ph = str(data[pk]).strip()
            if ph and not PHONE_RE.match(ph):
                raise ValueError(f"{pk} must be a valid phone number (digits, optional + prefix).")
            out[pk] = ph[:24]

    eff_country = (out.get("country") if "country" in out else (cur.get("country") or "India")).strip().lower()
    if "postal_code" in data and data["postal_code"] is not None:
        pc = str(data["postal_code"]).strip()
        if pc:
            if eff_country == "india" and not IN_PIN_RE.match(pc):
                raise ValueError("postal_code must be a valid 6-digit Indian PIN code.")
            if not ALNUM_POSTAL_RE.match(pc):
                raise ValueError("postal_code format is invalid.")
        out["postal_code"] = pc[:16]

    if "state_code" in data and data["state_code"] is not None:
        sc = str(data["state_code"]).strip().upper()
        if sc and eff_country == "india" and sc not in VALID_INDIA_STATE_CODES:
            raise ValueError(f"state_code '{sc}' is not a valid Indian GST state/UT code.")
        out["state_code"] = sc[:8]

    if "gstin" in data and data["gstin"] is not None:
        gst = str(data["gstin"]).strip().upper()
        if gst:
            if not GSTIN_RE.match(gst):
                raise ValueError("gstin must match the 15-character Indian GSTIN format.")
            if gst[:2] not in VALID_INDIA_STATE_CODES:
                raise ValueError(f"gstin state prefix '{gst[:2]}' is not a valid Indian GST state/UT code.")
            if not is_valid_gstin_checksum(gst):
                raise ValueError("gstin check digit (15th character) is invalid.")
        out["gstin"] = gst

    if "pan" in data and data["pan"] is not None:
        pan = str(data["pan"]).strip().upper()
        if pan and not PAN_RE.match(pan):
            raise ValueError("pan must match the 10-character Indian PAN format (e.g. ABCDE1234F).")
        out["pan"] = pan

    if "tan" in data and data["tan"] is not None:
        tan = str(data["tan"]).strip().upper()
        if tan and not TAN_RE.match(tan):
            raise ValueError("tan must match the 10-character Indian TAN format (e.g. ABCD12345E).")
        out["tan"] = tan

    eff_gst = out.get("gstin", str(cur.get("gstin") or "").upper())
    eff_pan = out.get("pan", str(cur.get("pan") or "").upper())
    if eff_gst and eff_pan and eff_gst[2:12] != eff_pan:
        raise ValueError("gstin characters 3-12 must match the institution's PAN.")
    eff_sc = out.get("state_code", str(cur.get("state_code") or "").upper())
    if eff_gst and eff_sc and eff_country == "india" and eff_gst[:2] != eff_sc:
        raise ValueError("gstin state prefix (first 2 digits) must match state_code.")

    for dk in ("contract_start_date", "contract_end_date"):
        if dk in data and data[dk] is not None:
            dv = str(data[dk]).strip()
            if dv:
                try:
                    _dt.date.fromisoformat(dv[:10])
                except ValueError as exc:
                    raise ValueError(f"{dk} must be an ISO date (YYYY-MM-DD).") from exc
                out[dk] = dv[:10]
            else:
                out[dk] = ""

    eff_start = out.get("contract_start_date", str(cur.get("contract_start_date") or ""))
    eff_end = out.get("contract_end_date", str(cur.get("contract_end_date") or ""))
    if eff_start and eff_end:
        if _dt.date.fromisoformat(eff_end[:10]) < _dt.date.fromisoformat(eff_start[:10]):
            raise ValueError("contract_end_date cannot be earlier than contract_start_date.")

    if "billing_same_as_address" in data and data["billing_same_as_address"] is not None:
        out["billing_same_as_address"] = bool(data["billing_same_as_address"])
    if "auto_expire_to_read_only" in data and data["auto_expire_to_read_only"] is not None:
        out["auto_expire_to_read_only"] = bool(data["auto_expire_to_read_only"])

    for qk in ("max_students", "max_faculty", "max_concurrent_candidates", "max_storage_mb"):
        if qk in data:
            qv = data[qk]
            if qv is None or qv == "":
                out[qk] = None
            else:
                try:
                    qi = int(qv)
                except (TypeError, ValueError) as exc:
                    raise ValueError(f"{qk} must be an integer or null.") from exc
                if qi < 0:
                    raise ValueError(f"{qk} cannot be negative.")
                out[qk] = qi

    return out


def format_tenant_institution_view(tenant: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Safe read-only institutional profile + entitlements for College ADMIN (excludes internal_notes!)."""
    t = tenant or {}
    out: Dict[str, Any] = {
        "id": t.get("id") or "",
        "slug": t.get("slug") or "",
        "display_name": t.get("display_name") or "",
        "status": t.get("status") or "ACTIVE",
        "effective_status": effective_tenant_status(t),
        "contract_expired": is_contract_expired(t),
        "plan_type": t.get("plan_type") or "PAYG",
        "active_semester_code": t.get("active_semester_code") or "",
        "seat_quota": t.get("seat_quota"),
        "unit_price_paise": t.get("unit_price_paise"),
        "gst_rate_bps": t.get("gst_rate_bps"),
        "is_sandbox": bool(t.get("is_sandbox")),
        "custom_domain": t.get("custom_domain") or "",
        "entitlements": parse_entitlements(t.get("entitlements"), default_if_empty=True),
        "entitlement_catalog": ENTITLEMENT_CATALOG,
    }
    for k in PROFILE_FIELDS:
        if k in PLATFORM_ONLY_FIELDS:
            continue
        out[k] = t.get(k)
    return out
