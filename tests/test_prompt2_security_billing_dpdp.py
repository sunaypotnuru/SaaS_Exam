from __future__ import annotations

import asyncio
import hashlib
from unittest import mock

import pytest

from database import repo
import invoice_service
import security


def test_argon2id_hash_verify_legacy_rehash_and_async():
    h = security.hash_password("StrongPass!2026")
    assert h.startswith("$argon2id$v=19$m=19456,t=2,p=1$")
    assert security.verify_password("StrongPass!2026", h) is True
    assert security.verify_password("WrongPass!2026", h) is False
    assert security.needs_rehash(h) is False

    salt = "0123456789abcdef0123456789abcdef"
    legacy_digest = hashlib.pbkdf2_hmac("sha256", b"LegacyPass!2026", salt.encode("ascii"), 120000).hex()
    legacy_hash = f"pbkdf2_sha256$120000${salt}${legacy_digest}"
    assert security.verify_password("LegacyPass!2026", legacy_hash) is True
    assert security.verify_password("WrongPass!2026", legacy_hash) is False
    assert security.needs_rehash(legacy_hash) is True

    async def _run():
        ah = await security.hash_password_async("AsyncPass!2026")
        assert ah.startswith("$argon2id$")
        assert await security.verify_password_async("AsyncPass!2026", ah) is True
        assert await security.verify_password_async("Nope!2026", ah) is False

    asyncio.run(_run())


def test_indian_amount_in_words_and_validators():
    assert invoice_service.indian_amount_in_words(0) == "Zero Rupees Only"
    assert invoice_service.indian_amount_in_words(100) == "One Rupee Only"
    assert invoice_service.indian_amount_in_words(11800) == "One Hundred Eighteen Rupees Only"
    assert invoice_service.indian_amount_in_words(12345678) == "One Lakh Twenty Three Thousand Four Hundred Fifty Six Rupees and Seventy Eight Paise Only"
    assert invoice_service.indian_amount_in_words(1000000000) == "One Crore Rupees Only"
    assert invoice_service.validate_ifsc("HDFC0001234") == "HDFC0001234"
    with pytest.raises(ValueError):
        invoice_service.validate_ifsc("BADIFSC")
    assert invoice_service.validate_invoice_serial("INV/26-27/0001") == "INV/26-27/0001"
    with pytest.raises(ValueError):
        invoice_service.validate_invoice_serial("TOOLONG/2026-27/00001")


def test_bank_transfer_gst_invoice_lifecycle_and_strict_csp(client, monkeypatch):
    from database import utcnow
    from tenant_context import get_tenant_by_id, invalidate_tenant_cache

    monkeypatch.setattr(invoice_service, "SELLER_STATE_CODE", "27")
    tid = "tenant-default"
    repo.update(
        "tenants",
        {"state_code": "27", "active_semester_code": "2026-P2", "unit_price_paise": 10000, "gst_rate_bps": 1800},
        {"id": tid},
    )
    invalidate_tenant_cache(tid)
    repo.insert(
        "semester_billing_ledger",
        [
            {
                "id": "led-p2-1",
                "tenant_id": tid,
                "semester_code": "2026-P2",
                "student_id": "stu-p2-1",
                "roll_number_snapshot": "P2R1",
                "first_slot_id": "slot-p2",
                "billable_at": utcnow(),
                "unit_price_paise": 10000,
                "gst_rate_bps": 1800,
            }
        ],
    )
    bank = invoice_service.save_supplier_bank_details(
        {
            "account_name": "<script>alert(1)</script> ExamProctor",
            "bank_name": "HDFC Bank",
            "account_no": "00001234567890",
            "ifsc": "HDFC0001234",
            "branch": "Mumbai",
            "upi": "examproctor@hdfc",
            "sac_code": "998315",
        }
    )
    assert bank["ifsc"] == "HDFC0001234"
    inv = invoice_service.generate_draft_invoice(
        tid, "2026-P2", "founder@test.local", sac_code="998315", reverse_charge=False
    )
    assert len(inv["invoice_number"]) <= 16
    assert inv["cgst_paise"] == 900 and inv["sgst_paise"] == 900 and inv["igst_paise"] == 0
    assert inv["total_amount_paise"] == 11800
    assert inv["sac_code"] == "998315"

    with pytest.raises(ValueError):
        invoice_service.record_invoice_payment(
            inv["id"],
            utr_reference="UTR-DRAFT",
            payment_mode="NEFT",
            payment_date="2026-12-23",
            amount_received_paise=5000,
        )

    issued = invoice_service.transition_invoice(inv["id"], "ISSUED")
    assert issued["status"] == "ISSUED"

    p1 = invoice_service.record_invoice_payment(
        inv["id"],
        utr_reference="UTR-P2-001",
        payment_mode="NEFT",
        payment_date="2026-12-23",
        amount_received_paise=5000,
        tds_deducted_paise=1000,
        tds_section_note="Sec. 393(1) Income-tax Act 2025",
    )
    assert p1["invoice"]["status"] == "PARTIALLY_PAID"
    assert p1["invoice"]["balance_due_paise"] == 5800

    with pytest.raises(Exception):
        invoice_service.record_invoice_payment(
            inv["id"],
            utr_reference="UTR-P2-001",
            payment_mode="RTGS",
            payment_date="2026-12-23",
            amount_received_paise=1000,
        )

    with pytest.raises(ValueError):
        invoice_service.record_invoice_payment(
            inv["id"],
            utr_reference="UTR-OVERPAY",
            payment_mode="IMPS",
            payment_date="2026-12-23",
            amount_received_paise=99999,
        )

    p2 = invoice_service.record_invoice_payment(
        inv["id"],
        utr_reference="UTR-P2-002",
        payment_mode="RTGS",
        payment_date="2026-12-24",
        amount_received_paise=5800,
    )
    assert p2["invoice"]["status"] == "PAID"
    assert p2["invoice"]["balance_due_paise"] == 0

    html_out = invoice_service.render_invoice_html(p2["invoice"])
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_out
    assert "<script>" not in html_out
    assert "onclick=" not in html_out
    assert "HDFC0001234" in html_out
    assert "One Hundred Eighteen Rupees Only" in html_out
    hdrs = invoice_service.invoice_print_headers()
    assert "default-src 'none'" in hdrs["Content-Security-Policy"]
    assert "unsafe-eval" not in hdrs["Content-Security-Policy"]

    voided = invoice_service.transition_invoice(inv["id"], "VOID", void_reason="Duplicate billing", credit_note_ref="CN/26-27/0001")
    assert voided["status"] == "VOID"
    assert voided["credit_note_ref"] == "CN/26-27/0001"
    assert get_tenant_by_id(tid) is not None


def test_dpdp_export_and_anonymize_scrubs_db_and_disk(tmp_path):
    from database import utcnow
    from exam_service import service
    from snapshot_manager import snapshot_manager

    tid = "tenant-default"
    roll = "DPDP001"
    slot_id = "slot-dpdp-1"
    now = utcnow()
    repo.insert(
        "exam_slots",
        {
            "id": slot_id,
            "tenant_id": tid,
            "exam_lab_id": "DPDP-LAB-1",
            "exam_title": "DPDP Test",
            "entry_password": "111",
            "viva_password": "222",
            "finish_password": "333",
            "status": "COMPLETED",
        },
    )
    repo.insert(
        "academic_students",
        {
            "id": "stu-dpdp-1",
            "tenant_id": tid,
            "roll_number": roll,
            "full_name": "Secret Student Name",
            "year": "2nd Year",
            "email": "secret.student@example.edu",
            "password_hash": security.hash_password("DpdpPass!2026"),
            "profile_pic_b64": "data:image/png;base64,AAAA",
            "is_active": True,
            "created_at": now,
            "updated_at": now,
        },
    )
    repo.insert(
        "candidates",
        {
            "id": "cand-dpdp-1",
            "tenant_id": tid,
            "slot_id": slot_id,
            "student_id": "stu-dpdp-1",
            "roll_number": roll,
            "full_name": "Secret Student Name",
            "password_hash": security.hash_password("DpdpPass!2026"),
            "first_snapshot_b64": "data:image/jpeg;base64,FIRST",
            "latest_snapshot_b64": "data:image/jpeg;base64,LATEST",
            "created_at": now,
            "updated_at": now,
        },
    )
    snap_dir = snapshot_manager.get_snapshot_dir(slot_id, roll, create=True, tenant_id=tid)
    (snap_dir / f"{roll}.jpg").write_bytes(b"\xff\xd8\xff")
    assert snap_dir.is_dir()

    exp = service.export_student_dpdp_data(tid, roll)
    assert exp["profile"]["email"] == "secret.student@example.edu"
    assert "password_hash" not in exp["profile"]

    res = service.anonymize_student_dpdp(tid, roll, "admin@test.local", "ADMIN", reason="DPDP erasure request")
    assert res["success"] is True
    assert res["snapshot_dirs_removed"] == 1
    assert not snap_dir.exists()

    stu_after = repo.select("academic_students", {"id": "stu-dpdp-1"}, limit=1)[0]
    assert stu_after["is_anonymized"] is True
    assert stu_after["email"] == ""
    assert stu_after["profile_pic_b64"] == ""
    assert "Secret Student Name" not in stu_after["full_name"]

    cand_after = repo.select("candidates", {"id": "cand-dpdp-1"}, limit=1)[0]
    assert cand_after["first_snapshot_b64"] == ""
    assert cand_after["latest_snapshot_b64"] == ""
    assert "Secret Student Name" not in cand_after["full_name"]


def test_client_logo_ssrf_guard():
    from client_agent import app_main

    assert app_main._decode_logo_bytes("http://uai.10.0.11.155.sslip.io", "file:///etc/passwd") is None
    assert app_main._decode_logo_bytes("http://uai.10.0.11.155.sslip.io", "http://169.254.169.254/latest/meta-data/") is None
    with mock.patch("urllib.request.urlopen") as m_open:
        assert app_main._decode_logo_bytes("http://uai.10.0.11.155.sslip.io", "http://evil.example/logo.png") is None
        m_open.assert_not_called()


def test_security_headers_no_xss_protection_and_branding_locked(client):
    r = client.get("/api/health/live")
    assert r.status_code == 200
    assert "x-xss-protection" not in {k.lower() for k in r.headers.keys()}
    assert "default-src 'none'" in r.headers.get("content-security-policy", "")
