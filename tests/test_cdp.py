"""Tests for Chrome CDP launcher (no browser required)."""

from pathlib import Path
from unittest.mock import patch

import pytest

from app.browser.cdp import ChromeCDP, find_chrome_executable


def test_build_command_contains_cdp_flags(tmp_path: Path) -> None:
    launcher = ChromeCDP(
        port=9333,
        profile_dir=tmp_path / "profile",
        start_url="https://example.com",
        chrome_path=Path("C:/Chrome/chrome.exe"),
    )

    command = launcher.build_command()

    assert command[0].replace("\\", "/") == "C:/Chrome/chrome.exe"
    assert "--remote-debugging-port=9333" in command
    assert f"--user-data-dir={launcher.profile_dir}" in command
    assert "https://example.com" in command


def test_build_command_headless(tmp_path: Path) -> None:
    launcher = ChromeCDP(
        profile_dir=tmp_path / "profile",
        headless=True,
        chrome_path=Path("C:/Chrome/chrome.exe"),
    )

    assert "--headless=new" in launcher.build_command()


def test_find_chrome_from_env(tmp_path: Path) -> None:
    chrome = tmp_path / "chrome.exe"
    chrome.write_text("", encoding="utf-8")

    with patch.dict("os.environ", {"CHROME_PATH": str(chrome)}, clear=False):
        assert find_chrome_executable() == chrome


def test_find_chrome_missing_env_raises() -> None:
    with (
        patch.dict("os.environ", {"CHROME_PATH": "C:/missing/chrome.exe"}, clear=False),
        pytest.raises(FileNotFoundError),
    ):
        find_chrome_executable()
