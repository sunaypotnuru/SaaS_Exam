"""
===============================================================================
EXAMPROCTOR — GST INVOICE SERVICE (EXACT INTEGER PAISE MATH)
===============================================================================
Creates, transitions, and renders FY-scoped sequential GST invoices for B2B
college SaaS billing. All arithmetic uses integer paise (zero float drift).
`sac_code` defaults to env `SELLER_SAC_CODE` (`998314` placeholder — verify
with a Chartered Accountant before issuing live tax invoices).
===============================================================================
"""

from __future__ import annotations

import datetime as _dt
import html
import threading
import uuid
from typing import Any, Dict, List, Optional

from config import (
    BILLING_UNIT_PAISE,
    DEFAULT_SEMESTER_CODE,
    GST_RATE_BPS,
    INVOICE_PREFIX,
    SELLER_ADDRESS,
    SELLER_GSTIN,
    SELLER_LEGAL_NAME,
    SELLER_SAC_CODE,
    SELLER_STATE_CODE,
)
from database import ConflictError, repo, utcnow
from tenant_context import compute_billing_summary, get_tenant_by_id

_seq_lock = threading.Lock()


def current_financial_year(dt: Optional[_dt.datetime] = None) -> str:
    """Return Indian Financial Year string (Apr–Mar), e.g., '2026-27'."""
    d = dt or _dt.datetime.now(_dt.timezone.utc)
    start_year = d.year if d.month >= 4 else d.year - 1
    return f"{start_year}-{str(start_year + 1)[-2:]}"


def next_invoice_number(financial_year: Optional[str] = None) -> str:
    """Atomically allocate the next sequential invoice number for the given FY (GST Rule 46 <= 16 chars)."""
    fy = (financial_year or current_financial_year()).strip()
    safe_prefix = (INVOICE_PREFIX or "EP").strip().upper()[:4] or "EP"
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
                    inv_no = f"{safe_prefix}/{fy}/{nxt:04d}"
                    if len(inv_no) > 16:
                        raise ValueError(f"Generated invoice number '{inv_no}' exceeds GST Rule 46 16-character limit.")
                    return inv_no
                continue
            nxt = 1
            try:
                repo.insert(
                    "invoice_sequences",
                    {"financial_year": fy, "last_number": nxt, "updated_at": utcnow()},
                )
                inv_no = f"{safe_prefix}/{fy}/{nxt:04d}"
                if len(inv_no) > 16:
                    raise ValueError(f"Generated invoice number '{inv_no}' exceeds GST Rule 46 16-character limit.")
                return inv_no
            except ConflictError:
                continue
        raise RuntimeError(f"Failed to allocate sequential invoice number for FY {fy} after retries.")


def compute_gst_split(
    base_paise: int,
    gst_rate_bps: int,
    seller_state_code: str,
    buyer_state_code: str,
) -> Dict[str, int]:
    """Compute exact integer-paise CGST+SGST (intra-state) or IGST (inter-state)."""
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
        "unit_price_paise",
    ):
        val = int(out.get(k) or 0)
        out[k] = val
        out[k.replace("_paise", "_inr")] = round(val / 100.0, 2)
    return out


def list_tenant_invoices(tenant_id: str) -> List[Dict[str, Any]]:
    rows = repo.select(
        "tenant_invoices",
        {"tenant_id": tenant_id},
        order=[("created_at", True)],
    )
    return [format_invoice_dict(r) for r in rows]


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
) -> Dict[str, Any]:
    tenant = get_tenant_by_id(tenant_id)
    if not tenant:
        raise ValueError("Tenant not found.")
    sem = (semester_code or tenant.get("active_semester_code") or DEFAULT_SEMESTER_CODE).strip().upper()
    existing_invs = repo.select("tenant_invoices", {"tenant_id": tenant_id, "semester_code": sem})
    active_dup = next(
        (r for r in existing_invs if str(r.get("status") or "").upper() in ("DRAFT", "ISSUED", "PAID")),
        None,
    )
    if active_dup:
        raise ConflictError(
            f"An active invoice ({active_dup.get('invoice_number')}, status={active_dup.get('status')}) "
            f"already exists for semester {sem}. Void it first before generating a new invoice."
        )
    summary = compute_billing_summary(tenant_id, semester_code=sem)
    base_paise = int(summary["base_amount_paise"])
    gst_bps = int(tenant.get("gst_rate_bps") if tenant.get("gst_rate_bps") is not None else GST_RATE_BPS)
    unit_paise = int(tenant.get("unit_price_paise") if tenant.get("unit_price_paise") is not None else BILLING_UNIT_PAISE)
    seller_sc = SELLER_STATE_CODE
    buyer_sc = str(tenant.get("state_code") or "").strip().upper()
    # Sum actual GST from immutable semester ledger rows to preserve mixed-rate accuracy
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
        "seller_gstin": SELLER_GSTIN,
        "seller_state_code": seller_sc,
        "seller_address": SELLER_ADDRESS,
        "sac_code": SELLER_SAC_CODE,
        "buyer_legal_name": str(tenant.get("legal_name") or tenant.get("display_name") or "").strip(),
        "buyer_gstin": str(tenant.get("gstin") or "").strip().upper(),
        "buyer_state_code": buyer_sc,
        "buyer_billing_address": _format_buyer_address(tenant),
        "billable_students": int(summary["billable_students"]),
        "unit_price_paise": unit_paise,
        "gst_rate_bps": gst_bps,
        **split,
        "issued_at": None,
        "due_date": (due_date or "").strip()[:32],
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


def transition_invoice(
    invoice_id: str,
    target_status: str,
    *,
    payment_reference: str = "",
    void_reason: str = "",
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
        patch["issued_at"] = now
    elif tgt == "PAID":
        if cur != "ISSUED":
            raise ValueError(f"Only ISSUED invoices can be marked paid (current: {cur}).")
        patch["paid_at"] = now
        patch["payment_reference"] = (payment_reference or "").strip()[:200]
    elif tgt == "VOID":
        if not (void_reason or "").strip():
            raise ValueError("void_reason is required when voiding an invoice.")
        patch["voided_at"] = now
        patch["void_reason"] = void_reason.strip()[:500]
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


def render_invoice_html(inv: Dict[str, Any]) -> str:
    """Render an XSS-safe printable GST tax invoice HTML document."""
    e = lambda v: html.escape(str(v or ""))
    status = str(inv.get("status") or "DRAFT").upper()
    gst_pct = (int(inv.get("gst_rate_bps") or 0)) / 100.0
    is_intra = int(inv.get("cgst_paise") or 0) > 0 or int(inv.get("sgst_paise") or 0) > 0
    tax_rows = (
        f"<tr><td>CGST ({gst_pct / 2:.2f}%)</td><td class='num'>{_inr(int(inv.get('cgst_paise') or 0))}</td></tr>"
        f"<tr><td>SGST ({gst_pct / 2:.2f}%)</td><td class='num'>{_inr(int(inv.get('sgst_paise') or 0))}</td></tr>"
        if is_intra
        else f"<tr><td>IGST ({gst_pct:.2f}%)</td><td class='num'>{_inr(int(inv.get('igst_paise') or 0))}</td></tr>"
    )
    watermark = f"<div class='wm'>{e(status)}</div>" if status in ("DRAFT", "VOID") else ""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>Invoice {e(inv.get('invoice_number'))}</title>
<style>
  body {{ font-family: system-ui, -apple-system, Segoe UI, sans-serif; color: #111827; margin: 32px; }}
  .card {{ max-width: 780px; margin: 0 auto; border: 1px solid #d1d5db; padding: 28px; position: relative; }}
  .wm {{ position: absolute; top: 40%; left: 30%; font-size: 72px; color: rgba(220,38,38,.12); transform: rotate(-22deg); font-weight: 800; pointer-events: none; }}
  .row {{ display: flex; justify-content: space-between; gap: 24px; margin-bottom: 20px; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 16px; }}
  th, td {{ border: 1px solid #e5e7eb; padding: 10px 12px; text-align: left; font-size: 13px; }}
  th {{ background: #f3f4f6; }}
  .num {{ text-align: right; font-variant-numeric: tabular-nums; }}
  .total td {{ font-weight: 700; background: #f9fafb; font-size: 14px; }}
  .muted {{ color: #6b7280; font-size: 12px; }}
  .badge {{ display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 700; border: 1px solid #d1d5db; }}
  @media print {{ body {{ margin: 0; }} .card {{ border: none; }} .no-print {{ display: none; }} }}
</style>
</head>
<body>
<div class="card">
  {watermark}
  <div class="row">
    <div>
      <h1 style="margin:0;font-size:22px;">TAX INVOICE</h1>
      <div class="muted">SAC: {e(inv.get('sac_code'))} (placeholder — verify with CA)</div>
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
      <div class="muted">BILLED TO</div>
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
        <td>ExamProctor SaaS Examination Platform — Semester {e(inv.get('semester_code'))}</td>
        <td class="num">{int(inv.get('billable_students') or 0)}</td>
        <td class="num">{_inr(int(inv.get('unit_price_paise') or 0))}</td>
        <td class="num">{_inr(int(inv.get('base_amount_paise') or 0))}</td>
      </tr>
    </tbody>
  </table>
  <table style="max-width:340px;margin-left:auto;">
    <tbody>
      <tr><td>Taxable Subtotal</td><td class="num">{_inr(int(inv.get('base_amount_paise') or 0))}</td></tr>
      {tax_rows}
      <tr class="total"><td>Total Payable</td><td class="num">{_inr(int(inv.get('total_amount_paise') or 0))}</td></tr>
    </tbody>
  </table>
  <p class="muted" style="margin-top:20px;">
    Issued: {e(inv.get('issued_at') or 'Draft')} · Due: {e(inv.get('due_date') or 'On Receipt')}
    {(' · Paid Ref: ' + e(inv.get('payment_reference'))) if inv.get('payment_reference') else ''}
    {(' · Void Reason: ' + e(inv.get('void_reason'))) if inv.get('void_reason') else ''}
  </p>
  {f"<p class='muted'>Notes: {e(inv.get('notes'))}</p>" if inv.get('notes') else ''}
  <button class="no-print" onclick="window.print()">Print / Save PDF</button>
</div>
</body>
</html>"""
