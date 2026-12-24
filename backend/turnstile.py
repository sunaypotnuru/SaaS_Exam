from __future__ import annotations

import logging
from typing import Dict, Tuple

import httpx

import config

logger = logging.getLogger(__name__)

_VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"


def is_turnstile_active() -> bool:
    return bool(
        config.TURNSTILE_ENABLED
        and config.TURNSTILE_SITE_KEY
        and config.TURNSTILE_SECRET_KEY
    )


def public_turnstile_config() -> Dict[str, object]:
    active = is_turnstile_active()
    return {
        "turnstile_enabled": active,
        "turnstile_site_key": config.TURNSTILE_SITE_KEY if active else "",
    }


async def verify_turnstile_token(
    token: str,
    remote_ip: str = "",
    expected_hostname: str = "",
) -> Tuple[bool, str]:
    if not is_turnstile_active():
        return True, "disabled"
    clean_tok = str(token or "").strip()
    if not clean_tok:
        logger.warning("Turnstile verification rejected: missing token")
        return False, "missing_token"
    if len(clean_tok) > 4096:
        logger.warning("Turnstile verification rejected: oversized token")
        return False, "invalid_token"
    payload = {
        "secret": config.TURNSTILE_SECRET_KEY,
        "response": clean_tok,
    }
    clean_ip = str(remote_ip or "").strip()
    if clean_ip and clean_ip != "testclient":
        payload["remoteip"] = clean_ip
    try:
        async with httpx.AsyncClient(timeout=config.TURNSTILE_TIMEOUT_SECONDS) as client:
            resp = await client.post(_VERIFY_URL, data=payload)
            if resp.status_code != 200:
                logger.warning("Turnstile siteverify HTTP %s", resp.status_code)
                if config.TURNSTILE_FAIL_OPEN:
                    return True, "fail_open_http"
                return False, "verify_http_error"
            data = resp.json()
    except (httpx.TimeoutException, httpx.HTTPError, ValueError) as exc:
        logger.warning("Turnstile verification error: %s", type(exc).__name__)
        if config.TURNSTILE_FAIL_OPEN:
            return True, "fail_open_error"
        return False, "verify_unavailable"
    if not isinstance(data, dict) or not data.get("success"):
        codes = data.get("error-codes") if isinstance(data, dict) else []
        logger.warning("Turnstile verification failed codes=%s", codes if isinstance(codes, list) else [])
        return False, "invalid_token"
    exp_host = str(expected_hostname or "").strip().lower().split(":", 1)[0]
    got_host = str(data.get("hostname") or "").strip().lower().split(":", 1)[0]
    if exp_host and got_host and got_host != exp_host:
        logger.warning("Turnstile hostname mismatch expected=%s got=%s", exp_host, got_host)
        return False, "hostname_mismatch"
    return True, "ok"
