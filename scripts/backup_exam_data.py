#!/usr/bin/env python3
"""
Automated Backup Script for ExamProctor v7
Backs up Docker volumes, databases, and configuration
"""
import argparse
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import tarfile
from datetime import datetime, timezone
from pathlib import Path

TENANT_EXPORT_TABLES = (
    "tenant_settings",
    "faculty_users",
    "academic_subjects",
    "academic_students",
    "exam_slots",
    "question_sets",
    "candidates",
    "code_drafts",
    "code_snapshots",
    "security_telemetry",
    "final_submissions",
    "broadcast_messages",
    "semester_billing_ledger",
    "tenant_invoices",
    "audit_log",
)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _safe_tar_add(tf: tarfile.TarFile, root_dir: Path, arc_prefix: str, manifest: dict) -> int:
    count = 0
    if not root_dir.is_dir():
        return 0
    for dirpath, _dirnames, filenames in os.walk(root_dir):
        for fname in sorted(filenames):
            fpath = Path(dirpath) / fname
            if fpath.is_symlink() or not fpath.is_file():
                continue
            rel = fpath.relative_to(root_dir).as_posix()
            arcname = f"{arc_prefix}/{rel}"
            tf.add(str(fpath), arcname=arcname, recursive=False)
            manifest[arcname] = _sha256_file(fpath)
            count += 1
    return count


def export_tenant_logical(
    sqlite_path: Path,
    slug: str,
    out_file: Path,
    *,
    data_dir: Path | None = None,
    archive_out: Path | None = None,
) -> bool:
    """Logical single-tenant JSON export (+ optional tar.gz archive with FS dirs & SHA-256 manifest)."""
    if not sqlite_path.is_file():
        print(f"WARNING: SQLite file not found at {sqlite_path}")
        return False
    conn = sqlite3.connect(str(sqlite_path))
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute("SELECT * FROM tenants WHERE slug = ?", (slug.lower().strip(),)).fetchone()
        if not row:
            print(f"WARNING: Tenant slug '{slug}' not found in {sqlite_path}")
            return False
        tenant = dict(row)
        tid = tenant["id"]
        bundle = {
            "exported_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "tenant": tenant,
            "tables": {},
        }
        for tbl in TENANT_EXPORT_TABLES:
            try:
                cur = conn.execute(f"SELECT * FROM {tbl} WHERE tenant_id = ?", (tid,))
                bundle["tables"][tbl] = [dict(r) for r in cur.fetchall()]
            except sqlite3.OperationalError:
                bundle["tables"][tbl] = []
        out_bytes = json.dumps(bundle, indent=2, default=str).encode("utf-8")
        out_file.write_bytes(out_bytes)
        print(f"Logical export for '{slug}' saved to {out_file}")

        if archive_out is not None:
            safe_tid = re.sub(r"[^A-Za-z0-9._\-]", "_", str(tid))[:128]
            manifest: dict[str, str] = {"db.json": hashlib.sha256(out_bytes).hexdigest()}
            fs_count = 0
            with tarfile.open(str(archive_out), "w:gz") as tf:
                import io as _io
                ti = tarfile.TarInfo(name="db.json")
                ti.size = len(out_bytes)
                tf.addfile(ti, _io.BytesIO(out_bytes))
                if data_dir is not None and data_dir.is_dir():
                    for sub in ("workspaces", "snapshots", ".manifests"):
                        for cand_tid in {safe_tid, str(tid)}:
                            sub_dir = data_dir / sub / cand_tid
                            if sub_dir.is_dir():
                                fs_count += _safe_tar_add(tf, sub_dir, f"fs/{sub}/{cand_tid}", manifest)
                m_bytes = json.dumps(
                    {
                        "tenant_slug": slug.lower().strip(),
                        "tenant_id": tid,
                        "created_at": bundle["exported_at"],
                        "fs_file_count": fs_count,
                        "files": manifest,
                    },
                    indent=2,
                    sort_keys=True,
                ).encode("utf-8")
                mi = tarfile.TarInfo(name="manifest.sha256.json")
                mi.size = len(m_bytes)
                tf.addfile(mi, _io.BytesIO(m_bytes))
            print(f"Full tenant archive ({fs_count} FS files) saved to {archive_out}")
        return True
    finally:
        conn.close()


def verify_tenant_archive(archive_path: Path) -> tuple[bool, str]:
    """Verify SHA-256 manifest integrity of a tenant backup tar.gz archive (safe against path traversal)."""
    if not archive_path.is_file():
        return False, f"Archive not found: {archive_path}"
    try:
        with tarfile.open(str(archive_path), "r:gz") as tf:
            members = {}
            for m in tf.getmembers():
                if m.name.startswith("/") or ".." in Path(m.name).parts:
                    return False, f"Unsafe path inside archive: {m.name}"
                members[m.name] = m
            if "manifest.sha256.json" not in members:
                return False, "Missing manifest.sha256.json in archive."
            mf_fh = tf.extractfile(members["manifest.sha256.json"])
            manifest = json.loads(mf_fh.read().decode("utf-8")) if mf_fh else {}
            expected_files = manifest.get("files") or {}
            if not expected_files:
                return False, "Archive manifest contains no file hashes."
            for rel_name, expected_hex in expected_files.items():
                if rel_name not in members:
                    return False, f"Missing file in archive: {rel_name}"
                fh = tf.extractfile(members[rel_name])
                if fh is None:
                    return False, f"Unreadable archive member: {rel_name}"
                actual = hashlib.sha256(fh.read()).hexdigest()
                if actual != expected_hex:
                    return False, f"SHA-256 mismatch for {rel_name}"
            return True, f"Verified {len(expected_files)} file(s) for tenant '{manifest.get('tenant_slug')}'."
    except Exception as exc:
        return False, f"Archive verification failed: {exc}"

def run(cmd, check=True, stdout_file=None):
    """Execute command (argument list) safely and return (ok, stdout)."""
    if stdout_file is not None:
        with open(stdout_file, "w", encoding="utf-8") as fh:
            result = subprocess.run(cmd, stdout=fh, stderr=subprocess.PIPE, text=True)
    else:
        result = subprocess.run(cmd, capture_output=True, text=True)
    if check and result.returncode != 0:
        print(f"ERROR: Command failed with code {result.returncode}")
        print(f"Command: {cmd}")
        print(f"Error: {result.stderr}")
        sys.exit(1)
    return (result.returncode == 0, result.stdout or "")

def main():
    parser = argparse.ArgumentParser(description="ExamProctor backup utility")
    parser.add_argument("--tenant-slug", default="", help="Optional single-tenant logical JSON + FS export slug")
    parser.add_argument("--sqlite-path", default="", help="Optional local SQLite path for --tenant-slug export")
    parser.add_argument("--data-dir", default="", help="Optional DATA_DIR path for archiving tenant workspaces/snapshots/.manifests")
    parser.add_argument("--verify", default="", help="Verify SHA-256 integrity of a tenant .tar.gz backup archive")
    args = parser.parse_args()

    if args.verify:
        ok_v, msg_v = verify_tenant_archive(Path(args.verify))
        print(msg_v)
        sys.exit(0 if ok_v else 1)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    project_root = Path(__file__).resolve().parent.parent
    backup_dir = project_root / "backups" / timestamp
    backup_dir.mkdir(parents=True, exist_ok=True)

    if args.tenant_slug:
        sq = Path(args.sqlite_path) if args.sqlite_path else (project_root / "data" / "local_exam_store_v7.sqlite3")
        dd = Path(args.data_dir) if args.data_dir else (sq.parent if args.sqlite_path else project_root / "data")
        ok = export_tenant_logical(
            sq,
            args.tenant_slug,
            backup_dir / f"tenant_{args.tenant_slug}.json",
            data_dir=dd,
            archive_out=backup_dir / f"tenant_{args.tenant_slug}.tar.gz",
        )
        sys.exit(0 if ok else 1)

    print(f"Creating backup in {backup_dir}...")
    backup_success = True

    # Optional external Supabase / PostgreSQL dump (env-driven)
    supabase_db_url = os.environ.get("SUPABASE_DB_URL", "").strip()
    if supabase_db_url:
        print("[0/4] Backing up external PostgreSQL/Supabase via pg_dump...")
        ok_sb, _ = run(
            ["pg_dump", "--no-owner", "--no-privileges", supabase_db_url],
            check=False,
            stdout_file=str(backup_dir / "supabase_backup.sql"),
        )
        if not ok_sb:
            print("WARNING: SUPABASE_DB_URL pg_dump failed")
            backup_success = False
    
    # Backup SQLite
    print("[1/4] Backing up SQLite...")
    ok, _ = run(["docker", "cp", "exam-server:/app/data/local_exam_store_v7.sqlite3", str(backup_dir / "exam_data.sqlite3")], check=False)
    if not ok:
        print("WARNING: SQLite backup failed (container may not be running)")
        backup_success = False
    
    # Backup exam data
    print("[2/4] Backing up exam files...")
    ok, _ = run(["docker", "cp", "exam-server:/app/data", str(backup_dir / "data")], check=False)
    if not ok:
        print("WARNING: Exam data backup failed")
        backup_success = False
    
    # Backup MySQL
    print("[3/4] Backing up MySQL...")
    ok_pw, mysql_pw = run(["docker", "exec", "exam-mysql", "printenv", "MYSQL_ROOT_PASSWORD"], check=False)
    if ok_pw and mysql_pw.strip():
        ok_ms, _ = run(
            ["docker", "exec", "-e", f"MYSQL_PWD={mysql_pw.strip()}", "exam-mysql", "mysqldump", "-u", "root", "--all-databases"],
            check=False,
            stdout_file=str(backup_dir / "mysql_backup.sql"),
        )
        if not ok_ms:
            print("WARNING: MySQL backup failed")
            backup_success = False
    else:
        print("WARNING: Could not retrieve MySQL password (container may not be running)")
        backup_success = False
    
    # Backup PostgreSQL
    print("[4/4] Backing up PostgreSQL...")
    ok_pgu, pg_user = run(["docker", "exec", "exam-postgres", "printenv", "POSTGRES_USER"], check=False)
    ok_pgp, pg_pw = run(["docker", "exec", "exam-postgres", "printenv", "POSTGRES_PASSWORD"], check=False)
    pg_user_val = (pg_user or "").strip() or "examadmin"
    pg_cmd = ["docker", "exec"]
    if ok_pgp and pg_pw.strip():
        pg_cmd.extend(["-e", f"PGPASSWORD={pg_pw.strip()}"])
    pg_cmd.extend(["exam-postgres", "pg_dumpall", "-U", pg_user_val])
    ok_pg, _ = run(
        pg_cmd,
        check=False,
        stdout_file=str(backup_dir / "postgres_backup.sql"),
    )
    if not ok_pg:
        print("WARNING: PostgreSQL backup failed")
        backup_success = False
    
    print()
    if backup_success:
        print(f"✓ Backup complete: {backup_dir}")
        try:
            size_mb = sum(f.stat().st_size for f in backup_dir.rglob('*') if f.is_file()) / 1024 / 1024
            print(f"Size: {size_mb:.1f} MB")
        except Exception as e:
            print(f"Could not calculate backup size: {e}")
        sys.exit(0)
    else:
        print(f"✗ Backup INCOMPLETE: {backup_dir}")
        print("Some backups failed! Check warnings above.")
        print("Ensure Docker containers are running: docker compose ps")
        sys.exit(1)

if __name__ == "__main__":
    main()
