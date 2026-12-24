from __future__ import annotations

import argparse
import base64
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

SHOWCASE_ASSETS: List[Dict[str, str]] = [
    {"id": "hero_workspace", "file": "hero_workspace.webp", "label": "Unified Exam Workspace", "alt": "ExamProctor unified workspace overview", "kind": "screenshot"},
    {"id": "student_portal", "file": "student_portal.webp", "label": "Student Portal Dashboard", "alt": "Student portal showing assigned exams and history", "kind": "screenshot"},
    {"id": "coding_ide", "file": "coding_ide.webp", "label": "Multi-Language Coding Workspace", "alt": "Student coding workspace with file tree, editor, and terminal", "kind": "screenshot"},
    {"id": "mcq_exam", "file": "mcq_exam.webp", "label": "MCQ & Theory Runner", "alt": "Timed MCQ exam interface with question palette", "kind": "screenshot"},
    {"id": "faculty_command", "file": "faculty_command.webp", "label": "Live Faculty Command Center", "alt": "Faculty live exam command center dashboard", "kind": "screenshot"},
    {"id": "grading_results", "file": "grading_results.webp", "label": "Grading & Results Review", "alt": "Faculty grading and submission review page", "kind": "screenshot"},
    {"id": "college_admin", "file": "college_admin.webp", "label": "College Admin & Branding Console", "alt": "Platform administration and college branding console", "kind": "screenshot"},
    {"id": "safety_recovery", "file": "safety_recovery.webp", "label": "Workstation Recovery Portal", "alt": "Workstation unlock and recovery portal", "kind": "screenshot"},
]

PARTNER_LOGOS: List[Dict[str, str]] = [
    {"id": "partner_northbridge", "file": "partner_northbridge.webp", "label": "Northbridge Institute", "alt": "Northbridge Institute emblem", "kind": "partner_logo"},
    {"id": "partner_meridian", "file": "partner_meridian.webp", "label": "Meridian School of Computing", "alt": "Meridian School of Computing emblem", "kind": "partner_logo"},
    {"id": "partner_crescent", "file": "partner_crescent.webp", "label": "Crescent Ridge University", "alt": "Crescent Ridge University emblem", "kind": "partner_logo"},
    {"id": "partner_summit", "file": "partner_summit.webp", "label": "Summit Valley Engineering", "alt": "Summit Valley Engineering emblem", "kind": "partner_logo"},
    {"id": "partner_riverstone", "file": "partner_riverstone.webp", "label": "Riverstone Arts & Science", "alt": "Riverstone Arts & Science emblem", "kind": "partner_logo"},
    {"id": "partner_horizon", "file": "partner_horizon.webp", "label": "Horizon Polytechnic Academy", "alt": "Horizon Polytechnic Academy emblem", "kind": "partner_logo"},
]


def _load_dotenv_file(path: Path) -> None:
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v


def _seed_with_repo(assets_dir: Path, force: bool) -> Dict[str, Any]:
    from database import repo, utcnow
    import public_site

    existing_cfg = repo.select("system_settings", {"key": public_site.PUBLIC_CONFIG_KEY}, limit=1)
    wrote_cfg = False
    if force or not existing_cfg:
        repo.upsert(
            "system_settings",
            {
                "key": public_site.PUBLIC_CONFIG_KEY,
                "value": json.dumps(public_site._default_config(), ensure_ascii=False),
                "updated_at": utcnow(),
            },
            on_conflict="key",
        )
        wrote_cfg = True

    existing_partners = repo.select("system_settings", {"key": public_site.PUBLIC_PARTNERS_KEY}, limit=1)
    wrote_partners = False
    if force or not existing_partners:
        repo.upsert(
            "system_settings",
            {
                "key": public_site.PUBLIC_PARTNERS_KEY,
                "value": json.dumps(public_site._default_partners(), ensure_ascii=False),
                "updated_at": utcnow(),
            },
            on_conflict="key",
        )
        wrote_partners = True

    uploaded = 0
    skipped = 0
    total_bytes = 0
    for spec in SHOWCASE_ASSETS + PARTNER_LOGOS:
        fpath = assets_dir / spec["file"]
        if not fpath.is_file():
            skipped += 1
            continue
        key = f"{public_site.ASSET_KEY_PREFIX}{spec['id']}"
        existing_asset = repo.select("system_settings", {"key": key}, limit=1)
        raw = fpath.read_bytes()
        if len(raw) > public_site.MAX_ASSET_BYTES:
            raise ValueError(f"Asset {spec['file']} is {len(raw)} bytes (max {public_site.MAX_ASSET_BYTES})")
        if not force and existing_asset:
            skipped += 1
            continue
        b64 = base64.b64encode(raw).decode("ascii")
        meta = public_site.save_asset(
            spec["id"],
            b64,
            alt=spec["alt"],
            label=spec["label"],
            kind=spec["kind"],
        )
        uploaded += 1
        total_bytes += int(meta["bytes"])

    return {
        "backend": repo.name,
        "wrote_config": wrote_cfg,
        "wrote_partners": wrote_partners,
        "assets_uploaded": uploaded,
        "assets_skipped": skipped,
        "uploaded_binary_bytes": total_bytes,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Idempotently seed ExamProctor public website CMS rows into system_settings.")
    parser.add_argument("--backend", choices=("sqlite", "supabase"), required=True)
    parser.add_argument("--sqlite-path", default="")
    parser.add_argument("--assets-dir", required=True)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    _load_dotenv_file(ROOT / ".env")
    os.environ["DB_BACKEND"] = args.backend
    if args.backend == "sqlite" and args.sqlite_path:
        os.environ["SQLITE_PATH"] = str(Path(args.sqlite_path).resolve())

    assets_dir = Path(args.assets_dir).resolve()
    if not assets_dir.is_dir():
        print(json.dumps({"error": f"Assets directory not found: {assets_dir}"}))
        return 1

    res = _seed_with_repo(assets_dir, force=bool(args.force))
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
