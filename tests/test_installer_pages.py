from pathlib import Path
import plistlib
import re
import xml.etree.ElementTree as ET


REPO_ROOT = Path(__file__).resolve().parents[1]
INSTALLER_ROOT = REPO_ROOT / "installer"
BUILD_MACOS_SH = REPO_ROOT / "scripts" / "build_macos_installer.sh"


def _check_balanced_rtf_braces(text: str) -> bool:
    depth = 0
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return False
        i += 1
    return depth == 0


def test_installer_xml_wxs_wxl_plist_well_formed():
    files = []
    for pattern in ("*.wxs", "*.wxl", "*.xml", "*.plist"):
        files.extend(INSTALLER_ROOT.rglob(pattern))
    assert len(files) >= 12
    for path in sorted(files):
        raw = path.read_bytes()
        if path.suffix == ".plist":
            parsed = plistlib.loads(raw)
            assert isinstance(parsed, (dict, list)), str(path)
        else:
            ET.fromstring(raw)


def test_windows_rtf_and_wxl_clean_and_truthful():
    student_rtf = (INSTALLER_ROOT / "windows" / "License.rtf").read_text(encoding="ascii")
    faculty_rtf = (INSTALLER_ROOT / "windows" / "FacultyLicense.rtf").read_text(encoding="ascii")
    assert _check_balanced_rtf_braces(student_rtf)
    assert _check_balanced_rtf_braces(faculty_rtf)

    assert "OFF by default" in student_rtf
    assert "300s" in student_rtf
    assert "ExamProctorService" in student_rtf
    assert "DPDP Rules 2025" in student_rtf
    assert "signed application binaries" not in student_rtf.lower()

    assert "Zero Workstation Lockdown" in faculty_rtf
    assert "NO privileged background daemon" in faculty_rtf
    assert "DPDP Rules 2025" in faculty_rtf

    for wxl_name in ("ExamProctorTheme.wxl", "FacultyExamProctorTheme.wxl"):
        text = (INSTALLER_ROOT / "windows" / wxl_name).read_text(encoding="utf-8")
        assert "Universal Ai University" not in text
        assert "ExamProctor" in text


def test_windows_upgrade_codes_and_macos_bundle_ids_preserved():
    student_wxs = (INSTALLER_ROOT / "windows" / "Product.wxs").read_text(encoding="utf-8")
    faculty_wxs = (INSTALLER_ROOT / "windows" / "FacultyProduct.wxs").read_text(encoding="utf-8")
    assert "B947E4D1-" in student_wxs.upper()
    assert "A73812F4-" in faculty_wxs.upper()

    dist_student = (INSTALLER_ROOT / "macos" / "distribution-student.xml").read_text(encoding="utf-8")
    dist_faculty = (INSTALLER_ROOT / "macos" / "distribution-faculty.xml").read_text(encoding="utf-8")
    assert "in.universalai.examproctor" in dist_student
    assert "in.universalai.examproctor.faculty" in dist_faculty
    assert "__VERSION__" in dist_student and "__ARCH__" in dist_student
    assert "__VERSION__" in dist_faculty and "__ARCH__" in dist_faculty


def test_macos_html_wizard_pages_offline_and_wired():
    res_dir = INSTALLER_ROOT / "macos" / "resources"
    expected = (
        "welcome-student.html",
        "license-student.html",
        "conclusion-student.html",
        "welcome-faculty.html",
        "license-faculty.html",
        "conclusion-faculty.html",
    )
    for name in expected:
        html = (res_dir / name).read_text(encoding="utf-8")
        assert "<!DOCTYPE html>" in html
        assert "http://" not in html and "https://" not in html
        assert "Universal Ai University" not in html
        assert "10.0.11.155" not in html
        assert "1.0.20" not in html

    stu_lic = (res_dir / "license-student.html").read_text(encoding="utf-8")
    fac_lic = (res_dir / "license-faculty.html").read_text(encoding="utf-8")
    assert "OFF by default" in stu_lic
    assert "com.examproctor.daemon" in stu_lic
    assert "300s" in stu_lic
    assert "DPDP Rules 2025" in stu_lic
    assert "Zero Workstation Lockdown" in fac_lic
    assert "NO privileged background daemon" in fac_lic
    assert "DPDP Rules 2025" in fac_lic

    sh = BUILD_MACOS_SH.read_text(encoding="utf-8")
    assert "--distribution" in sh
    assert "--resources" in sh
    assert "distribution-student.xml" in sh
    assert "distribution-faculty.xml" in sh


def test_no_stale_branding_or_hardcoded_ips_in_installer_ui():
    patterns = (
        re.compile(r"Universal\s+Ai\s+University", re.IGNORECASE),
        re.compile(r"10\.0\.11\.15[45]"),
        re.compile(r"1\.0\.20"),
    )
    targets = []
    for ext in ("*.wxl", "*.rtf", "*.html"):
        targets.extend(INSTALLER_ROOT.rglob(ext))
    for path in sorted(targets):
        text = path.read_text(encoding="utf-8", errors="ignore")
        for pat in patterns:
            assert not pat.search(text), f"{path.name} matched {pat.pattern}"
