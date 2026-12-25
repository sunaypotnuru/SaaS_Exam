import uuid
from unittest.mock import patch

import pytest

import entitlements
import shared_state
import tenant_context
from database import repo
from events import EventHub
from exam_service import ServiceError, service
from security import AccountLockout, decrypt_slot_pin, validate_upload_file, verify_download_ticket


def test_parse_entitlements_fails_closed_on_corrupt_json():
    res = entitlements.parse_entitlements("{not-valid-json", default_if_empty=True)
    assert all(v is False for v in res.values())
    res_bad_type = entitlements.parse_entitlements([1, 2, 3], default_if_empty=True)
    assert all(v is False for v in res_bad_type.values())
    res_partial = entitlements.parse_entitlements({"coding_lab": True}, default_if_empty=True)
    assert res_partial["coding_lab"] is True
    for k in entitlements.NEW_TENANT_DEFAULT_FALSE_KEYS:
        assert res_partial[k] is False


def test_validate_safe_image_url_allows_svg_path_prefix_but_blocks_svg_ext():
    ok_url = "https://cdn.example.com/svg-assets/college-logo.png"
    assert tenant_context.validate_safe_image_url(ok_url, "logo_url", 1000) == ok_url
    with pytest.raises(ValueError):
        tenant_context.validate_safe_image_url("https://cdn.example.com/logo.svg", "logo_url", 1000)
    with pytest.raises(ValueError):
        tenant_context.validate_safe_image_url("data:image/svg+xml;base64,PHN2Zz4=", "logo_url", 1000)


def test_validate_branding_patch_rejects_blank_display_name():
    with pytest.raises(ValueError):
        tenant_context.validate_branding_patch({"display_name": "   "}, {})


def test_sslip_wildcard_disabled_in_strict_mode(monkeypatch):
    monkeypatch.setattr(tenant_context, "MULTI_TENANT_STRICT", True)
    monkeypatch.setattr(tenant_context, "ALLOWED_BASE_DOMAINS", ["exams.example.edu"])
    mode, tenant, _msg = tenant_context.resolve_host("default.10.0.11.155.sslip.io")
    assert mode == "not_found" and tenant is None


def test_validate_upload_file_dotdot_in_name_and_reserved_parent():
    validate_upload_file("report..v2.py", "print(1)\n")
    with pytest.raises(ValueError):
        validate_upload_file("../escape.py", "print(1)\n")
    with pytest.raises(ValueError):
        validate_upload_file("CON/main.py", "print(1)\n")
    with pytest.raises(ValueError):
        validate_upload_file("COM0.txt", "hi")


def test_decrypt_slot_pin_and_download_ticket_non_ascii():
    assert decrypt_slot_pin("enc:v1:!!!not-base64!!!") == ""
    assert verify_download_ticket("dt1.e30.non_ascii_é", "/api/x") is None


def test_account_lockout_redis_keys_are_tenant_scoped():
    lockout = AccountLockout()
    with patch("tenant_context.current_tenant_id", return_value="tenant-a"):
        k_a = lockout._redis_keys("ROLL1")
    with patch("tenant_context.current_tenant_id", return_value="tenant-b"):
        k_b = lockout._redis_keys("ROLL1")
    assert k_a != k_b
    assert "tenant-a" in k_a[0] and "tenant-b" in k_b[0]


def test_shared_state_presence_get_decodes_bools_and_json():
    class FakeRedis:
        def hgetall(self, _key):
            return {"agent_online": "false", "agent_info": '{"sanitized": true}', "label": "ok"}

    with patch.object(shared_state, "get_redis_client", return_value=FakeRedis()):
        got = shared_state.presence_get("s1", "r1")
    assert got["agent_online"] is False
    assert got["agent_info"] == {"sanitized": True}
    assert got["label"] == "ok"


def test_event_hub_broadcast_slot_blocks_untagged_tenant_events():
    hub = EventHub()
    sub_a = hub.subscribe_student("slot-shared", "R1", tenant_id="tenant-a")
    hub._do_broadcast_slot("slot-shared", {"type": "lock", "tenant_id": ""})
    assert sub_a.queue.empty()
    hub._do_broadcast_slot("slot-shared", {"type": "lock", "tenant_id": "tenant-b"})
    assert sub_a.queue.empty()
    hub._do_broadcast_slot("slot-shared", {"type": "lock", "tenant_id": "tenant-a"})
    assert not sub_a.queue.empty()


def test_negative_factor_invalid_raises_400():
    with pytest.raises(ServiceError) as exc:
        service._clean_slot_input({"negative_factor": "not-a-number"})
    assert exc.value.status == 400
    with pytest.raises(ServiceError):
        service._clean_slot_input({"negative_factor": 1.5})


def test_results_csv_has_utf8_bom_and_charset(client, fac):
    sfx = uuid.uuid4().hex[:6].upper()
    sr = client.post(
        "/api/faculty/slots",
        headers=fac,
        json={
            "exam_lab_id": f"BOM{sfx}",
            "exam_title": "BOM Test",
            "subject_code": "CS1",
            "subject_name": "CS",
            "faculty_in_charge": "Dr. B",
            "duration_mins": 30,
            "num_sets": 1,
            "require_agent": False,
            "entry_password": "enter-bom",
            "viva_password": "viva-bom",
            "finish_password": "finish-bom",
        },
    )
    assert sr.status_code == 200, sr.text
    sid = sr.json()["slot"]["id"]
    cr = client.get(f"/api/faculty/slots/{sid}/results.csv", headers=fac)
    assert cr.status_code == 200
    assert "charset=utf-8" in cr.headers.get("content-type", "").lower()
    assert cr.text.startswith("\ufeff")


def test_platform_config_and_admin_branding_preserves_staged_assets(client):
    from config import PLATFORM_ADMIN_EMAIL, PLATFORM_ADMIN_PASSWORD
    plat_host = "admin.localhost"
    lr = client.post(
        "/api/faculty/login",
        headers={"host": plat_host},
        json={"email": PLATFORM_ADMIN_EMAIL, "password": PLATFORM_ADMIN_PASSWORD},
    )
    if lr.status_code != 200:
        pytest.skip("Platform SUPER_ADMIN login password not available in isolated env")
    hdr = {"host": plat_host, "Authorization": f"Bearer {lr.json()['token']}"}
    cfg = client.get("/api/platform/config", headers=hdr)
    assert cfg.status_code == 200, cfg.text
    cj = cfg.json()
    assert "allowed_sac_codes" in cj and "998315" in cj["allowed_sac_codes"]
    assert cj["entitlement_count"] >= 20
    assert cj["migration_version"] == "011"

    slug = f"wtest-{uuid.uuid4().hex[:6]}"
    ct = client.post(
        "/api/platform/tenants",
        headers=hdr,
        json={"slug": slug, "display_name": "Wave Test College", "max_storage_mb": None},
    )
    assert ct.status_code == 200, ct.text
    tid = ct.json()["tenant"]["id"]
    assert ct.json()["tenant"]["max_storage_mb"] is None

    bad_dom = client.patch(f"/api/platform/tenants/{tid}", headers=hdr, json={"custom_domain": "bad..domain.com"})
    assert bad_dom.status_code == 400

    clr_sq = client.patch(f"/api/platform/tenants/{tid}", headers=hdr, json={"seat_quota": 50})
    assert clr_sq.status_code == 200 and clr_sq.json()["tenant"]["seat_quota"] == 50
    clr_sq2 = client.patch(f"/api/platform/tenants/{tid}", headers=hdr, json={"seat_quota": None})
    assert clr_sq2.status_code == 200 and clr_sq2.json()["tenant"]["seat_quota"] is None

    both_pe = client.put(
        f"/api/platform/tenants/{tid}/entitlements",
        headers=hdr,
        json={"preset": "mcq_only", "entitlements": {"coding_lab": True}},
    )
    assert both_pe.status_code == 400

    client.put(
        f"/api/platform/tenants/{tid}/branding",
        headers=hdr,
        json={"theme_colors": {"primary": "#112233", "primary_dark": "#001122", "accent": "#445566", "sidebar_bg": "#0B1530"}},
    )
    client.put(f"/api/platform/tenants/{tid}/entitlements", headers=hdr, json={"entitlements": {"custom_branding": False}})
    gb = client.get(f"/api/platform/tenants/{tid}/branding", headers=hdr)
    assert gb.status_code == 200
    assert gb.json()["theme_colors"].get("primary") == "#112233"
    assert "custom_branding" in (gb.json().get("staged_hidden_modules") or [])
    repo.delete("tenants", {"id": tid})
