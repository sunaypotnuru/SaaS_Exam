def test_app_main_decode_logo_ssrf_blocks_disallowed_schemes_and_hosts():
    import sys
    sys.path.insert(0, r"C:\exam-portal\client_agent")
    import app_main

    assert app_main._decode_logo_bytes("http://uai.10.0.11.155.sslip.io", "file:///etc/passwd") is None
    assert app_main._decode_logo_bytes("http://uai.10.0.11.155.sslip.io", "http://evil.example.com/x.png") is None
    assert app_main._decode_logo_bytes("http://uai.10.0.11.155.sslip.io", "javascript:alert(1)") is None


def test_app_main_semver_no_downgrade_helpers():
    import sys
    sys.path.insert(0, r"C:\exam-portal\client_agent")
    import app_main

    if hasattr(app_main, "_parse_version"):
        assert app_main._parse_version("1.0.15") > app_main._parse_version("1.0.13")
        assert app_main._parse_version("1.0.19") > app_main._parse_version("1.0.15")
    if hasattr(app_main, "_is_newer_version"):
        assert app_main._is_newer_version("1.0.19", "1.0.15") is True
        assert app_main._is_newer_version("1.0.13", "1.0.15") is False
        assert app_main._is_newer_version("1.0.15", "1.0.15") is False


def test_app_main_arch_detection_normalized():
    import sys
    from unittest import mock
    sys.path.insert(0, r"C:\exam-portal\client_agent")
    import app_main

    if hasattr(app_main, "_machine_arch"):
        with mock.patch("platform.machine", return_value="arm64"):
            assert app_main._machine_arch() == "arm64"
        with mock.patch("platform.machine", return_value="aarch64"):
            assert app_main._machine_arch() == "arm64"
        with mock.patch("platform.machine", return_value="x86_64"):
            assert app_main._machine_arch() == "x86_64"
