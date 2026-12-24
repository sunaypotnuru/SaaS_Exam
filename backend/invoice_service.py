from __future__ import annotations

import datetime as _dt
import html
import json
import re
import threading
import uuid
from typing import Any, Dict, List, Optional

from config import (
    BILLING_UNIT_PAISE,
    DEFAULT_SEMESTER_CODE,
    GST_RATE_BPS,
    INVOICE_PREFIX,
    SELLER_ADDRESS,
    SELLER_AUTHORIZED_SIGNATORY,
    SELLER_BANK_ACCOUNT_NAME,
    SELLER_BANK_ACCOUNT_NO,
    SELLER_BANK_BRANCH,
    SELLER_BANK_IFSC,
    SELLER_BANK_NAME,
    SELLER_BANK_UPI,
    SELLER_GSTIN,
    SELLER_LEGAL_NAME,
    SELLER_SAC_CODE,
    SELLER_STATE_CODE,
)
from database import ConflictError, repo, utcnow
from tenant_context import compute_billing_summary, get_tenant_by_id

_seq_lock = threading.Lock()
_inv_locks_guard = threading.Lock()
_inv_locks: Dict[str, threading.Lock] = {}


def _invoice_lock(invoice_id: str) -> threading.Lock:
    with _inv_locks_guard:
        if len(_inv_locks) > 4096:
            _inv_locks.clear()
        lk = _inv_locks.get(invoice_id)
        if lk is None:
            lk = threading.Lock()
            _inv_locks[invoice_id] = lk
        return lk


def _validate_iso_date(value: Optional[str], *, allow_empty: bool, field: str) -> str:
    s = (value or "").strip()[:32]
    if not s:
        if allow_empty:
            return ""
        raise ValueError(f"{field} must be YYYY-MM-DD.")
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", s):
        raise ValueError(f"{field} must be YYYY-MM-DD.")
    try:
        _dt.date.fromisoformat(s)
    except ValueError as exc:
        raise ValueError(f"{field} is not a valid calendar date.") from exc
    return s
_INVOICE_SERIAL_RE = re.compile(r"^[A-Z0-9/-]{1,16}$")
_IFSC_RE = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")
_GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$")
_ALLOWED_PAYMENT_MODES = frozenset({"NEFT", "RTGS", "IMPS", "CHEQUE", "OTHER"})
_ALLOWED_SAC_CODES = frozenset({"998315", "998314", "998313", "998316", "998319"})
ALLOWED_SAC_CODES = _ALLOWED_SAC_CODES
_BANK_SETTINGS_KEY = "seller_bank_details"
_INVOICE_CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; img-src data:; "
    "frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
)

_ONES = (
    "", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine",
    "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen",
    "Seventeen", "Eighteen", "Nineteen",
)
_TENS = (
    "", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety",
)


def invoice_print_headers() -> Dict[str, str]:
    return {
        "Cache-Control": "no-store",
        "Content-Security-Policy": _INVOICE_CSP,
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
    }


def _two_digit_words(n: int) -> str:
    if n < 20:
        return _ONES[n]
    return (_TENS[n // 10] + (" " + _ONES[n % 10] if n % 10 else "")).strip()


def _three_digit_words(n: int) -> str:
    if n < 100:
        return _two_digit_words(n)
    rem = n % 100
    return f"{_ONES[n // 100]} Hundred" + (f" {_two_digit_words(rem)}" if rem else "")


def indian_amount_in_words(paise: int) -> str:
    total = max(0, int(paise or 0))
    rupees, p = divmod(total, 100)
    if rupees == 0 and p == 0:
        return "Zero Rupees Only"
    parts: List[str] = []
    if rupees > 0:
        crore, rem = divmod(rupees, 10_000_000)
        lakh, rem = divmod(rem, 100_000)
        thousand, rem = divmod(rem, 1_000)
        if crore:
            parts.append(f"{indian_int_words(crore)} Crore")
        if lakh:
            parts.append(f"{_two_digit_words(lakh)} Lakh")
        if thousand:
            parts.append(f"{_two_digit_words(thousand)} Thousand")
        if rem:
            parts.append(_three_digit_words(rem))
        parts.append("Rupee" if rupees == 1 else "Rupees")
    if p > 0:
        if rupees > 0:
            parts.append("and")
        parts.append(f"{_two_digit_words(p)} Paise")
    return " ".join(parts) + " Only"


def indian_int_words(n: int) -> str:
    if n < 1000:
        return _three_digit_words(n)
    crore, rem = divmod(n, 10_000_000)
    lakh, rem = divmod(rem, 100_000)
    thousand, rem = divmod(rem, 1_000)
    out: List[str] = []
    if crore:
        out.append(f"{indian_int_words(crore)} Crore")
    if lakh:
        out.append(f"{_two_digit_words(lakh)} Lakh")
    if thousand:
        out.append(f"{_two_digit_words(thousand)} Thousand")
    if rem:
        out.append(_three_digit_words(rem))
    return " ".join(out)


def validate_ifsc(ifsc: str) -> str:
    clean = (ifsc or "").strip().upper()
    if clean and not _IFSC_RE.match(clean):
        raise ValueError("Invalid IFSC format (expected 11 chars like HDFC0001234).")
    return clean


def validate_gstin(gstin: str) -> str:
    clean = (gstin or "").strip().upper()
    if clean and not _GSTIN_RE.match(clean):
        raise ValueError("Invalid GSTIN format (expected 15 alphanumeric characters).")
    return clean


def validate_invoice_serial(inv_no: str) -> str:
    clean = (inv_no or "").strip().upper()
    if not _INVOICE_SERIAL_RE.match(clean):
        raise ValueError(f"Generated invoice number '{clean}' violates GST Rule 46 serial rules (<=16 chars, A-Z/0-9/-).")
    return clean


def get_supplier_bank_details() -> Dict[str, str]:
    defaults = {
        "account_name": SELLER_BANK_ACCOUNT_NAME,
        "bank_name": SELLER_BANK_NAME,
        "account_no": SELLER_BANK_ACCOUNT_NO,
        "ifsc": SELLER_BANK_IFSC,
        "branch": SELLER_BANK_BRANCH,
        "upi": SELLER_BANK_UPI,
        "authorized_signatory": SELLER_AUTHORIZED_SIGNATORY,
        "sac_code": SELLER_SAC_CODE,
    }
    rows = repo.select("system_settings", {"key": _BANK_SETTINGS_KEY}, limit=1)
    if rows and rows[0].get("value"):
        try:
            saved = json.loads(rows[0]["value"])
            if isinstance(saved, dict):
                for k in defaults:
                    if k in saved and saved[k] is not None:
                        defaults[k] = str(saved[k]).strip()
        except Exception:
            pass
    return defaults


def save_supplier_bank_details(payload: Dict[str, Any]) -> Dict[str, str]:
    cur = get_supplier_bank_details()
    for k in ("account_name", "bank_name", "account_no", "branch", "upi", "authorized_signatory"):
        if k in payload and payload[k] is not None:
            cur[k] = str(payload[k]).strip()[:120]
    if "ifsc" in payload and payload["ifsc"] is not None:
        cur["ifsc"] = validate_ifsc(str(payload["ifsc"]))
    if "sac_code" in payload and payload["sac_code"] is not None:
        sac = str(payload["sac_code"]).strip()
        if sac and sac not in _ALLOWED_SAC_CODES:
            raise ValueError(f"Unsupported SAC code '{sac}'.")
        cur["sac_code"] = sac or "998315"
    repo.upsert(
        "system_settings",
        {"key": _BANK_SETTINGS_KEY, "value": json.dumps(cur), "updated_at": utcnow()},
        on_conflict="key",
    )
    return cur


def current_financial_year(dt: Optional[_dt.datetime] = None) -> str:
    d = dt or _dt.datetime.now(_dt.timezone.utc)
    start_year = d.year if d.month >= 4 else d.year - 1
    return f"{start_year}-{str(start_year + 1)[-2:]}"


def _format_serial(fy: str, num: int) -> str:
    safe_prefix = re.sub(r"[^A-Z0-9]", "", (INVOICE_PREFIX or "EP").strip().upper())[:4] or "EP"
    fy_clean = fy.strip()
    candidate = f"{safe_prefix}/{fy_clean}/{num:04d}"
    if len(candidate) > 16 and re.match(r"^\d{4}-\d{2}$", fy_clean):
        candidate = f"{safe_prefix}/{fy_clean[2:]}/{num:04d}"
    return validate_invoice_serial(candidate)


def next_invoice_number(financial_year: Optional[str] = None) -> str:
    fy = (financial_year or current_financial_year()).strip()
    with _seq_lock:
        for _attempt in range(8):
            rows = repo.select("invoice_sequences", {"financial_year": fy}, limit=1)
            if rows:
                cur_n = int(rows[0].get("last_number") or 0)
                nxt = cur_n + 1
                updated = repo.update(
                    "invoice_sequences",
                    {"last_number": nxt, "updated_at": utcnow()},
                    {"financial_year": fy, "last_number": cur_n},
                )
                if updated:
                    return _format_serial(fy, nxt)
                continue
            nxt = 1
            try:
                repo.insert(
                    "invoice_sequences",
                    {"financial_year": fy, "last_number": nxt, "updated_at": utcnow()},
                )
                return _format_serial(fy, nxt)
            except ConflictError:
                continue
        raise RuntimeError(f"Failed to allocate sequential invoice number for FY {fy} after retries.")


def compute_gst_split(
    base_paise: int,
    gst_rate_bps: int,
    seller_state_code: str,
    buyer_state_code: str,
) -> Dict[str, int]:
    base = max(0, int(base_paise or 0))
    rate = max(0, int(gst_rate_bps or 0))
    gst_total = (base * rate + 5000) // 10000
    s_sc = (seller_state_code or "").strip().upper()
    b_sc = (buyer_state_code or "").strip().upper()
    if s_sc and b_sc and s_sc == b_sc:
        cgst = gst_total // 2
        sgst = gst_total - cgst
        igst = 0
    else:
        cgst = 0
        sgst = 0
        igst = gst_total
    return {
        "base_amount_paise": base,
        "cgst_paise": cgst,
        "sgst_paise": sgst,
        "igst_paise": igst,
        "gst_amount_paise": gst_total,
        "total_amount_paise": base + gst_total,
    }


def _format_buyer_address(tenant: Dict[str, Any]) -> str:
    if not tenant.get("billing_same_as_address", True) and tenant.get("billing_address"):
        return str(tenant["billing_address"]).strip()
    parts = [
        tenant.get("address_line1"),
        tenant.get("address_line2"),
        tenant.get("city"),
        tenant.get("district"),
        tenant.get("state"),
        tenant.get("postal_code"),
        tenant.get("country"),
    ]
    return ", ".join(str(p).strip() for p in parts if str(p or "").strip())


def format_invoice_dict(inv: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(inv)
    for k in (
        "base_amount_paise",
        "cgst_paise",
        "sgst_paise",
        "igst_paise",
        "gst_amount_paise",
        "total_amount_paise",
        "amount_paid_paise",
        "tds_deducted_paise",
        "unit_price_paise",
    ):
        val = int(out.get(k) or 0)
        out[k] = val
        out[k.replace("_paise", "_inr")] = round(val / 100.0, 2)
    settled = out["amount_paid_paise"] + out["tds_deducted_paise"]
    out["balance_due_paise"] = max(0, out["total_amount_paise"] - settled)
    out["balance_due_inr"] = round(out["balance_due_paise"] / 100.0, 2)
    if not out.get("amount_in_words"):
        out["amount_in_words"] = indian_amount_in_words(out["total_amount_paise"])
    return out


def list_invoice_payments(invoice_id: str, tenant_id: Optional[str] = None) -> List[Dict[str, Any]]:
    where: Dict[str, Any] = {"invoice_id": invoice_id}
    if tenant_id:
        where["tenant_id"] = tenant_id
    rows = repo.select("invoice_payments", where, order=[("created_at", True)])
    return [dict(r) for r in rows]


def list_tenant_invoices(tenant_id: str) -> List[Dict[str, Any]]:
    rows = repo.select(
        "tenant_invoices",
        {"tenant_id": tenant_id},
        order=[("created_at", True)],
    )
    out: List[Dict[str, Any]] = []
    for r in rows:
        item = format_invoice_dict(r)
        item["payments"] = list_invoice_payments(item["id"], tenant_id=tenant_id)
        out.append(item)
    return out


def get_invoice(invoice_id: str) -> Optional[Dict[str, Any]]:
    rows = repo.select("tenant_invoices", {"id": invoice_id}, limit=1)
    return dict(rows[0]) if rows else None


def generate_draft_invoice(
    tenant_id: str,
    semester_code: Optional[str],
    actor_email: str,
    *,
    due_date: str = "",
    notes: str = "",
    financial_year: Optional[str] = None,
    sac_code: Optional[str] = None,
    reverse_charge: bool = False,
) -> Dict[str, Any]:
    tenant = get_tenant_by_id(tenant_id)
    if not tenant:
        raise ValueError("Tenant not found.")
    sem = (semester_code or tenant.get("active_semester_code") or DEFAULT_SEMESTER_CODE).strip().upper()
    existing_invs = repo.select("tenant_invoices", {"tenant_id": tenant_id, "semester_code": sem})
    active_dup = next(
        (r for r in existing_invs if str(r.get("status") or "").upper() in ("DRAFT", "ISSUED", "PARTIALLY_PAID", "PAID")),
        None,
    )
    if active_dup:
        raise ConflictError(
            f"An active invoice ({active_dup.get('invoice_number')}, status={active_dup.get('status')}) "
            f"already exists for semester {sem}. Void it first before generating a new invoice."
        )
    summary = compute_billing_summary(tenant_id, semester_code=sem)
    base_paise = int(summary["base_amount_paise"])
    if base_paise <= 0 or int(summary["billable_students"]) <= 0:
        raise ValueError("Cannot generate an invoice with 0 billable students or INR 0.00 total.")
    gst_bps = int(tenant.get("gst_rate_bps") if tenant.get("gst_rate_bps") is not None else GST_RATE_BPS)
    unit_paise = int(tenant.get("unit_price_paise") if tenant.get("unit_price_paise") is not None else BILLING_UNIT_PAISE)
    seller_sc = SELLER_STATE_CODE
    buyer_sc = str(tenant.get("state_code") or "").strip().upper()
    seller_gstin = validate_gstin(SELLER_GSTIN)
    buyer_gstin = validate_gstin(str(tenant.get("gstin") or ""))
    bank = get_supplier_bank_details()
    eff_sac = (sac_code or bank.get("sac_code") or SELLER_SAC_CODE).strip()
    if eff_sac not in _ALLOWED_SAC_CODES:
        raise ValueError(f"Unsupported SAC code '{eff_sac}'.")
    ledger_rows = repo.select(
        "semester_billing_ledger",
        {"tenant_id": tenant_id, "semester_code": sem},
    )
    if ledger_rows:
        ledger_base = sum(max(0, int(r.get("unit_price_paise") or 0)) for r in ledger_rows)
        ledger_gst = sum(
            (max(0, int(r.get("unit_price_paise") or 0)) * max(0, int(r.get("gst_rate_bps") if r.get("gst_rate_bps") is not None else gst_bps)) + 5000) // 10000
            for r in ledger_rows
        )
        base_paise = ledger_base
        unit_paise = ledger_base // len(ledger_rows)
        if seller_sc and buyer_sc and seller_sc.upper() == buyer_sc.upper():
            cgst = ledger_gst // 2
            sgst = ledger_gst - cgst
            igst = 0
        else:
            cgst = 0
            sgst = 0
            igst = ledger_gst
        split = {
            "base_amount_paise": base_paise,
            "cgst_paise": cgst,
            "sgst_paise": sgst,
            "igst_paise": igst,
            "gst_amount_paise": ledger_gst,
            "total_amount_paise": base_paise + ledger_gst,
        }
    else:
        split = compute_gst_split(base_paise, gst_bps, seller_sc, buyer_sc)
    validated_ifsc = validate_ifsc(bank.get("ifsc") or "")
    validated_due = _validate_iso_date(due_date, allow_empty=True, field="due_date")
    fy = (financial_year or current_financial_year()).strip()
    inv_no = next_invoice_number(fy)
    now = utcnow()
    row = {
        "id": f"inv-{uuid.uuid4().hex[:16]}",
        "tenant_id": tenant_id,
        "invoice_number": inv_no,
        "financial_year": fy,
        "semester_code": sem,
        "status": "DRAFT",
        "seller_legal_name": SELLER_LEGAL_NAME or "ExamProctor Platform (Configure SELLER_LEGAL_NAME)",
        "seller_gstin": seller_gstin,
        "seller_state_code": seller_sc,
        "seller_address": SELLER_ADDRESS,
        "sac_code": eff_sac,
        "reverse_charge": bool(reverse_charge),
        "amount_in_words": indian_amount_in_words(split["total_amount_paise"]),
        "authorized_signatory": bank.get("authorized_signatory") or SELLER_AUTHORIZED_SIGNATORY,
        "credit_note_ref": "",
        "seller_bank_account_name": bank.get("account_name") or "",
        "seller_bank_name": bank.get("bank_name") or "",
        "seller_bank_account_no": bank.get("account_no") or "",
        "seller_bank_ifsc": validated_ifsc,
        "seller_bank_branch": bank.get("branch") or "",
        "seller_bank_upi": bank.get("upi") or "",
        "buyer_legal_name": str(tenant.get("legal_name") or tenant.get("display_name") or "").strip(),
        "buyer_gstin": buyer_gstin,
        "buyer_state_code": buyer_sc,
        "buyer_billing_address": _format_buyer_address(tenant),
        "billable_students": int(summary["billable_students"]),
        "unit_price_paise": unit_paise,
        "gst_rate_bps": gst_bps,
        **split,
        "amount_paid_paise": 0,
        "tds_deducted_paise": 0,
        "issued_at": None,
        "due_date": validated_due,
        "paid_at": None,
        "payment_reference": "",
        "voided_at": None,
        "void_reason": "",
        "notes": (notes or "").strip()[:1000],
        "created_by": (actor_email or "").strip().lower(),
        "created_at": now,
        "updated_at": now,
    }
    repo.insert("tenant_invoices", row)
    return format_invoice_dict(row)


def record_invoice_payment(
    invoice_id: str,
    *,
    utr_reference: str,
    payment_mode: str,
    payment_date: str,
    amount_received_paise: int,
    tds_deducted_paise: int = 0,
    tds_section_note: str = "",
    notes: str = "",
    recorded_by: str = "",
) -> Dict[str, Any]:
    inv = get_invoice(invoice_id)
    if not inv:
        raise LookupError("Invoice not found.")
    cur = str(inv.get("status") or "DRAFT").upper()
    if cur not in ("ISSUED", "PARTIALLY_PAID"):
        raise ValueError(f"Payments can only be recorded against ISSUED or PARTIALLY_PAID invoices (current: {cur}).")
    utr = (utr_reference or "").strip().upper()
    if not utr or len(utr) > 100:
        raise ValueError("A unique UTR/bank reference number (1–100 chars) is required.")
    mode = (payment_mode or "").strip().upper()
    if mode not in _ALLOWED_PAYMENT_MODES:
        raise ValueError(f"Invalid payment_mode '{mode}'. Allowed: {', '.join(sorted(_ALLOWED_PAYMENT_MODES))}.")
    pdate = _validate_iso_date(payment_date, allow_empty=False, field="payment_date")
    amt = int(amount_received_paise)
    tds = int(tds_deducted_paise or 0)
    if amt <= 0:
        raise ValueError("amount_received_paise must be greater than zero.")
    if tds < 0:
        raise ValueError("tds_deducted_paise cannot be negative.")
    with _invoice_lock(invoice_id):
        inv = get_invoice(invoice_id)
        if not inv:
            raise LookupError("Invoice not found.")
        cur = str(inv.get("status") or "DRAFT").upper()
        if cur not in ("ISSUED", "PARTIALLY_PAID"):
            raise ValueError(f"Payments can only be recorded against ISSUED or PARTIALLY_PAID invoices (current: {cur}).")
        existing_payments = list_invoice_payments(invoice_id, tenant_id=inv["tenant_id"])
        if any(str(p.get("utr_reference") or "").upper() == utr for p in existing_payments):
            raise ConflictError(f"UTR/reference '{utr}' has already been recorded.")
        global_dup = repo.select("invoice_payments", {"utr_reference": utr}, columns="id", limit=1)
        if global_dup:
            raise ConflictError(f"UTR/reference '{utr}' has already been recorded on another invoice.")
        total_due = int(inv.get("total_amount_paise") or 0)
        prev_paid = sum(int(p.get("amount_received_paise") or 0) for p in existing_payments)
        prev_tds = sum(int(p.get("tds_deducted_paise") or 0) for p in existing_payments)
        new_paid = prev_paid + amt
        new_tds = prev_tds + tds
        if new_paid + new_tds > total_due:
            remaining = max(0, total_due - (prev_paid + prev_tds))
            raise ValueError(
                f"Payment + TDS exceeds balance due ({remaining} paise remaining on invoice total {total_due} paise)."
            )
        now = utcnow()
        payment_row = {
            "id": f"pay-{uuid.uuid4().hex[:16]}",
            "tenant_id": inv["tenant_id"],
            "invoice_id": invoice_id,
            "utr_reference": utr,
            "payment_mode": mode,
            "payment_date": pdate,
            "amount_received_paise": amt,
            "tds_deducted_paise": tds,
            "tds_section_note": (tds_section_note or "").strip()[:200],
            "notes": (notes or "").strip()[:500],
            "recorded_by": (recorded_by or "").strip().lower(),
            "created_at": now,
        }
        repo.insert("invoice_payments", payment_row)
        new_status = "PAID" if (new_paid + new_tds == total_due) else "PARTIALLY_PAID"
        patch: Dict[str, Any] = {
            "status": new_status,
            "amount_paid_paise": new_paid,
            "tds_deducted_paise": new_tds,
            "payment_reference": utr,
            "updated_at": now,
        }
        if new_status == "PAID":
            patch["paid_at"] = now
        updated = repo.update(
            "tenant_invoices",
            patch,
            {"id": invoice_id, "tenant_id": inv["tenant_id"], "status": cur},
        )
        if not updated:
            raise ConflictError(f"Invoice status changed concurrently (expected {cur}).")
        out = format_invoice_dict({**inv, **patch})
        out["payments"] = list_invoice_payments(invoice_id, tenant_id=inv["tenant_id"])
        return {"invoice": out, "payment": payment_row}


def transition_invoice(
    invoice_id: str,
    target_status: str,
    *,
    payment_reference: str = "",
    void_reason: str = "",
    credit_note_ref: str = "",
    actor_email: str = "",
) -> Dict[str, Any]:
    inv = get_invoice(invoice_id)
    if not inv:
        raise LookupError("Invoice not found.")
    cur = str(inv.get("status") or "DRAFT").upper()
    tgt = target_status.strip().upper()
    if cur == "VOID":
        raise ValueError("VOID invoices are permanently immutable.")
    now = utcnow()
    patch: Dict[str, Any] = {"status": tgt, "updated_at": now}
    if tgt == "ISSUED":
        if cur != "DRAFT":
            raise ValueError(f"Only DRAFT invoices can be issued (current: {cur}).")
        if int(inv.get("billable_students") or 0) <= 0 or int(inv.get("total_amount_paise") or 0) <= 0:
            raise ValueError("Cannot issue an invoice with 0 billable students or INR 0.00 total.")
        patch["issued_at"] = now
    elif tgt == "PAID":
        if cur not in ("ISSUED", "PARTIALLY_PAID"):
            raise ValueError(f"Only ISSUED or PARTIALLY_PAID invoices can be marked paid (current: {cur}).")
        rem = int(inv.get("total_amount_paise") or 0) - (int(inv.get("amount_paid_paise") or 0) + int(inv.get("tds_deducted_paise") or 0))
        if rem > 0 and (payment_reference or "").strip():
            res = record_invoice_payment(
                invoice_id,
                utr_reference=payment_reference.strip(),
                payment_mode="NEFT",
                payment_date=now[:10],
                amount_received_paise=rem,
                recorded_by=actor_email,
            )
            return res["invoice"]
        if rem > 0:
            raise ValueError("Provide a unique UTR/bank reference or record bank transfer payment(s) covering the balance due.")
        patch["paid_at"] = now
        patch["payment_reference"] = (payment_reference or inv.get("payment_reference") or "").strip()[:200]
    elif tgt == "VOID":
        if not (void_reason or "").strip():
            raise ValueError("void_reason is required when voiding an invoice.")
        if cur in ("PAID", "PARTIALLY_PAID") and not (credit_note_ref or "").strip():
            raise ValueError("credit_note_ref is required when voiding a PAID or PARTIALLY_PAID invoice.")
        patch["voided_at"] = now
        patch["void_reason"] = void_reason.strip()[:500]
        if (credit_note_ref or "").strip():
            patch["credit_note_ref"] = credit_note_ref.strip().upper()[:40]
    else:
        raise ValueError(f"Unsupported invoice target status: {tgt}")
    updated = repo.update(
        "tenant_invoices",
        patch,
        {"id": invoice_id, "tenant_id": inv["tenant_id"], "status": cur},
    )
    if not updated:
        raise ConflictError(
            f"Invoice status changed concurrently (expected {cur}). Refresh and try again."
        )
    return format_invoice_dict({**inv, **patch})


def _inr(paise: int) -> str:
    return f"INR {paise // 100:,}.{paise % 100:02d}"


def render_invoice_html(inv: Dict[str, Any], payments: Optional[List[Dict[str, Any]]] = None) -> str:
    e = lambda v: html.escape(str(v or ""))
    inv = format_invoice_dict(inv)
    status = str(inv.get("status") or "DRAFT").upper()
    gst_pct = (int(inv.get("gst_rate_bps") or 0)) / 100.0
    is_intra = int(inv.get("cgst_paise") or 0) > 0 or int(inv.get("sgst_paise") or 0) > 0
    tax_rows = (
        f"<tr><td>CGST ({gst_pct / 2:.2f}%)</td><td class='num'>{_inr(int(inv.get('cgst_paise') or 0))}</td></tr>"
        f"<tr><td>SGST ({gst_pct / 2:.2f}%)</td><td class='num'>{_inr(int(inv.get('sgst_paise') or 0))}</td></tr>"
        if is_intra
        else f"<tr><td>IGST ({gst_pct:.2f}%)</td><td class='num'>{_inr(int(inv.get('igst_paise') or 0))}</td></tr>"
    )
    watermark = f"<div class='wm'>{e(status)}</div>" if status in ("DRAFT", "VOID", "PARTIALLY_PAID") else ""
    bank_lines = []
    if inv.get("seller_bank_account_name"):
        bank_lines.append(f"<div><strong>Account Name:</strong> {e(inv.get('seller_bank_account_name'))}</div>")
    if inv.get("seller_bank_name"):
        bank_lines.append(f"<div><strong>Bank:</strong> {e(inv.get('seller_bank_name'))}{(' · ' + e(inv.get('seller_bank_branch'))) if inv.get('seller_bank_branch') else ''}</div>")
    if inv.get("seller_bank_account_no"):
        bank_lines.append(f"<div><strong>Account No.:</strong> {e(inv.get('seller_bank_account_no'))}</div>")
    if inv.get("seller_bank_ifsc"):
        bank_lines.append(f"<div><strong>IFSC:</strong> {e(inv.get('seller_bank_ifsc'))}</div>")
    if inv.get("seller_bank_upi"):
        bank_lines.append(f"<div><strong>UPI:</strong> {e(inv.get('seller_bank_upi'))}</div>")
    bank_html = "".join(bank_lines) or "<div class='muted'>Configure supplier bank details in Platform Settings &rarr; Supplier &amp; Bank Details (NEFT / RTGS / IMPS).</div>"
    pay_list = payments if payments is not None else list_invoice_payments(str(inv.get("id") or ""), tenant_id=str(inv.get("tenant_id") or ""))
    pay_html = ""
    if pay_list:
        prows = "".join(
            f"<tr><td>{e(p.get('payment_date'))}</td><td>{e(p.get('payment_mode'))}</td><td>{e(p.get('utr_reference'))}</td>"
            f"<td class='num'>{_inr(int(p.get('amount_received_paise') or 0))}</td>"
            f"<td class='num'>{_inr(int(p.get('tds_deducted_paise') or 0))}</td>"
            f"<td>{e(p.get('tds_section_note') or p.get('notes') or '')}</td></tr>"
            for p in pay_list
        )
        pay_html = (
            "<h3>Recorded Bank-Transfer Payments</h3>"
            "<table><thead><tr><th>Date</th><th>Mode</th><th>UTR / Ref</th><th class='num'>Received</th><th class='num'>TDS</th><th>Note / Sec.</th></tr></thead>"
            f"<tbody>{prows}</tbody></table>"
        )
    rc_label = "Yes" if inv.get("reverse_charge") else "No"
    try:
        from platform_api import get_platform_branding

        pb = get_platform_branding()
        plat_name = pb.get("platform_name") or "ExamProctor"
        plat_logo = pb.get("logo_url") or ""
    except Exception:
        plat_name = "ExamProctor"
        plat_logo = ""
    logo_html = (
        f"<img src='{e(plat_logo)}' alt='' style='max-height:38px;max-width:140px;object-fit:contain;margin-bottom:6px;display:block;' />"
        if plat_logo
        else ""
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="robots" content="noindex, nofollow" />
<title>Invoice {e(inv.get('invoice_number'))}</title>
<style>
  body {{ font-family: system-ui, -apple-system, Segoe UI, sans-serif; color: #111827; margin: 32px; }}
  .card {{ max-width: 820px; margin: 0 auto; border: 1px solid #d1d5db; padding: 28px; position: relative; }}
  .wm {{ position: absolute; top: 38%; left: 22%; font-size: 62px; color: rgba(220,38,38,.10); transform: rotate(-22deg); font-weight: 800; pointer-events: none; }}
  .row {{ display: flex; justify-content: space-between; gap: 24px; margin-bottom: 18px; }}
  .box {{ border: 1px solid #e5e7eb; background: #f9fafb; padding: 12px 14px; border-radius: 6px; font-size: 13px; margin-top: 14px; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 14px; }}
  th, td {{ border: 1px solid #e5e7eb; padding: 8px 10px; text-align: left; font-size: 12.5px; }}
  th {{ background: #f3f4f6; }}
  .num {{ text-align: right; font-variant-numeric: tabular-nums; }}
  .total td {{ font-weight: 700; background: #f9fafb; font-size: 13.5px; }}
  .muted {{ color: #6b7280; font-size: 12px; }}
  .badge {{ display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 700; border: 1px solid #d1d5db; }}
  h3 {{ font-size: 13px; margin: 18px 0 4px; }}
  @page {{ size: A4; margin: 14mm; }}
  @media print {{ body {{ margin: 0; }} .card {{ border: none; padding: 0; max-width: none; }} .box, table {{ break-inside: avoid; }} }}
</style>
</head>
<body>
<div class="card">
  {watermark}
  <div class="row">
    <div>
      {logo_html}
      <h1 style="margin:0;font-size:22px;">TAX INVOICE</h1>
      <div class="muted">{e(plat_name)} · SAC: {e(inv.get('sac_code'))} · Reverse Charge: {rc_label}</div>
    </div>
    <div style="text-align:right;">
      <div><strong>{e(inv.get('invoice_number'))}</strong></div>
      <div class="muted">FY: {e(inv.get('financial_year'))} · Semester: {e(inv.get('semester_code'))}</div>
      <div class="badge">{e(status)}</div>
    </div>
  </div>
  <div class="row">
    <div>
      <div class="muted">SUPPLIER</div>
      <div><strong>{e(inv.get('seller_legal_name'))}</strong></div>
      <div>{e(inv.get('seller_address'))}</div>
      <div class="muted">GSTIN: {e(inv.get('seller_gstin') or 'Not configured')} · State Code: {e(inv.get('seller_state_code'))}</div>
    </div>
    <div style="text-align:right;">
      <div class="muted">BILLED TO / PLACE OF SUPPLY</div>
      <div><strong>{e(inv.get('buyer_legal_name'))}</strong></div>
      <div>{e(inv.get('buyer_billing_address'))}</div>
      <div class="muted">GSTIN: {e(inv.get('buyer_gstin') or 'Unregistered / Not supplied')} · State Code: {e(inv.get('buyer_state_code') or '-')}</div>
    </div>
  </div>
  <table>
    <thead>
      <tr><th>Description</th><th class="num">Students</th><th class="num">Unit Rate</th><th class="num">Taxable Value</th></tr>
    </thead>
    <tbody>
      <tr>
        <td>{e(plat_name)} SaaS Examination Platform — Semester {e(inv.get('semester_code'))}</td>
        <td class="num">{int(inv.get('billable_students') or 0)}</td>
        <td class="num">{_inr(int(inv.get('unit_price_paise') or 0))}</td>
        <td class="num">{_inr(int(inv.get('base_amount_paise') or 0))}</td>
      </tr>
    </tbody>
  </table>
  <table style="max-width:380px;margin-left:auto;">
    <tbody>
      <tr><td>Taxable Subtotal</td><td class="num">{_inr(int(inv.get('base_amount_paise') or 0))}</td></tr>
      {tax_rows}
      <tr class="total"><td>Total Payable</td><td class="num">{_inr(int(inv.get('total_amount_paise') or 0))}</td></tr>
      <tr><td>Paid (Bank Transfer)</td><td class="num">{_inr(int(inv.get('amount_paid_paise') or 0))}</td></tr>
      <tr><td>TDS Deducted</td><td class="num">{_inr(int(inv.get('tds_deducted_paise') or 0))}</td></tr>
      <tr class="total"><td>Balance Due</td><td class="num">{_inr(int(inv.get('balance_due_paise') or 0))}</td></tr>
    </tbody>
  </table>
  <div class="box"><strong>Amount in Words:</strong> {e(inv.get('amount_in_words'))}</div>
  <div class="box">
    <div class="muted" style="margin-bottom:4px;">SUPPLIER BANK DETAILS (NEFT / RTGS / IMPS)</div>
    {bank_html}
  </div>
  {pay_html}
  <p class="muted" style="margin-top:16px;">
    Issued: {e(inv.get('issued_at') or 'Draft')} · Due: {e(inv.get('due_date') or 'On Receipt')}
    {(' · Last Ref: ' + e(inv.get('payment_reference'))) if inv.get('payment_reference') else ''}
    {(' · Credit Note: ' + e(inv.get('credit_note_ref'))) if inv.get('credit_note_ref') else ''}
    {(' · Void Reason: ' + e(inv.get('void_reason'))) if inv.get('void_reason') else ''}
  </p>
  {f"<p class='muted'>Notes: {e(inv.get('notes'))}</p>" if inv.get('notes') else ''}
  <div class="row" style="margin-top:30px;margin-bottom:0;">
    <div class="muted">Computer-generated tax invoice. Use browser Print / Save as PDF.</div>
    <div style="text-align:right;font-size:12.5px;">
      <div><strong>For {e(inv.get('seller_legal_name'))}</strong></div>
      <div class="muted" style="margin-top:26px;">{e(inv.get('authorized_signatory') or SELLER_AUTHORIZED_SIGNATORY)}</div>
    </div>
  </div>
</div>
</body>
</html>"""
