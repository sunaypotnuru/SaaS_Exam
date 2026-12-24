from __future__ import annotations

import base64
import binascii
import copy
import hashlib
import io
import json
import logging
import re
import smtplib
import threading
import time
import uuid
from email.message import EmailMessage
from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict

import config
from database import repo, utcnow
import shared_state
from tenant_context import is_private_or_lan_host, strip_port
from turnstile import is_turnstile_active, public_turnstile_config, verify_turnstile_token

logger = logging.getLogger("examproctor.public_site")

PUBLIC_CONFIG_KEY = "public_site_config"
PUBLIC_PARTNERS_KEY = "public_site_partners"
PUBLIC_INQUIRIES_KEY = "public_site_inquiries"
ASSET_KEY_PREFIX = "public_site_asset:"

ASSET_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{2,63}$")
HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,24}$")

MAX_ASSET_BYTES = 500 * 1024
MAX_PARTNERS = 100
MAX_INQUIRIES = 200
MAX_SLIDES = 16
MAX_SHOWCASE_BLOCKS = 12
MAX_FAQS = 20
CONTACT_RATE_LIMIT = 5
CONTACT_RATE_WINDOW_S = 3600

_INQUIRY_LOCAL_LOCK = threading.Lock()
_RATE_LOCAL_LOCK = threading.Lock()
_RATE_LOCAL: Dict[str, List[float]] = {}

_ALLOWED_MIMES = {
    "image/webp": "webp",
    "image/png": "png",
    "image/jpeg": "jpeg",
}
_INQUIRY_STATUSES = frozenset({"NEW", "CONTACTED", "DEMO_BOOKED", "CLOSED"})


def _default_config() -> Dict[str, Any]:
    return {
        "published": True,
        "brand_tagline": "Secure, calm, multi-college exam operations",
        "brand_summary": "A dedicated digital examination platform built for universities and colleges running coding labs, theory assessments, and live practical exams under one roof.",
        "nav_cta_label": "Request Walkthrough",
        "show_sample_notice": True,
        "sections": {
            "highlights_title": "Why colleges choose ExamProctor",
            "carousel_title": "Tour every portal in 3D",
            "carousel_subtitle": "Step through the actual student, faculty, grading, administration, and recovery screens side by side.",
            "showcase_title": "Designed for calm exam days",
            "showcase_subtitle": "Clear explanations paired with real portal screens so faculty, exam cells, and leadership know what to expect.",
            "partners_title": "Connected colleges & institutions",
            "partners_subtitle": "Built to keep every campus portal separate, branded, and ready on exam morning.",
            "cta_heading": "Ready to run smoother exams this semester?",
            "cta_button_label": "Schedule a Campus Demo",
            "platform_eyebrow": "Platform Walkthrough",
            "platform_title": "Every screen built for clarity under exam pressure",
            "platform_subtitle": "Explore how students, faculty, invigilators, and college administrators collaborate safely.",
            "formats_title": "Supported Languages, Databases & Exam Formats",
            "formats_subtitle": "Everything ships ready to run offline on campus networks with zero per-machine setup.",
            "how_eyebrow": "Simple Rollout",
            "how_title": "From onboarding to final marks in four clear steps",
            "how_subtitle": "No complicated IT migrations. Spin up your college portal and run a practice exam the same week.",
            "security_eyebrow": "Trust & Governance",
            "security_title": "Built to protect exam fairness and campus privacy",
            "security_subtitle": "Plain-English safeguards designed for academic controllers, department heads, and university IT teams.",
        },
        "animation": {
            "enable_3d": True,
            "enable_tilt": True,
            "enable_autoplay": True,
            "enable_marquee": True,
            "autoplay_ms": 5500,
            "marquee_speed_s": 34,
        },
        "hero": {
            "eyebrow": "Built for modern university exam cells",
            "headline": "Run fair, stress-free lab and theory exams at campus scale.",
            "subheadline": "Give every college its own branded exam portal with live invigilation, multi-language coding workspaces, automatic draft recovery, and verifiable submissions — on your network or in the cloud.",
            "primary_cta_label": "Book a live walkthrough",
            "primary_cta_href": "/contact",
            "secondary_cta_label": "Explore the platform",
            "secondary_cta_href": "/platform",
            "hero_asset_id": "hero_workspace",
            "hero_asset_alt": "ExamProctor student and faculty exam workspace overview",
            "badge_one": "Auto-save protected",
            "badge_two": "Isolated college portals",
            "stats": [
                {"value": "16", "label": "Languages & web previews"},
                {"value": "3", "label": "Dedicated role portals"},
                {"value": "Auto", "label": "Draft & power-loss recovery"},
                {"value": "Multi-College", "label": "Isolated branded portals"},
            ],
        },
        "highlights": [
            {
                "icon": "shield",
                "title": "Focused Exam Environment",
                "body": "Desktop kiosk launcher blocks distracting apps and captures clear audit snapshots so exams remain fair without feeling intrusive.",
            },
            {
                "icon": "code",
                "title": "Ready-to-Run Coding Labs",
                "body": "Students write, test, and preview Python, C, C++, Java, SQL, JavaScript, Go, Rust, R, PHP, Ruby, Bash, HTML, CSS, and React with zero lab setup.",
            },
            {
                "icon": "layers",
                "title": "One Platform, Every College",
                "body": "Each institution gets its own web address, colors, logo, faculty accounts, student directory, and billing records kept completely separate.",
            },
            {
                "icon": "refresh",
                "title": "Zero Lost Work",
                "body": "Continuous background saving keeps student answers safe across browser refreshes, brief Wi-Fi drops, and sudden workstation restarts.",
            },
        ],
        "carousel_slides": [
            {
                "id": "slide_overview",
                "asset_id": "hero_workspace",
                "title": "Unified Exam Day Workspace",
                "category": "Overview",
                "caption": "Everything exam cells, faculty, and students need arranged in clear, distraction-free workspaces.",
                "alt": "Unified ExamProctor workspace preview",
            },
            {
                "id": "slide_student",
                "asset_id": "student_portal",
                "title": "Student Exam Portal",
                "category": "Student",
                "caption": "Clean personal dashboard showing upcoming exams, past submissions, and instant status updates.",
                "alt": "Student portal showing exam dashboard",
            },
            {
                "id": "slide_ide",
                "asset_id": "coding_ide",
                "title": "Multi-Language Coding Workspace",
                "category": "Student",
                "caption": "Smart code completion, integrated terminal, multi-file explorer, and live web preview right inside the exam window.",
                "alt": "Multi-language coding workspace during an exam",
            },
            {
                "id": "slide_mcq",
                "asset_id": "mcq_exam",
                "title": "Structured Theory & MCQ Runner",
                "category": "Student",
                "caption": "Question palette with mark-for-review, live timer, instant option saving, and clear submission checks.",
                "alt": "MCQ exam screen with question palette",
            },
            {
                "id": "slide_faculty",
                "asset_id": "faculty_command",
                "title": "Live Faculty Command Center",
                "category": "Faculty",
                "caption": "Watch student progress in real time, send announcements, extend timers, pause sessions, or lock rooms in one click.",
                "alt": "Faculty command center live monitor",
            },
            {
                "id": "slide_grading",
                "asset_id": "grading_results",
                "title": "Fast Review & Grading",
                "category": "Faculty",
                "caption": "Inspect answer sheets, code snapshots, and test outcomes side by side, then export clean grade reports.",
                "alt": "Grading and results review screen",
            },
            {
                "id": "slide_admin",
                "asset_id": "college_admin",
                "title": "College Admin & Brand Control",
                "category": "Admin",
                "caption": "Manage custom branding, themes, partner rosters, billing invoices, and exam policies from one console.",
                "alt": "College administration and branding console",
            },
            {
                "id": "slide_recovery",
                "asset_id": "safety_recovery",
                "title": "Calm Workstation Recovery",
                "category": "Operations",
                "caption": "If a student computer freezes or reboots, invigilators restore the workstation safely in seconds.",
                "alt": "Workstation unlock and recovery portal",
            },
        ],
        "showcase_blocks": [
            {
                "id": "blk_student_ide",
                "eyebrow": "For Students",
                "title": "A familiar coding desk that never loses an answer",
                "body": "Students step into a calm, high-contrast workspace built for long practical exams. Multi-file editing, smart autocomplete, live terminal output, and instant web previews work completely offline on campus LANs.",
                "bullets": [
                    "Automatic saving on every pause, click, and window switch",
                    "Local crash backup keeps work safe through reboots",
                    "Clear question drawer and live exam timer always in view",
                ],
                "asset_id": "coding_ide",
                "alt": "Student coding workspace with file explorer and terminal",
                "reverse": False,
            },
            {
                "id": "blk_faculty",
                "eyebrow": "For Faculty & Invigilators",
                "title": "Calm room control from question upload to final marks",
                "body": "Monitor every seat live without walking behind monitors. Launch exams, pause a room, broadcast instructions, unlock a restarted PC, and review finished answer bundles with full confidence.",
                "bullets": [
                    "Live attendance, device health, and snapshot review",
                    "One-click extra time for individuals or the full batch",
                    "Structured CSV/ZIP exports ready for exam cells",
                ],
                "asset_id": "faculty_command",
                "alt": "Faculty live exam command center",
                "reverse": True,
            },
            {
                "id": "blk_mcq",
                "eyebrow": "Theory & Mixed Papers",
                "title": "Flexible assessments beyond coding labs",
                "body": "Run timed multiple-choice papers, short theory responses, or hybrid coding-plus-theory slots in the same familiar portal with clear visual progress tracking.",
                "bullets": [
                    "Color-coded question navigator with review flags",
                    "Per-option saving protects answers before final submit",
                    "Accessible keyboard navigation and readable typography",
                ],
                "asset_id": "mcq_exam",
                "alt": "Student MCQ examination interface",
                "reverse": False,
            },
            {
                "id": "blk_admin",
                "eyebrow": "For University Leadership",
                "title": "Every campus branded cleanly, governed centrally",
                "body": "Onboard new colleges or departments in minutes with custom portals, independent rosters, optional modules, and GST-ready semester invoicing.",
                "bullets": [
                    "Per-college logo, colors, login screen, and feature controls",
                    "Clean semester seat counts and bank-transfer invoice records",
                    "Role-based access keeps staff strictly inside their campus",
                ],
                "asset_id": "college_admin",
                "alt": "Platform administration and college branding dashboard",
                "reverse": True,
            },
        ],
        "how_it_works": [
            {
                "step": "01",
                "title": "Onboard your college portal",
                "body": "Set up your custom web address, upload your logo and colors, and choose the exam modules your departments need.",
            },
            {
                "step": "02",
                "title": "Import rosters & schedule slots",
                "body": "Upload student and faculty lists via spreadsheet, attach question papers, and pick allowed coding languages or MCQ rules.",
            },
            {
                "step": "03",
                "title": "Run calm, monitored exams",
                "body": "Students take live exams inside the ExamProctor desktop app while faculty monitor progress, answer doubts, and handle recoveries live; browsers handle portal login, results, and downloads.",
            },
            {
                "step": "04",
                "title": "Grade, verify & archive",
                "body": "Review saved answers and snapshots, publish marks, verify sealed submission bundles, and download audit-ready reports.",
            },
        ],
        "supported_formats": [
            {"group": "Programming Languages", "items": ["Python", "C", "C++", "Java", "JavaScript", "TypeScript", "Go", "Rust", "PHP", "Ruby", "R", "Bash"]},
            {"group": "Databases & Web Previews", "items": ["SQLite", "MariaDB / MySQL", "PostgreSQL", "HTML5", "CSS3", "React (JSX)"]},
            {"group": "Exam Formats", "items": ["Multi-file coding labs", "Automated test grading", "Timed MCQs", "Viva & practical checks", "PDF question papers", "Custom starter templates"]},
        ],
        "security_points": [
            {
                "title": "Isolated Campus Workspaces",
                "body": "Each college operates inside its own protected portal so student rosters, exam papers, and grades never mix across institutions.",
            },
            {
                "title": "Protected Code Runs",
                "body": "Student programs run inside strict, short-lived boundaries with fair memory and time limits so one infinite loop never slows down the lab.",
            },
            {
                "title": "Verifiable Answer Bundles",
                "body": "Every completed exam is sealed with a tamper-evident fingerprint so exam cells can prove a submission remained untouched after turn-in.",
            },
            {
                "title": "Clear Role Boundaries",
                "body": "Platform founders, college admins, exam department staff, faculty, invigilators, and students each see only the controls their job requires.",
            },
            {
                "title": "Offline-Ready Campus Delivery",
                "body": "Code editors, completions, and assets run directly from your server without relying on fragile external downloads during exam hours.",
            },
            {
                "title": "Accountable Activity History",
                "body": "Important actions — slot changes, unlocks, branding edits, and billing updates — are recorded chronologically for transparent review.",
            },
        ],
        "pricing_note": {
            "heading": "Simple, transparent campus billing",
            "body": "Pay per active student per semester or reserve an annual seat pack for predictable budgets. Invoices support offline institutional bank transfer (NEFT/RTGS/IMPS) with full GST details.",
            "highlights": [
                "No hidden per-exam fees or surprise overages",
                "Dedicated sandbox testing before your first live batch",
                "GST-ready invoices reconciled cleanly via bank transfer",
            ],
        },
        "faqs": [
            {
                "question": "Does ExamProctor work on slower campus Wi-Fi or offline labs?",
                "answer": "Yes. The editor, language completions, and exam interface are delivered straight from your exam server with automatic local backup so brief network drops never cost a student their answers.",
            },
            {
                "question": "Can we run both Windows and macOS lab computers?",
                "answer": "Yes. Native student and faculty installers are available for Windows and macOS (both Apple Silicon and Intel), alongside browser-based portals for faculty and exam cells.",
            },
            {
                "question": "Can one university host multiple colleges or departments separately?",
                "answer": "Yes. Each college gets its own web address, branding, colors, staff roster, student directory, and billing statement inside one easy-to-manage platform.",
            },
            {
                "question": "What happens if a lab computer restarts mid-exam?",
                "answer": "Saved code and answers are preserved on both the server and the local workstation backup. Invigilators can safely unlock the seat so the student resumes where they stopped.",
            },
            {
                "question": "How do institutions pay for ExamProctor?",
                "answer": "We support direct institutional bank transfers (NEFT, RTGS, IMPS) with GST-compliant semester tax invoices and clear seat-count reporting — no credit card required.",
            },
        ],
        "contact": {
            "heading": "Talk to our team about your next exam cycle",
            "subheading": "Tell us your campus size and exam formats. We will arrange a live walkthrough tailored to your faculty and lab setup.",
            "email": "sales@examproctor.example",
            "phone": "",
            "office_hours": "Mon–Sat, 9:30 AM – 6:30 PM IST",
            "location": "India",
            "response_note": "Typical response within one business day.",
        },
        "footer": {
            "description": "Reliable, multi-college digital examination infrastructure built for calm lab and theory assessments.",
            "columns": [
                {
                    "title": "Product",
                    "links": [
                        {"label": "Home", "href": "/"},
                        {"label": "Platform Features", "href": "/platform"},
                        {"label": "How It Works", "href": "/how-it-works"},
                        {"label": "Security & Privacy", "href": "/security"},
                    ],
                },
                {
                    "title": "Portals",
                    "links": [
                        {"label": "Student Workspace", "href": "/platform#student"},
                        {"label": "Faculty Command", "href": "/platform#faculty"},
                        {"label": "College Admin", "href": "/platform#admin"},
                        {"label": "Workstation Recovery", "href": "/how-it-works#recovery"},
                    ],
                },
                {
                    "title": "Resources",
                    "links": [
                        {"label": "Supported Languages", "href": "/platform#formats"},
                        {"label": "FAQ", "href": "/contact#faq"},
                        {"label": "Contact Sales", "href": "/contact"},
                        {"label": "Campus Rollout Guide", "href": "/how-it-works"},
                    ],
                },
                {
                    "title": "Legal & Access",
                    "links": [
                        {"label": "Privacy Summary", "href": "/security#privacy"},
                        {"label": "Acceptable Use", "href": "/security#governance"},
                        {"label": "Talk to Sales", "href": "/contact"},
                    ],
                },
            ],
            "copyright_text": "ExamProctor. All rights reserved.",
            "show_founder_login": True,
        },
    }


def _default_partners() -> List[Dict[str, Any]]:
    return [
        {
            "id": "partner_northbridge",
            "name": "Northbridge Institute of Technology",
            "short_label": "NIT",
            "city": "Pune",
            "category": "Engineering",
            "accent_color": "#1D4ED8",
            "logo_asset_id": "partner_northbridge",
            "website_url": "",
            "is_sample": True,
            "active": True,
        },
        {
            "id": "partner_meridian",
            "name": "Meridian School of Computing",
            "short_label": "MSC",
            "city": "Bengaluru",
            "category": "Computer Science",
            "accent_color": "#0F766E",
            "logo_asset_id": "partner_meridian",
            "website_url": "",
            "is_sample": True,
            "active": True,
        },
        {
            "id": "partner_crescent",
            "name": "Crescent Ridge University",
            "short_label": "CRU",
            "city": "Hyderabad",
            "category": "University",
            "accent_color": "#4338CA",
            "logo_asset_id": "partner_crescent",
            "website_url": "",
            "is_sample": True,
            "active": True,
        },
        {
            "id": "partner_summit",
            "name": "Summit Valley Engineering College",
            "short_label": "SVEC",
            "city": "Chennai",
            "category": "Engineering",
            "accent_color": "#B45309",
            "logo_asset_id": "partner_summit",
            "website_url": "",
            "is_sample": True,
            "active": True,
        },
        {
            "id": "partner_riverstone",
            "name": "Riverstone Arts & Science College",
            "short_label": "RASC",
            "city": "Mumbai",
            "category": "Arts & Science",
            "accent_color": "#BE123C",
            "logo_asset_id": "partner_riverstone",
            "website_url": "",
            "is_sample": True,
            "active": True,
        },
        {
            "id": "partner_horizon",
            "name": "Horizon Polytechnic Academy",
            "short_label": "HPA",
            "city": "Ahmedabad",
            "category": "Polytechnic",
            "accent_color": "#0369A1",
            "logo_asset_id": "partner_horizon",
            "website_url": "",
            "is_sample": True,
            "active": True,
        },
    ]


def _clean_text(val: Any, max_len: int = 300, *, allow_empty: bool = True, field: str = "field") -> str:
    s = str("" if val is None else val).replace("\x00", "")
    s = re.sub(r"[\r\n\t]+", " ", s).strip()
    if len(s) > max_len:
        s = s[:max_len].strip()
    if not allow_empty and not s:
        raise ValueError(f"{field} cannot be empty.")
    return s


def _clean_multiline(val: Any, max_len: int = 1200, *, allow_empty: bool = True, field: str = "field") -> str:
    s = str("" if val is None else val).replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if len(s) > max_len:
        s = s[:max_len].strip()
    if not allow_empty and not s:
        raise ValueError(f"{field} cannot be empty.")
    return s


def _clean_href(val: Any, field: str = "href") -> str:
    s = str("" if val is None else val).strip()
    if not s:
        return ""
    if len(s) > 400:
        raise ValueError(f"{field} is too long.")
    if any(ch in s for ch in ('"', "'", "<", ">", "\r", "\n", "\x00")):
        raise ValueError(f"{field} contains disallowed characters.")
    low = s.lower()
    if low.startswith(("javascript:", "vbscript:", "data:")):
        raise ValueError(f"{field} protocol is not allowed.")
    if s.startswith("/") and not s.startswith("//") and ".." not in s:
        return s
    if low.startswith(("https://", "mailto:")):
        return s
    if low.startswith("http://"):
        host_part = s[7:].split("/", 1)[0].split("?", 1)[0]
        if is_private_or_lan_host(strip_port(host_part)):
            return s
    raise ValueError(f"{field} must be a relative /path, https://, or mailto: link.")


def _clean_hex(val: Any, default: str = "#1D4ED8") -> str:
    s = str("" if val is None else val).strip()
    if not s:
        return default
    if not HEX_COLOR_RE.match(s):
        raise ValueError(f"Invalid hex color '{s}'.")
    return s.upper()


def _clean_asset_id(val: Any, *, allow_empty: bool = True) -> str:
    s = str("" if val is None else val).strip().lower()
    if not s:
        if allow_empty:
            return ""
        raise ValueError("asset_id is required.")
    if not ASSET_ID_RE.match(s):
        raise ValueError("asset_id must be 3–64 lowercase letters, numbers, hyphens, or underscores.")
    return s


def _clamp_int(val: Any, lo: int, hi: int, default: int) -> int:
    try:
        n = int(val)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, n))


def _load_setting_json(key: str, default: Any) -> Any:
    try:
        rows = repo.select("system_settings", {"key": key}, limit=1)
        if rows and rows[0].get("value"):
            parsed = json.loads(rows[0]["value"])
            return parsed
    except Exception as exc:
        logger.warning("Failed reading system_settings[%s]: %s", key, type(exc).__name__)
    return copy.deepcopy(default)


def _save_setting_json(key: str, value: Any) -> None:
    repo.upsert(
        "system_settings",
        {"key": key, "value": json.dumps(value, ensure_ascii=False), "updated_at": utcnow()},
        on_conflict="key",
    )


def get_site_config() -> Dict[str, Any]:
    defaults = _default_config()
    raw = _load_setting_json(PUBLIC_CONFIG_KEY, None)
    if not isinstance(raw, dict):
        return defaults
    merged = copy.deepcopy(defaults)
    for k in ("published", "show_sample_notice"):
        if k in raw:
            merged[k] = bool(raw[k])
    for k in ("brand_tagline", "brand_summary", "nav_cta_label"):
        if k in raw:
            merged[k] = _clean_text(raw[k], 400 if k == "brand_summary" else (60 if k == "nav_cta_label" else 140))
    if isinstance(raw.get("sections"), dict):
        for sk in merged["sections"]:
            if sk in raw["sections"]:
                merged["sections"][sk] = _clean_text(raw["sections"][sk], 240)
    if isinstance(raw.get("animation"), dict):
        anim = merged["animation"]
        for bk in ("enable_3d", "enable_tilt", "enable_autoplay", "enable_marquee"):
            if bk in raw["animation"]:
                anim[bk] = bool(raw["animation"][bk])
        anim["autoplay_ms"] = _clamp_int(raw["animation"].get("autoplay_ms"), 3000, 12000, anim["autoplay_ms"])
        anim["marquee_speed_s"] = _clamp_int(raw["animation"].get("marquee_speed_s"), 15, 90, anim["marquee_speed_s"])
    if isinstance(raw.get("hero"), dict):
        merged["hero"].update({k: v for k, v in raw["hero"].items() if k in merged["hero"]})
    for list_key in ("highlights", "carousel_slides", "showcase_blocks", "how_it_works", "supported_formats", "security_points", "faqs"):
        if isinstance(raw.get(list_key), list):
            merged[list_key] = raw[list_key]
    if isinstance(raw.get("pricing_note"), dict):
        merged["pricing_note"].update(raw["pricing_note"])
    if isinstance(raw.get("contact"), dict):
        merged["contact"].update(raw["contact"])
    if isinstance(raw.get("footer"), dict):
        merged["footer"].update(raw["footer"])
    return merged


def validate_and_save_site_config(payload: Dict[str, Any]) -> Dict[str, Any]:
    cur = get_site_config()
    if "published" in payload:
        cur["published"] = bool(payload["published"])
    if "show_sample_notice" in payload:
        cur["show_sample_notice"] = bool(payload["show_sample_notice"])
    if "brand_tagline" in payload:
        cur["brand_tagline"] = _clean_text(payload["brand_tagline"], 140)
    if "brand_summary" in payload:
        cur["brand_summary"] = _clean_text(payload["brand_summary"], 400)
    if "nav_cta_label" in payload:
        cur["nav_cta_label"] = _clean_text(payload["nav_cta_label"], 60)
    if isinstance(payload.get("sections"), dict):
        sec = dict(cur.get("sections") or _default_config()["sections"])
        for sk in _default_config()["sections"]:
            if sk in payload["sections"]:
                sec[sk] = _clean_text(payload["sections"][sk], 240)
        cur["sections"] = sec

    if isinstance(payload.get("animation"), dict):
        src = payload["animation"]
        anim = dict(cur["animation"])
        for bk in ("enable_3d", "enable_tilt", "enable_autoplay", "enable_marquee"):
            if bk in src:
                anim[bk] = bool(src[bk])
        if "autoplay_ms" in src:
            anim["autoplay_ms"] = _clamp_int(src["autoplay_ms"], 3000, 12000, 5500)
        if "marquee_speed_s" in src:
            anim["marquee_speed_s"] = _clamp_int(src["marquee_speed_s"], 15, 90, 34)
        cur["animation"] = anim

    if isinstance(payload.get("hero"), dict):
        src = payload["hero"]
        hero = dict(cur["hero"])
        for tk, ml in (
            ("eyebrow", 100),
            ("headline", 180),
            ("subheadline", 420),
            ("primary_cta_label", 60),
            ("secondary_cta_label", 60),
            ("hero_asset_alt", 180),
            ("badge_one", 60),
            ("badge_two", 60),
        ):
            if tk in src:
                hero[tk] = _clean_text(src[tk], ml)
        for hk in ("primary_cta_href", "secondary_cta_href"):
            if hk in src:
                hero[hk] = _clean_href(src[hk], f"hero.{hk}")
        if "hero_asset_id" in src:
            hero["hero_asset_id"] = _clean_asset_id(src["hero_asset_id"])
        if isinstance(src.get("stats"), list):
            hero["stats"] = [
                {
                    "value": _clean_text(st.get("value"), 40),
                    "label": _clean_text(st.get("label"), 80),
                }
                for st in src["stats"][:6]
                if isinstance(st, dict)
            ]
        cur["hero"] = hero

    if isinstance(payload.get("highlights"), list):
        cur["highlights"] = [
            {
                "icon": _clean_text(h.get("icon"), 30) or "shield",
                "title": _clean_text(h.get("title"), 90, allow_empty=False, field="highlights.title"),
                "body": _clean_text(h.get("body"), 320),
            }
            for h in payload["highlights"][:8]
            if isinstance(h, dict)
        ]

    if isinstance(payload.get("carousel_slides"), list):
        slides = []
        for idx, sl in enumerate(payload["carousel_slides"][:MAX_SLIDES]):
            if not isinstance(sl, dict):
                continue
            sid = _clean_text(sl.get("id") or f"slide_{idx + 1}", 64)
            slides.append({
                "id": re.sub(r"[^a-zA-Z0-9_-]", "_", sid)[:64] or f"slide_{idx + 1}",
                "asset_id": _clean_asset_id(sl.get("asset_id")),
                "title": _clean_text(sl.get("title"), 90, allow_empty=False, field="slide.title"),
                "category": _clean_text(sl.get("category"), 40),
                "caption": _clean_text(sl.get("caption"), 280),
                "alt": _clean_text(sl.get("alt"), 180),
            })
        cur["carousel_slides"] = slides

    if isinstance(payload.get("showcase_blocks"), list):
        blocks = []
        for idx, blk in enumerate(payload["showcase_blocks"][:MAX_SHOWCASE_BLOCKS]):
            if not isinstance(blk, dict):
                continue
            bid = _clean_text(blk.get("id") or f"blk_{idx + 1}", 64)
            bullets = [
                _clean_text(b, 180) for b in (blk.get("bullets") or [])[:6] if _clean_text(b, 180)
            ]
            blocks.append({
                "id": re.sub(r"[^a-zA-Z0-9_-]", "_", bid)[:64] or f"blk_{idx + 1}",
                "eyebrow": _clean_text(blk.get("eyebrow"), 60),
                "title": _clean_text(blk.get("title"), 120, allow_empty=False, field="showcase_blocks.title"),
                "body": _clean_text(blk.get("body"), 500),
                "bullets": bullets,
                "asset_id": _clean_asset_id(blk.get("asset_id")),
                "alt": _clean_text(blk.get("alt"), 180),
                "reverse": bool(blk.get("reverse", idx % 2 == 1)),
            })
        cur["showcase_blocks"] = blocks

    if isinstance(payload.get("how_it_works"), list):
        cur["how_it_works"] = [
            {
                "step": _clean_text(s.get("step") or f"0{i + 1}", 8),
                "title": _clean_text(s.get("title"), 90, allow_empty=False, field="how_it_works.title"),
                "body": _clean_text(s.get("body"), 320),
            }
            for i, s in enumerate(payload["how_it_works"][:8])
            if isinstance(s, dict)
        ]

    if isinstance(payload.get("supported_formats"), list):
        cur["supported_formats"] = [
            {
                "group": _clean_text(g.get("group"), 80),
                "items": [_clean_text(x, 60) for x in (g.get("items") or [])[:24] if _clean_text(x, 60)],
            }
            for g in payload["supported_formats"][:6]
            if isinstance(g, dict)
        ]

    if isinstance(payload.get("security_points"), list):
        cur["security_points"] = [
            {
                "title": _clean_text(p.get("title"), 90),
                "body": _clean_text(p.get("body"), 320),
            }
            for p in payload["security_points"][:10]
            if isinstance(p, dict)
        ]

    if isinstance(payload.get("pricing_note"), dict):
        pn = payload["pricing_note"]
        cur["pricing_note"] = {
            "heading": _clean_text(pn.get("heading"), 120),
            "body": _clean_text(pn.get("body"), 400),
            "highlights": [_clean_text(x, 140) for x in (pn.get("highlights") or [])[:6] if _clean_text(x, 140)],
        }

    if isinstance(payload.get("faqs"), list):
        cur["faqs"] = [
            {
                "question": _clean_text(f.get("question"), 200, allow_empty=False, field="faqs.question"),
                "answer": _clean_text(f.get("answer"), 600, allow_empty=False, field="faqs.answer"),
            }
            for f in payload["faqs"][:MAX_FAQS]
            if isinstance(f, dict)
        ]

    if isinstance(payload.get("contact"), dict):
        src = payload["contact"]
        ct = dict(cur["contact"])
        for tk, ml in (
            ("heading", 120),
            ("subheading", 300),
            ("email", 140),
            ("phone", 40),
            ("office_hours", 120),
            ("location", 120),
            ("response_note", 160),
        ):
            if tk in src:
                ct[tk] = _clean_text(src[tk], ml)
        if ct.get("email") and not EMAIL_RE.match(ct["email"]):
            raise ValueError("contact.email must be a valid email address.")
        cur["contact"] = ct

    if isinstance(payload.get("footer"), dict):
        src = payload["footer"]
        ft = dict(cur["footer"])
        if "description" in src:
            ft["description"] = _clean_text(src["description"], 260)
        if "copyright_text" in src:
            ft["copyright_text"] = _clean_text(src["copyright_text"], 140)
        if "show_founder_login" in src:
            ft["show_founder_login"] = bool(src["show_founder_login"])
        if isinstance(src.get("columns"), list):
            cols = []
            for col in src["columns"][:4]:
                if not isinstance(col, dict):
                    continue
                links = []
                for lk in (col.get("links") or [])[:8]:
                    if not isinstance(lk, dict):
                        continue
                    label = _clean_text(lk.get("label"), 60)
                    href = _clean_href(lk.get("href"), "footer.link.href")
                    if label and href:
                        links.append({"label": label, "href": href})
                cols.append({"title": _clean_text(col.get("title"), 50), "links": links})
            ft["columns"] = cols
        cur["footer"] = ft

    _save_setting_json(PUBLIC_CONFIG_KEY, cur)
    return cur


def get_partners() -> List[Dict[str, Any]]:
    raw = _load_setting_json(PUBLIC_PARTNERS_KEY, None)
    if not isinstance(raw, list):
        return _default_partners()
    return raw


def validate_and_save_partners(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not isinstance(items, list):
        raise ValueError("partners must be a list.")
    if len(items) > MAX_PARTNERS:
        raise ValueError(f"Maximum {MAX_PARTNERS} connected colleges allowed.")
    out: List[Dict[str, Any]] = []
    seen = set()
    for idx, p in enumerate(items):
        if not isinstance(p, dict):
            continue
        raw_id = str(p.get("id") or f"partner_{idx + 1}").strip().lower()
        pid = re.sub(r"[^a-z0-9_-]", "_", raw_id)[:64] or f"partner_{idx + 1}"
        if pid in seen:
            pid = f"{pid}_{idx + 1}"[:64]
        seen.add(pid)
        name = _clean_text(p.get("name"), 120, allow_empty=False, field="partner.name")
        short_label = _clean_text(p.get("short_label"), 12) or name[:4].upper()
        website_url = _clean_href(p.get("website_url"), "partner.website_url")
        if website_url and website_url.startswith("mailto:"):
            raise ValueError("partner.website_url cannot be mailto:.")
        out.append({
            "id": pid,
            "name": name,
            "short_label": short_label.upper(),
            "city": _clean_text(p.get("city"), 60),
            "category": _clean_text(p.get("category"), 50),
            "accent_color": _clean_hex(p.get("accent_color"), "#1D4ED8"),
            "logo_asset_id": _clean_asset_id(p.get("logo_asset_id")),
            "website_url": website_url,
            "is_sample": bool(p.get("is_sample", False)),
            "active": bool(p.get("active", True)),
        })
    _save_setting_json(PUBLIC_PARTNERS_KEY, out)
    return out


def _decode_and_check_image_pillow(raw: bytes, expected_mime: str) -> Tuple[int, int]:
    from PIL import Image

    prev_max = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = 4_096 * 4_096
    try:
        with Image.open(io.BytesIO(raw)) as img:
            w, h = img.size
            if w <= 0 or h <= 0 or w > 4096 or h > 4096:
                raise ValueError("Image dimensions must be between 1x1 and 4096x4096 pixels.")
            fmt_map = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}
            actual_mime = fmt_map.get(str(img.format or "").upper())
            if actual_mime != expected_mime:
                raise ValueError("Image file content does not match the declared format.")
            return int(w), int(h)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Image could not be decoded safely as a valid PNG, JPEG, or WebP file.") from exc
    finally:
        Image.MAX_IMAGE_PIXELS = prev_max


def _detect_image_mime_and_size(raw: bytes) -> Tuple[str, int, int]:
    if raw.startswith(b"\x89PNG\r\n\x1a\n") and len(raw) >= 24:
        w, h = _decode_and_check_image_pillow(raw, "image/png")
        return "image/png", w, h
    if raw.startswith(b"\xff\xd8\xff"):
        w, h = _decode_and_check_image_pillow(raw, "image/jpeg")
        return "image/jpeg", w, h
    if raw.startswith(b"RIFF") and len(raw) >= 30 and raw[8:12] == b"WEBP":
        w, h = _decode_and_check_image_pillow(raw, "image/webp")
        return "image/webp", w, h
    head = raw[:256].lstrip().lower()
    if head.startswith((b"<svg", b"<?xml", b"<!doctype", b"<html", b"<script")):
        raise ValueError("SVG, XML, HTML, and script payloads are strictly rejected.")
    raise ValueError("Only valid WebP, PNG, or JPEG image bytes are allowed.")


def list_asset_metadata() -> List[Dict[str, Any]]:
    rows = repo.select("system_settings", {}, limit=500) or []
    out: List[Dict[str, Any]] = []
    for r in rows:
        k = str(r.get("key") or "")
        if not k.startswith(ASSET_KEY_PREFIX):
            continue
        try:
            obj = json.loads(r.get("value") or "{}")
            if not isinstance(obj, dict):
                continue
            aid = str(obj.get("id") or k[len(ASSET_KEY_PREFIX) :])
            out.append({
                "id": aid,
                "url": f"/api/public/site-assets/{aid}",
                "mime": str(obj.get("mime") or "image/webp"),
                "bytes": int(obj.get("bytes") or 0),
                "width": int(obj.get("width") or 0),
                "height": int(obj.get("height") or 0),
                "alt": str(obj.get("alt") or ""),
                "label": str(obj.get("label") or aid),
                "kind": str(obj.get("kind") or "screenshot"),
                "updated_at": str(obj.get("updated_at") or r.get("updated_at") or ""),
            })
        except Exception:
            continue
    out.sort(key=lambda x: (x.get("kind", ""), x.get("id", "")))
    return out


def get_asset_binary(asset_id: str) -> Optional[Tuple[bytes, str, str]]:
    try:
        aid = _clean_asset_id(asset_id, allow_empty=False)
    except ValueError:
        return None
    rows = repo.select("system_settings", {"key": f"{ASSET_KEY_PREFIX}{aid}"}, limit=1)
    if not rows or not rows[0].get("value"):
        return None
    try:
        obj = json.loads(rows[0]["value"])
        mime = str(obj.get("mime") or "")
        if mime not in _ALLOWED_MIMES:
            return None
        raw = base64.b64decode(obj.get("data_b64") or "", validate=True)
        etag = f'"{hashlib.sha256(raw).hexdigest()[:24]}"'
        return raw, mime, etag
    except Exception:
        return None


def save_asset(
    asset_id: str,
    data_url_or_b64: str,
    *,
    alt: str = "",
    label: str = "",
    kind: str = "screenshot",
) -> Dict[str, Any]:
    aid = _clean_asset_id(asset_id, allow_empty=False)
    raw_in = str(data_url_or_b64 or "").strip()
    if not raw_in:
        raise ValueError("Image data is required.")
    if raw_in.lower().startswith("data:"):
        if "," not in raw_in:
            raise ValueError("Malformed data URL.")
        header, b64_part = raw_in.split(",", 1)
        hlow = header.lower()
        if "svg" in hlow or "html" in hlow or "xml" in hlow or "text/" in hlow:
            raise ValueError("SVG, HTML, and XML uploads are strictly rejected.")
    else:
        b64_part = raw_in
    b64_clean = re.sub(r"\s+", "", b64_part)
    if len(b64_clean) > int(MAX_ASSET_BYTES * 1.45):
        raise ValueError(f"Asset exceeds maximum size of {MAX_ASSET_BYTES // 1024} KB.")
    try:
        raw = base64.b64decode(b64_clean, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("Invalid base64 image payload.") from exc
    if not raw:
        raise ValueError("Empty image payload.")
    if len(raw) > MAX_ASSET_BYTES:
        raise ValueError(f"Decoded image is {len(raw) // 1024} KB (max {MAX_ASSET_BYTES // 1024} KB).")
    mime, w, h = _detect_image_mime_and_size(raw)
    clean_kind = "partner_logo" if str(kind).lower() == "partner_logo" else "screenshot"
    rec = {
        "id": aid,
        "mime": mime,
        "data_b64": base64.b64encode(raw).decode("ascii"),
        "bytes": len(raw),
        "width": w,
        "height": h,
        "alt": _clean_text(alt, 200),
        "label": _clean_text(label, 100) or aid,
        "kind": clean_kind,
        "updated_at": utcnow(),
    }
    _save_setting_json(f"{ASSET_KEY_PREFIX}{aid}", rec)
    return {
        "id": aid,
        "url": f"/api/public/site-assets/{aid}",
        "mime": mime,
        "bytes": len(raw),
        "width": w,
        "height": h,
        "alt": rec["alt"],
        "label": rec["label"],
        "kind": clean_kind,
        "updated_at": rec["updated_at"],
    }


def delete_asset(asset_id: str) -> bool:
    aid = _clean_asset_id(asset_id, allow_empty=False)
    key = f"{ASSET_KEY_PREFIX}{aid}"
    existing = repo.select("system_settings", {"key": key}, limit=1)
    if not existing:
        return False
    repo.delete("system_settings", {"key": key})
    return True


def _check_contact_rate_limit(ip: str) -> bool:
    safe_ip = re.sub(r"[^A-Za-z0-9.:_-]", "_", str(ip or "unknown"))[:64]
    cli = shared_state.get_redis_client()
    if cli is not None:
        try:
            rk = f"ep:rl:public_contact:{safe_ip}"
            cur = int(cli.incr(rk))
            if cur == 1:
                cli.expire(rk, CONTACT_RATE_WINDOW_S)
            return cur <= CONTACT_RATE_LIMIT
        except Exception:
            pass
    now = time.monotonic()
    with _RATE_LOCAL_LOCK:
        hits = [ts for ts in _RATE_LOCAL.get(safe_ip, []) if now - ts < CONTACT_RATE_WINDOW_S]
        if len(hits) >= CONTACT_RATE_LIMIT:
            _RATE_LOCAL[safe_ip] = hits
            return False
        hits.append(now)
        _RATE_LOCAL[safe_ip] = hits
        if len(_RATE_LOCAL) > 2048:
            stale = [k for k, v in _RATE_LOCAL.items() if not v or now - v[-1] >= CONTACT_RATE_WINDOW_S]
            for k in stale:
                _RATE_LOCAL.pop(k, None)
        return True


def _reset_contact_rate_limits() -> None:
    with _RATE_LOCAL_LOCK:
        _RATE_LOCAL.clear()


def _send_inquiry_email_best_effort(inquiry: Dict[str, Any]) -> bool:
    if not config.SMTP_HOST or not config.SALES_INQUIRY_TO_EMAIL:
        return False
    try:
        msg = EmailMessage()
        msg["Subject"] = _clean_text(f"New ExamProctor Inquiry: {inquiry['institution']}", 140)
        sender = _clean_text(config.SMTP_FROM or config.SMTP_USER or "noreply@examproctor.local", 140)
        recipient = _clean_text(config.SALES_INQUIRY_TO_EMAIL, 140)
        msg["From"] = sender
        msg["To"] = recipient
        if inquiry.get("email"):
            msg["Reply-To"] = _clean_text(inquiry["email"], 140)
        body = (
            f"Institution: {inquiry.get('institution', '')}\n"
            f"Name: {inquiry.get('name', '')}\n"
            f"Email: {inquiry.get('email', '')}\n"
            f"Phone: {inquiry.get('phone', '')}\n"
            f"Role: {inquiry.get('role', '')}\n"
            f"Estimated Students: {inquiry.get('student_count', '')}\n"
            f"Submitted At: {inquiry.get('created_at', '')}\n\n"
            f"Message:\n{inquiry.get('message', '')}\n"
        )
        msg.set_content(body)
        with smtplib.SMTP(config.SMTP_HOST, int(config.SMTP_PORT or 587), timeout=8) as smtp:
            smtp.ehlo()
            if int(config.SMTP_PORT or 587) in (587, 25):
                try:
                    smtp.starttls()
                except smtplib.SMTPException:
                    pass
            if config.SMTP_USER and config.SMTP_PASSWORD:
                smtp.login(config.SMTP_USER, config.SMTP_PASSWORD)
            smtp.send_message(msg)
        return True
    except Exception as exc:
        logger.warning("Sales inquiry SMTP notification skipped (%s)", type(exc).__name__)
        return False


def get_inquiries() -> List[Dict[str, Any]]:
    raw = _load_setting_json(PUBLIC_INQUIRIES_KEY, [])
    return raw if isinstance(raw, list) else []


def _record_inquiry(entry: Dict[str, Any]) -> Dict[str, Any]:
    with _INQUIRY_LOCAL_LOCK:
        with shared_state.candidate_lock("public_site", "global", "inquiries", "write", ttl_seconds=8.0, wait_seconds=4.0):
            items = get_inquiries()
            items.insert(0, entry)
            trimmed = items[:MAX_INQUIRIES]
            _save_setting_json(PUBLIC_INQUIRIES_KEY, trimmed)
    return entry


def update_inquiry_status(inquiry_id: str, status: str) -> Optional[Dict[str, Any]]:
    st = str(status or "").strip().upper()
    if st not in _INQUIRY_STATUSES:
        raise ValueError(f"status must be one of {sorted(_INQUIRY_STATUSES)}.")
    with _INQUIRY_LOCAL_LOCK:
        with shared_state.candidate_lock("public_site", "global", "inquiries", "write", ttl_seconds=8.0, wait_seconds=4.0):
            items = get_inquiries()
            for item in items:
                if str(item.get("id")) == str(inquiry_id):
                    item["status"] = st
                    item["updated_at"] = utcnow()
                    _save_setting_json(PUBLIC_INQUIRIES_KEY, items)
                    return item
    return None


def delete_inquiry(inquiry_id: str) -> bool:
    with _INQUIRY_LOCAL_LOCK:
        with shared_state.candidate_lock("public_site", "global", "inquiries", "write", ttl_seconds=8.0, wait_seconds=4.0):
            items = get_inquiries()
            nxt = [x for x in items if str(x.get("id")) != str(inquiry_id)]
            if len(nxt) == len(items):
                return False
            _save_setting_json(PUBLIC_INQUIRIES_KEY, nxt)
            return True


def build_founder_login_url(request: Request) -> str:
    scheme = "https" if (config.FORCE_HTTPS or request.url.scheme == "https") else "http"
    if config.BASE_DOMAIN:
        return f"{scheme}://{config.ADMIN_SUBDOMAIN}.{config.BASE_DOMAIN}"
    host = strip_port(request.headers.get("host", ""))
    if host and not is_private_or_lan_host(host):
        return f"{scheme}://{config.ADMIN_SUBDOMAIN}.{host}"
    return f"{scheme}://{config.ADMIN_SUBDOMAIN}.localhost"


def _platform_brand_asset_url(kind: str, raw_val: str) -> str:
    val = str(raw_val or "").strip()
    if not val:
        return "/examproctor-logo.png" if kind == "logo" else "/favicon.png"
    if val.startswith("data:image/"):
        tag = hashlib.sha256(val.encode("utf-8")).hexdigest()[:12]
        return f"/api/public/platform-asset/{kind}?v={tag}"
    return val


def get_platform_brand_asset_binary(kind: str) -> Optional[Tuple[bytes, str, str]]:
    from platform_api import get_platform_branding

    if kind not in ("logo", "favicon"):
        return None
    pbrand = get_platform_branding()
    raw_val = str(pbrand.get("logo_url" if kind == "logo" else "favicon_url") or "").strip()
    if not raw_val.startswith("data:image/") or "," not in raw_val:
        return None
    hdr, b64_part = raw_val.split(",", 1)
    m = re.match(r"^data:(image/(?:png|jpeg|webp));base64$", hdr.strip(), re.I)
    if not m:
        return None
    try:
        raw = base64.b64decode(re.sub(r"\s+", "", b64_part), validate=True)
    except Exception:
        return None
    etag = f'"{hashlib.sha256(raw).hexdigest()[:24]}"'
    return raw, m.group(1).lower(), etag


def build_public_website_payload(request: Request) -> Dict[str, Any]:
    from platform_api import get_platform_branding

    cfg = get_site_config()
    partners = [p for p in get_partners() if p.get("active", True)]
    assets = list_asset_metadata()
    asset_map = {a["id"]: a for a in assets}
    pbrand = dict(get_platform_branding() or {})
    pbrand["logo_url"] = _platform_brand_asset_url("logo", pbrand.get("logo_url") or "")
    pbrand["favicon_url"] = _platform_brand_asset_url("favicon", pbrand.get("favicon_url") or "")
    ts_cfg = public_turnstile_config()
    return {
        "published": bool(cfg.get("published", True)),
        "platform_branding": pbrand,
        "founder_login_url": build_founder_login_url(request),
        "turnstile_enabled": bool(ts_cfg.get("turnstile_enabled", False)),
        "turnstile_site_key": str(ts_cfg.get("turnstile_site_key") or ""),
        "config": cfg,
        "partners": partners,
        "assets": asset_map,
    }


def reset_public_site_defaults() -> Dict[str, Any]:
    cfg = _default_config()
    partners = _default_partners()
    _save_setting_json(PUBLIC_CONFIG_KEY, cfg)
    _save_setting_json(PUBLIC_PARTNERS_KEY, partners)
    return {"config": cfg, "partners": partners}


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ContactSalesReq(_StrictModel):
    name: str
    institution: str
    email: str
    phone: Optional[str] = ""
    role: Optional[str] = ""
    student_count: Optional[str] = ""
    message: str
    website: Optional[str] = ""
    turnstile_token: Optional[str] = ""


class WebsiteConfigUpdateReq(_StrictModel):
    published: Optional[bool] = None
    show_sample_notice: Optional[bool] = None
    brand_tagline: Optional[str] = None
    brand_summary: Optional[str] = None
    nav_cta_label: Optional[str] = None
    sections: Optional[Dict[str, Any]] = None
    animation: Optional[Dict[str, Any]] = None
    hero: Optional[Dict[str, Any]] = None
    highlights: Optional[List[Dict[str, Any]]] = None
    carousel_slides: Optional[List[Dict[str, Any]]] = None
    showcase_blocks: Optional[List[Dict[str, Any]]] = None
    how_it_works: Optional[List[Dict[str, Any]]] = None
    supported_formats: Optional[List[Dict[str, Any]]] = None
    security_points: Optional[List[Dict[str, Any]]] = None
    pricing_note: Optional[Dict[str, Any]] = None
    faqs: Optional[List[Dict[str, Any]]] = None
    contact: Optional[Dict[str, Any]] = None
    footer: Optional[Dict[str, Any]] = None


class WebsitePartnersUpdateReq(_StrictModel):
    partners: List[Dict[str, Any]]


class WebsiteAssetUploadReq(_StrictModel):
    asset_id: str
    data_url: str
    alt: Optional[str] = ""
    label: Optional[str] = ""
    kind: Optional[str] = "screenshot"


class InquiryStatusUpdateReq(_StrictModel):
    status: str


public_router = APIRouter(prefix="/api/public", tags=["public_site"])
admin_router = APIRouter(prefix="/api/platform/website", tags=["platform_website"])


def _require_platform_super_admin(request: Request) -> Dict[str, Any]:
    from platform_api import _platform_guard

    return _platform_guard(request)


@public_router.get("/website")
def get_public_website(request: Request, response: Response):
    payload = build_public_website_payload(request)
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    etag = f'"{hashlib.sha256(raw).hexdigest()[:24]}"'
    inm = (request.headers.get("if-none-match") or "").strip()
    hdrs = {
        "ETag": etag,
        "Cache-Control": "public, max-age=300",
        "Vary": "Host",
    }
    if inm and inm == etag:
        return Response(status_code=304, headers=hdrs)
    for k, v in hdrs.items():
        response.headers[k] = v
    return payload


@public_router.get("/platform-asset/{kind}")
def get_public_platform_asset(kind: str, request: Request):
    got = get_platform_brand_asset_binary(kind)
    if not got:
        raise HTTPException(404, "Platform asset not found.")
    raw, mime, etag = got
    hdrs = {
        "ETag": etag,
        "Cache-Control": "public, max-age=86400",
        "X-Content-Type-Options": "nosniff",
    }
    if (request.headers.get("if-none-match") or "").strip() == etag:
        return Response(status_code=304, headers=hdrs)
    return Response(content=raw, media_type=mime, headers=hdrs)


@public_router.get("/site-assets/{asset_id}")
def get_public_site_asset(asset_id: str, request: Request):
    got = get_asset_binary(asset_id)
    if not got:
        raise HTTPException(404, "Asset not found.")
    raw, mime, etag = got
    hdrs = {
        "ETag": etag,
        "Cache-Control": "public, max-age=86400",
        "X-Content-Type-Options": "nosniff",
    }
    if (request.headers.get("if-none-match") or "").strip() == etag:
        return Response(status_code=304, headers=hdrs)
    return Response(content=raw, media_type=mime, headers=hdrs)


@public_router.post("/contact-sales", status_code=201)
async def submit_contact_sales(req: ContactSalesReq, request: Request):
    if (req.website or "").strip():
        return {"ok": True, "message": "Thank you! Our team will reach out shortly."}
    from main import client_ip

    req_ip = client_ip(request)
    if not _check_contact_rate_limit(req_ip):
        raise HTTPException(429, "Too many inquiries submitted. Please try again later.")
    if is_turnstile_active():
        ok_ts, _reason = await verify_turnstile_token(
            req.turnstile_token or "",
            remote_ip=req_ip,
            expected_hostname=strip_port(request.headers.get("host", "")),
        )
        if not ok_ts:
            raise HTTPException(403, "Human verification failed. Please retry and submit again.")
    try:
        name = _clean_text(req.name, 100, allow_empty=False, field="Name")
        institution = _clean_text(req.institution, 150, allow_empty=False, field="Institution")
        email = _clean_text(req.email, 140, allow_empty=False, field="Email").lower()
        if not EMAIL_RE.match(email):
            raise ValueError("Please enter a valid email address.")
        phone = _clean_text(req.phone, 40)
        role = _clean_text(req.role, 80)
        student_count = _clean_text(req.student_count, 40)
        message = _clean_multiline(req.message, 2000, allow_empty=False, field="Message")
    except ValueError as exc:
        raise HTTPException(400, str(exc))

    entry = {
        "id": f"inq-{uuid.uuid4().hex[:12]}",
        "name": name,
        "institution": institution,
        "email": email,
        "phone": phone,
        "role": role,
        "student_count": student_count,
        "message": message,
        "status": "NEW",
        "created_at": utcnow(),
        "updated_at": utcnow(),
    }
    _record_inquiry(entry)
    emailed = _send_inquiry_email_best_effort(entry)
    return {
        "ok": True,
        "id": entry["id"],
        "email_sent": emailed,
        "message": "Thank you! Your inquiry has been received and our team will reply soon.",
    }


@admin_router.get("")
def admin_get_website(request: Request, user=Depends(_require_platform_super_admin)):
    return {
        "config": get_site_config(),
        "partners": get_partners(),
        "assets": list_asset_metadata(),
        "inquiries_count": len(get_inquiries()),
        "new_inquiries_count": sum(1 for x in get_inquiries() if str(x.get("status") or "").upper() == "NEW"),
        "preview_url": f"{('https' if config.FORCE_HTTPS or request.url.scheme == 'https' else 'http')}://{config.BASE_DOMAIN}" if config.BASE_DOMAIN else "/",
        "smtp_configured": bool(config.SMTP_HOST and config.SALES_INQUIRY_TO_EMAIL),
    }


@admin_router.put("")
def admin_update_website(req: WebsiteConfigUpdateReq, user=Depends(_require_platform_super_admin)):
    try:
        saved = validate_and_save_site_config(req.model_dump(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    from exam_service import service

    service.audit(
        user["email"],
        "SUPER_ADMIN",
        "PUBLIC_WEBSITE_UPDATED",
        "",
        PUBLIC_CONFIG_KEY,
        {"published": saved.get("published")},
    )
    return {"config": saved}


@admin_router.get("/partners")
def admin_get_partners(user=Depends(_require_platform_super_admin)):
    return {"partners": get_partners()}


@admin_router.put("/partners")
def admin_update_partners(req: WebsitePartnersUpdateReq, user=Depends(_require_platform_super_admin)):
    try:
        saved = validate_and_save_partners(req.partners)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    from exam_service import service

    service.audit(
        user["email"],
        "SUPER_ADMIN",
        "PUBLIC_PARTNERS_UPDATED",
        "",
        PUBLIC_PARTNERS_KEY,
        {"count": len(saved)},
    )
    return {"partners": saved}


@admin_router.get("/assets")
def admin_list_assets(user=Depends(_require_platform_super_admin)):
    return {"assets": list_asset_metadata()}


@admin_router.post("/assets", status_code=201)
def admin_upload_asset(req: WebsiteAssetUploadReq, user=Depends(_require_platform_super_admin)):
    try:
        saved = save_asset(
            req.asset_id,
            req.data_url,
            alt=req.alt or "",
            label=req.label or "",
            kind=req.kind or "screenshot",
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    from exam_service import service

    service.audit(
        user["email"],
        "SUPER_ADMIN",
        "PUBLIC_ASSET_UPLOADED",
        "",
        saved["id"],
        {"bytes": saved["bytes"], "mime": saved["mime"], "kind": saved["kind"]},
    )
    return {"asset": saved}


@admin_router.delete("/assets/{asset_id}")
def admin_delete_asset(asset_id: str, user=Depends(_require_platform_super_admin)):
    try:
        ok = delete_asset(asset_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    if not ok:
        raise HTTPException(404, "Asset not found.")
    from exam_service import service

    service.audit(user["email"], "SUPER_ADMIN", "PUBLIC_ASSET_DELETED", "", asset_id, {})
    return {"ok": True}


@admin_router.get("/inquiries")
def admin_list_inquiries(user=Depends(_require_platform_super_admin)):
    return {"inquiries": get_inquiries()}


@admin_router.patch("/inquiries/{inquiry_id}")
def admin_update_inquiry(
    inquiry_id: str, req: InquiryStatusUpdateReq, user=Depends(_require_platform_super_admin)
):
    try:
        updated = update_inquiry_status(inquiry_id, req.status)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    if not updated:
        raise HTTPException(404, "Inquiry not found.")
    from exam_service import service

    service.audit(
        user["email"],
        "SUPER_ADMIN",
        "PUBLIC_INQUIRY_UPDATED",
        "",
        inquiry_id,
        {"status": updated["status"]},
    )
    return {"inquiry": updated}


@admin_router.delete("/inquiries/{inquiry_id}")
def admin_delete_inquiry(inquiry_id: str, user=Depends(_require_platform_super_admin)):
    if not delete_inquiry(inquiry_id):
        raise HTTPException(404, "Inquiry not found.")
    from exam_service import service

    service.audit(user["email"], "SUPER_ADMIN", "PUBLIC_INQUIRY_DELETED", "", inquiry_id, {})
    return {"ok": True}


@admin_router.post("/reset-defaults")
def admin_reset_defaults(user=Depends(_require_platform_super_admin)):
    out = reset_public_site_defaults()
    from exam_service import service

    service.audit(user["email"], "SUPER_ADMIN", "PUBLIC_WEBSITE_RESET", "", PUBLIC_CONFIG_KEY, {})
    return out
