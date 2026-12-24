from __future__ import annotations

import argparse
import base64
import getpass
import os
import secrets
import sys
from pathlib import Path
from typing import Dict, List, Optional

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

PREFIX = "enc:v1:"
PIN_FIELDS = ("entry_password", "viva_password", "viva_end_password", "finish_password")


def derive_pin_key(secret: str) -> bytes:
    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=b"examproctor-slot-pin-salt-v1",
        info=b"exam_slots_pins_aesgcm_v1",
    )
    return hkdf.derive(secret.encode("utf-8"))


def encrypt_with_key(plain: str, key: bytes) -> str:
    if not plain:
        return ""
    nonce = secrets.token_bytes(12)
    ct = AESGCM(key).encrypt(nonce, plain.encode("utf-8"), None)
    return PREFIX + base64.urlsafe_b64encode(nonce + ct).decode("ascii")


def decrypt_with_key(stored: str, key: bytes) -> str:
    if not stored:
        return ""
    if not stored.startswith(PREFIX):
        return stored
    raw = base64.urlsafe_b64decode(stored[len(PREFIX):].encode("ascii"))
    return AESGCM(key).decrypt(raw[:12], raw[12:], None).decode("utf-8")


def reencrypt_row_pins(
    row: Dict[str, object],
    old_key: Optional[bytes],
    new_key: bytes,
) -> Dict[str, str]:
    updates: Dict[str, str] = {}
    for field in PIN_FIELDS:
        raw = str(row.get(field) or "")
        if not raw:
            continue
        if raw.startswith(PREFIX):
            if old_key is None:
                raise ValueError(f"Row {row.get('id')} has encrypted {field} but no old secret was supplied.")
            plain = decrypt_with_key(raw, old_key)
        else:
            plain = raw
        updates[field] = encrypt_with_key(plain, new_key)
    return updates


def _read_secret(env_name: str, prompt: str, allow_empty: bool = False) -> str:
    if env_name:
        val = (os.environ.get(env_name) or "").strip()
        if val:
            return val
    if allow_empty:
        return ""
    return getpass.getpass(prompt).strip()


def run_sqlite(sqlite_path: str, old_key: Optional[bytes], new_key: bytes, dry_run: bool) -> Dict[str, int]:
    import sqlite3

    conn = sqlite3.connect(sqlite_path)
    conn.row_factory = sqlite3.Row
    stats = {"scanned": 0, "updated": 0, "plaintext_upgraded": 0, "rotated": 0}
    try:
        rows = conn.execute(
            "SELECT id, entry_password, viva_password, viva_end_password, finish_password FROM exam_slots"
        ).fetchall()
        for r in rows:
            stats["scanned"] += 1
            rd = dict(r)
            had_plain = any(str(rd.get(f) or "") and not str(rd.get(f) or "").startswith(PREFIX) for f in PIN_FIELDS)
            had_enc = any(str(rd.get(f) or "").startswith(PREFIX) for f in PIN_FIELDS)
            updates = reencrypt_row_pins(rd, old_key, new_key)
            if not updates:
                continue
            if had_plain:
                stats["plaintext_upgraded"] += 1
            if had_enc:
                stats["rotated"] += 1
            stats["updated"] += 1
            if not dry_run:
                conn.execute(
                    "UPDATE exam_slots SET entry_password = ?, viva_password = ?, viva_end_password = ?, finish_password = ? WHERE id = ?",
                    [
                        updates.get("entry_password", rd.get("entry_password")),
                        updates.get("viva_password", rd.get("viva_password")),
                        updates.get("viva_end_password", rd.get("viva_end_password")),
                        updates.get("finish_password", rd.get("finish_password")),
                        rd["id"],
                    ],
                )
        if not dry_run:
            conn.commit()
    finally:
        conn.close()
    return stats


def run_supabase(old_key: Optional[bytes], new_key: bytes, dry_run: bool) -> Dict[str, int]:
    repo_root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(repo_root / "backend"))
    from database import repo

    rows: List[Dict[str, object]] = repo.select("exam_slots", limit=5000)
    stats = {"scanned": 0, "updated": 0, "plaintext_upgraded": 0, "rotated": 0}
    for rd in rows:
        stats["scanned"] += 1
        had_plain = any(str(rd.get(f) or "") and not str(rd.get(f) or "").startswith(PREFIX) for f in PIN_FIELDS)
        had_enc = any(str(rd.get(f) or "").startswith(PREFIX) for f in PIN_FIELDS)
        updates = reencrypt_row_pins(rd, old_key, new_key)
        if not updates:
            continue
        if had_plain:
            stats["plaintext_upgraded"] += 1
        if had_enc:
            stats["rotated"] += 1
        stats["updated"] += 1
        if not dry_run:
            repo.update("exam_slots", updates, {"id": rd["id"]})
    return stats


def main() -> int:
    parser = argparse.ArgumentParser(description="Re-encrypt exam_slots PINs safely without printing secrets.")
    parser.add_argument("--backend", choices=("sqlite", "supabase"), default="sqlite")
    parser.add_argument("--sqlite-path", default="")
    parser.add_argument("--old-secret-env", default="")
    parser.add_argument("--new-secret-env", default="")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    old_secret = _read_secret(args.old_secret_env, "Old APP_SECRET_KEY (leave blank if plaintext only): ", allow_empty=True)
    new_secret = _read_secret(args.new_secret_env, "New APP_SECRET_KEY: ", allow_empty=False)
    if not new_secret:
        print("ERROR: new secret is required.", file=sys.stderr)
        return 2
    old_key = derive_pin_key(old_secret) if old_secret else None
    new_key = derive_pin_key(new_secret)

    if args.backend == "sqlite":
        if not args.sqlite_path:
            print("ERROR: --sqlite-path required for sqlite backend.", file=sys.stderr)
            return 2
        stats = run_sqlite(args.sqlite_path, old_key, new_key, args.dry_run)
    else:
        stats = run_supabase(old_key, new_key, args.dry_run)
    mode = "DRY_RUN" if args.dry_run else "APPLIED"
    print(f"{mode}: scanned={stats['scanned']} updated={stats['updated']} plaintext_upgraded={stats['plaintext_upgraded']} rotated={stats['rotated']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
