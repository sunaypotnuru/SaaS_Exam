import json
import logging
from unittest import mock

import pytest


def test_seo_robots_favicon_strict_multitenant_and_headers(client):
    import main

    with mock.patch.object(main, "MULTI_TENANT_STRICT", True), mock.patch.object(
        main, "resolve_host", return_value=("not_found", None, "Unknown host")
    ):
        r_rob = client.get("/robots.txt", headers={"host": "unknown.example.test"})
        assert r_rob.status_code == 200
        assert "Disallow: /" in r_rob.text
        assert r_rob.headers.get("X-Robots-Tag") == "noindex, nofollow, noarchive"
        assert "no-cache" in r_rob.headers.get("Cache-Control", "")

        r_fav = client.get("/favicon.svg", headers={"host": "unknown.example.test"})
        assert r_fav.status_code == 200
        assert "svg" in r_fav.headers.get("content-type", "").lower()

        r_api = client.get("/api/public/branding", headers={"host": "unknown.example.test"})
        assert r_api.status_code == 404

    r_html = client.get("/")
    assert r_html.status_code == 200
    assert "noindex, nofollow, noarchive" in r_html.headers.get("X-Robots-Tag", "")
    assert "Host" in r_html.headers.get("Vary", "")
    assert "Authorization" in r_html.headers.get("Vary", "")

    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    assert "no-store" in r_health.headers.get("Cache-Control", "")
    assert "private" in r_health.headers.get("Cache-Control", "")
    assert "Host" in r_health.headers.get("Vary", "")
    assert "Authorization" in r_health.headers.get("Vary", "")
    assert r_health.headers.get("X-Process-Time-Ms") is not None


def test_assets_immutable_cache_header(client):
    import main

    assets_dir = main.REACT_DIST_DIR / "assets"
    js_files = sorted(assets_dir.glob("*.js")) if assets_dir.exists() else []
    if not js_files:
        pytest.skip("frontend/dist/assets not built")
    res = client.get(f"/assets/{js_files[0].name}")
    assert res.status_code == 200
    cc = res.headers.get("Cache-Control", "")
    assert "immutable" in cc and "max-age=31536000" in cc


def test_log_sanitization_redacts_bank_utr_ifsc_and_argon2():
    from main import _sanitize_log_message

    sample = (
        "utr_reference=UTR123456789 account_number=998877665544 ifsc=HDFC0001234 "
        "upi=test@bank $argon2id$v=19$m=19456,t=2,p=1$RG34lxerga7/mbml$5cQ8ig6EAdiImG65"
    )
    out = _sanitize_log_message(sample)
    assert "UTR123456789" not in out
    assert "998877665544" not in out
    assert "HDFC0001234" not in out
    assert "test@bank" not in out
    assert "5cQ8ig6EAdiImG65" not in out
    assert "***ARGON2_REDACTED***" in out


def test_http_metrics_ring_buffer_percentiles():
    import main_state

    for v in (10.0, 20.0, 30.0, 40.0, 100.0):
        main_state.record_http_metric(200, v)
    snap = main_state.get_http_metrics_snapshot()
    assert snap["latency_sample_count"] >= 5
    assert snap["latency_ms_p50"] >= 0.0
    assert snap["latency_ms_p95"] >= snap["latency_ms_p50"]
    assert snap["latency_ms_p99"] >= snap["latency_ms_p95"]


def test_slow_query_threshold_logs_json_warning(caplog):
    import database

    with mock.patch.object(database, "SLOW_QUERY_THRESHOLD_MS", 5):
        with caplog.at_level(logging.WARNING, logger="database"):
            database._log_slow_query("sqlite", "SELECT", "academic_students", 12.5)
    assert any("slow_query" in rec.message and "academic_students" in rec.message for rec in caplog.records)


def test_json_request_log_includes_slot_id_and_quiets_health(client, fac, caplog):
    import main

    with mock.patch.object(main, "LOG_FORMAT", "json"), mock.patch.object(main, "LOG_ACCESS_LEVEL", "INFO"):
        with caplog.at_level(logging.INFO, logger="main"):
            r_h = client.get("/api/health")
            assert r_h.status_code == 200
            r_s = client.get("/api/faculty/slots/SLOTTEST1/candidates", headers=fac)
            assert r_s.status_code in (200, 404)
    health_info = [
        rec.message for rec in caplog.records
        if rec.levelno == logging.INFO and '"/api/health"' in rec.message
    ]
    assert health_info == []
    slot_msgs = [
        json.loads(rec.message)
        for rec in caplog.records
        if rec.message.startswith("{") and "SLOTTEST1" in rec.message
    ]
    assert slot_msgs and slot_msgs[-1]["slot_id"] == "SLOTTEST1"


def test_extra_forbid_on_strict_models_and_agent_models_open(client):
    r_bad = client.post(
        "/api/faculty/login",
        json={"email": "x@y.z", "password": "pw", "unexpected_field": 123},
    )
    assert r_bad.status_code == 422

    import main
    assert main.AgentBeat.model_config.get("extra") != "forbid"
    assert main.AgentRegister.model_config.get("extra") != "forbid"
    assert main.AgentOsShutdownReq.model_config.get("extra") != "forbid"


def test_pagination_headers_and_bounds(client, fac):
    for i in range(4):
        client.post(
            "/api/faculty/subjects",
            headers=fac,
            json={"subject_code": f"PAG{i:02d}", "subject_name": f"Subject {i}", "department": "CSE"},
        )
    r1 = client.get("/api/faculty/subjects?limit=2&offset=0", headers=fac)
    assert r1.status_code == 200
    assert int(r1.headers["X-Total-Count"]) >= 4
    assert len(r1.json()["subjects"]) == 2
    r2 = client.get("/api/faculty/subjects?limit=2&offset=2", headers=fac)
    assert r2.status_code == 200
    ids1 = {s["id"] for s in r1.json()["subjects"]}
    ids2 = {s["id"] for s in r2.json()["subjects"]}
    assert ids1.isdisjoint(ids2)

    rs = client.get("/api/faculty/students?limit=5&offset=0", headers=fac)
    assert rs.status_code == 200
    assert "X-Total-Count" in rs.headers


def test_invoice_print_a4_css_and_blank_bank_notice():
    from invoice_service import render_invoice_html

    html_out = render_invoice_html(
        {
            "id": "inv-t1",
            "tenant_id": "t1",
            "invoice_number": "EP/2026-27/0001",
            "financial_year": "2026-27",
            "semester_code": "2026-ODD",
            "status": "DRAFT",
            "seller_legal_name": "Acme EdTech",
            "buyer_legal_name": "Test Univ",
            "billable_students": 1,
            "unit_price_paise": 10000,
            "base_amount_paise": 10000,
            "gst_rate_bps": 1800,
            "cgst_paise": 900,
            "sgst_paise": 900,
            "igst_paise": 0,
            "gst_amount_paise": 1800,
            "total_amount_paise": 11800,
            "amount_paid_paise": 0,
            "tds_deducted_paise": 0,
            "balance_due_paise": 11800,
            "amount_in_words": "Rupees One Hundred Eighteen Only",
        },
        payments=[],
    )
    assert "@page" in html_out and "size: A4" in html_out
    assert "not yet configured" in html_out.lower() or "configure" in html_out.lower()
