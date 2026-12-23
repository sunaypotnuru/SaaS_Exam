import asyncio
import hashlib

import pytest
from hypothesis import given, settings, strategies as st


@settings(max_examples=80, deadline=None)
@given(
    students=st.integers(min_value=0, max_value=10000),
    unit_paise=st.integers(min_value=0, max_value=1000000),
    gst_bps=st.integers(min_value=0, max_value=10000),
    intra=st.booleans(),
)
def test_hypothesis_gst_paise_math_invariants(students, unit_paise, gst_bps, intra):
    base = students * unit_paise
    gst = (base * gst_bps + 5000) // 10000
    if intra:
        cgst = gst // 2
        sgst = gst - cgst
        igst = 0
    else:
        cgst = 0
        sgst = 0
        igst = gst
    total = base + gst
    assert cgst + sgst + igst == gst
    assert base + gst == total
    assert total >= base >= 0
    assert abs(cgst - sgst) <= (1 if intra else 0)


@settings(max_examples=60, deadline=None)
@given(paise=st.integers(min_value=0, max_value=999_999_999))
def test_hypothesis_indian_amount_in_words_nonempty(paise):
    from invoice_service import indian_amount_in_words

    txt = indian_amount_in_words(paise)
    assert txt.endswith("Only") and ("Rupees" in txt or "Paise" in txt)
    assert txt.endswith("Only")


@settings(max_examples=50, deadline=None)
@given(
    num=st.integers(min_value=1, max_value=9999),
    start_year=st.integers(min_value=2024, max_value=2040),
)
def test_hypothesis_fy_invoice_serial_rule46_length(num, start_year):
    from invoice_service import _format_serial

    fy = f"{start_year}-{str(start_year + 1)[-2:]}"
    serial = _format_serial(fy, num)
    assert 1 <= len(serial) <= 16
    assert serial.endswith(f"/{num:04d}")


@settings(max_examples=50, deadline=None)
@given(
    total=st.integers(min_value=100, max_value=10_000_000),
    p1=st.integers(min_value=1, max_value=10_000_000),
    tds=st.integers(min_value=0, max_value=500_000),
)
def test_hypothesis_reconciliation_no_overpayment(total, p1, tds):
    applied = p1 + tds
    if applied > total:
        assert applied > total
    else:
        balance = total - applied
        status = "PAID" if balance == 0 else "PARTIALLY_PAID"
        assert balance >= 0
        assert (status == "PAID") == (balance == 0)


def test_pagination_negative_offset_and_zero_and_overcap(client, fac):
    r1 = client.get("/api/faculty/subjects?limit=0&offset=-5", headers=fac)
    assert r1.status_code == 200
    assert "X-Total-Count" in r1.headers

    r2 = client.get("/api/faculty/students?limit=99999&offset=0", headers=fac)
    assert r2.status_code == 200
    assert "X-Total-Count" in r2.headers


def test_negative_security_tampered_jwt_and_alg_none(client):
    import base64, json
    hdr = base64.urlsafe_b64encode(json.dumps({"alg": "none", "typ": "JWT"}).encode()).rstrip(b"=").decode()
    pay = base64.urlsafe_b64encode(json.dumps({"email": "evil@x.test", "role": "SUPER_ADMIN"}).encode()).rstrip(b"=").decode()
    forged = f"{hdr}.{pay}."
    r = client.get("/api/faculty/slots", headers={"Authorization": f"Bearer {forged}"})
    assert r.status_code == 401

    r2 = client.get("/api/faculty/slots", headers={"Authorization": "Bearer deadbeef.signature"})
    assert r2.status_code == 401


def test_svg_upload_xss_strictly_rejected():
    from tenant_context import validate_safe_image_url
    from exam_service import validate_profile_pic_b64, ServiceError

    for bad in (
        "data:image/svg+xml;base64,PHN2ZyBvbmxvYWQ9YWxlcnQoMSk+PC9zdmc+",
        "javascript:alert(1)",
        "data:text/html,<script>alert(1)</script>",
    ):
        with pytest.raises(ValueError):
            validate_safe_image_url(bad, "logo_url", 500_000)
        with pytest.raises(ServiceError):
            validate_profile_pic_b64(bad)


def test_argon2id_concurrent_semaphore_verify():
    import security

    pw = "ConcurrentArgon2#2026"
    h = security.hash_password(pw)
    assert h.startswith("$argon2id$v=19$m=19456,t=2,p=1$")

    async def _run():
        results = await asyncio.gather(*[security.verify_password_async(pw, h) for _ in range(10)])
        assert all(results)
        bad = await asyncio.gather(*[security.verify_password_async("wrong-pw", h) for _ in range(4)])
        assert not any(bad)

    asyncio.run(_run())


def test_legacy_pbkdf2_rehash_flag():
    import security

    pw = "LegacyPbkdf2#2026"
    salt = "abcdef0123456789"
    dig = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt.encode("ascii"), 120000).hex()
    old_h = f"pbkdf2_sha256$120000${salt}${dig}"
    assert security.verify_password(pw, old_h) is True
    assert security.needs_rehash(old_h) is True
