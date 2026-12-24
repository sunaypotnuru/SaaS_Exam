import base64
import json
import struct
import zlib
from unittest import mock

import pytest
from fastapi.testclient import TestClient

import config
import public_site
import tenant_context as tc
from exam_service import service

PLATFORM_HOST = "admin.10.0.11.155.sslip.io"
PUBLIC_HOST = "10.0.11.155.sslip.io"
WWW_HOST = "www.10.0.11.155.sslip.io"


def _make_png_bytes(w: int = 2, h: int = 2) -> bytes:
    def _chunk(ctype: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(ctype + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", crc)

    raw_rows = b"".join(b"\x00" + b"\x1d\x4e\xd8" * w for _ in range(h))
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(raw_rows)) + _chunk(b"IEND", b"")


def _plat_login(client: TestClient) -> str:
    service.seed()
    r = client.post(
        "/api/faculty/login",
        headers={"Host": PLATFORM_HOST},
        json={"email": config.PLATFORM_ADMIN_EMAIL, "password": config.PLATFORM_ADMIN_PASSWORD},
    )
    assert r.status_code == 200, r.text
    return r.json()["token"]


def _plat_hdr(tok: str) -> dict:
    return {"Host": PLATFORM_HOST, "Authorization": f"Bearer {tok}"}


def test_public_host_routing_isolation_and_robots(client: TestClient, monkeypatch):
    import main

    service.seed()
    monkeypatch.setattr(tc, "ALLOWED_BASE_DOMAINS", ["10.0.11.155.sslip.io", "examproctor.testsite.org"])
    monkeypatch.setattr(tc, "MULTI_TENANT_STRICT", True)
    monkeypatch.setattr(config, "BASE_DOMAIN", "10.0.11.155.sslip.io")

    assert tc.resolve_host(PUBLIC_HOST)[0] == "public"
    assert tc.resolve_host(WWW_HOST)[0] == "public"
    assert tc.resolve_host("10.0.11.155")[0] == "public"
    assert tc.resolve_host(PLATFORM_HOST)[0] == "platform"
    assert tc.resolve_host("unknown99.10.0.11.155.sslip.io")[0] == "not_found"

    r_html = client.get("/", headers={"Host": PUBLIC_HOST})
    assert r_html.status_code == 200
    assert 'content="public"' in r_html.text
    assert r_html.headers.get("X-ExamProctor-Host-Mode") == "public"
    assert "noindex" in (r_html.headers.get("X-Robots-Tag") or "")

    r_blocked_tenant = client.get("/api/faculty/slots", headers={"Host": PUBLIC_HOST})
    assert r_blocked_tenant.status_code == 404
    r_blocked_plat = client.get("/api/platform/tenants", headers={"Host": PUBLIC_HOST})
    assert r_blocked_plat.status_code == 404

    with mock.patch.object(config, "PUBLIC_SITE_ALLOW_INDEXING", True):
        r_priv = client.get("/", headers={"Host": PUBLIC_HOST})
        assert "noindex" in (r_priv.headers.get("X-Robots-Tag") or "")
        r_pub = client.get("/", headers={"Host": "examproctor.testsite.org"})
        assert r_pub.headers.get("X-Robots-Tag") == "index, follow"
        assert main.resolve_host("examproctor.testsite.org")[0] == "public"


def test_public_website_etag_and_plain_english_defaults(client: TestClient, monkeypatch):
    monkeypatch.setattr(tc, "ALLOWED_BASE_DOMAINS", ["10.0.11.155.sslip.io"])
    monkeypatch.setattr(config, "BASE_DOMAIN", "10.0.11.155.sslip.io")

    r = client.get("/api/public/website", headers={"Host": PUBLIC_HOST})
    assert r.status_code == 200
    data = r.json()
    assert data["published"] is True
    assert "admin.10.0.11.155.sslip.io" in data["founder_login_url"]
    assert "max-age=300" in (r.headers.get("Cache-Control") or "")
    etag = r.headers.get("ETag")
    assert etag

    r304 = client.get("/api/public/website", headers={"Host": PUBLIC_HOST, "If-None-Match": etag})
    assert r304.status_code == 304

    blob = json.dumps(data["config"]).lower()
    for jargon in ("argon2id", "valkey", "postgrest", "iptables", "hmac-sha256"):
        assert jargon not in blob


def test_website_cms_rbac_asset_validation_and_partners(client: TestClient, monkeypatch):
    monkeypatch.setattr(tc, "ALLOWED_BASE_DOMAINS", ["10.0.11.155.sslip.io"])
    monkeypatch.setattr(config, "BASE_DOMAIN", "10.0.11.155.sslip.io")

    assert client.get("/api/platform/website", headers={"Host": PLATFORM_HOST}).status_code == 401
    tok = _plat_login(client)
    hdr = _plat_hdr(tok)

    r_get = client.get("/api/platform/website", headers=hdr)
    assert r_get.status_code == 200

    png_b64 = base64.b64encode(_make_png_bytes(4, 4)).decode("ascii")
    r_up = client.post(
        "/api/platform/website/assets",
        headers=hdr,
        json={"asset_id": "test_shot_01", "data_url": f"data:image/png;base64,{png_b64}", "alt": "Test shot", "kind": "screenshot"},
    )
    assert r_up.status_code == 201, r_up.text
    assert r_up.json()["asset"]["width"] == 4

    r_img = client.get("/api/public/site-assets/test_shot_01", headers={"Host": PUBLIC_HOST})
    assert r_img.status_code == 200
    assert r_img.headers.get("content-type") == "image/png"
    assert r_img.headers.get("x-content-type-options") == "nosniff"
    etag = r_img.headers.get("ETag")
    assert client.get("/api/public/site-assets/test_shot_01", headers={"Host": PUBLIC_HOST, "If-None-Match": etag}).status_code == 304

    svg_b64 = base64.b64encode(b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>').decode("ascii")
    r_svg = client.post(
        "/api/platform/website/assets",
        headers=hdr,
        json={"asset_id": "bad_svg", "data_url": f"data:image/png;base64,{svg_b64}"},
    )
    assert r_svg.status_code == 400

    r_trav = client.post(
        "/api/platform/website/assets",
        headers=hdr,
        json={"asset_id": "../evil", "data_url": f"data:image/png;base64,{png_b64}"},
    )
    assert r_trav.status_code == 400

    big_b64 = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"A" * (505 * 1024)).decode("ascii")
    r_big = client.post(
        "/api/platform/website/assets",
        headers=hdr,
        json={"asset_id": "too_big_img", "data_url": big_b64},
    )
    assert r_big.status_code == 400

    r_bad_url = client.put(
        "/api/platform/website/partners",
        headers=hdr,
        json={"partners": [{"id": "p1", "name": "Bad", "website_url": "javascript:alert(1)"}]},
    )
    assert r_bad_url.status_code == 400

    r_del = client.delete("/api/platform/website/assets/test_shot_01", headers=hdr)
    assert r_del.status_code == 200
    assert client.get("/api/public/site-assets/test_shot_01", headers={"Host": PUBLIC_HOST}).status_code == 404

    r_reset = client.post("/api/platform/website/reset-defaults", headers=hdr)
    assert r_reset.status_code == 200


def test_contact_sales_honeypot_rate_limit_and_inquiry_lifecycle(client: TestClient, monkeypatch):
    monkeypatch.setattr(tc, "ALLOWED_BASE_DOMAINS", ["10.0.11.155.sslip.io"])
    monkeypatch.setattr(config, "BASE_DOMAIN", "10.0.11.155.sslip.io")
    public_site._reset_contact_rate_limits()

    r_extra = client.post(
        "/api/public/contact-sales",
        headers={"Host": PUBLIC_HOST},
        json={"name": "A", "institution": "B", "email": "a@b.edu", "message": "Hi", "is_admin": True},
    )
    assert r_extra.status_code == 422

    r_spam = client.post(
        "/api/public/contact-sales",
        headers={"Host": PUBLIC_HOST},
        json={"name": "Bot", "institution": "Spam", "email": "bot@spam.edu", "message": "Buy", "website": "http://spam.test"},
    )
    assert r_spam.status_code == 201
    assert "id" not in r_spam.json()

    created_id = ""
    for i in range(5):
        r_ok = client.post(
            "/api/public/contact-sales",
            headers={"Host": PUBLIC_HOST},
            json={
                "name": f"Dean {i}\r\nBcc:evil@x.com",
                "institution": "Sample College",
                "email": f"dean{i}@sample.edu",
                "message": "Please share a demo walkthrough.",
            },
        )
        assert r_ok.status_code == 201, r_ok.text
        created_id = r_ok.json()["id"]

    r_rl = client.post(
        "/api/public/contact-sales",
        headers={"Host": PUBLIC_HOST},
        json={"name": "Overflow", "institution": "Sample College", "email": "x@sample.edu", "message": "Sixth try"},
    )
    assert r_rl.status_code == 429

    tok = _plat_login(client)
    hdr = _plat_hdr(tok)
    inqs = client.get("/api/platform/website/inquiries", headers=hdr).json()["inquiries"]
    matched = [x for x in inqs if x["id"] == created_id]
    assert matched
    assert "\r" not in matched[0]["name"] and "\n" not in matched[0]["name"]

    r_patch = client.patch(f"/api/platform/website/inquiries/{created_id}", headers=hdr, json={"status": "DEMO_BOOKED"})
    assert r_patch.status_code == 200
    assert r_patch.json()["inquiry"]["status"] == "DEMO_BOOKED"

    r_del = client.delete(f"/api/platform/website/inquiries/{created_id}", headers=hdr)
    assert r_del.status_code == 200


@pytest.mark.parametrize("bad_id", ["ab", "a/b", "bad id", "bad$id", "x" * 65])
def test_asset_id_validation_rejects_bad_ids(bad_id: str):
    with pytest.raises(ValueError):
        public_site._clean_asset_id(bad_id, allow_empty=False)


def test_asset_id_normalizes_uppercase():
    assert public_site._clean_asset_id("HERO_Shot", allow_empty=False) == "hero_shot"
