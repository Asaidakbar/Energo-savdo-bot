"""Launch Google Chrome with remote debugging (CDP) enabled."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_CDP_PORT = 9222
DEFAULT_PROFILE_DIR = Path(".chrome-profile")
DEFAULT_START_URL = "about:blank"


def find_chrome_executable() -> Path:
    """Resolve Chrome executable path for the current OS."""
    env_path = os.environ.get("CHROME_PATH")
    if env_path:
        path = Path(env_path)
        if path.is_file():
            return path
        msg = f"CHROME_PATH points to missing file: {env_path}"
        raise FileNotFoundError(msg)

    candidates: list[Path] = []

    if sys.platform == "win32":
        for env_name in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            base = os.environ.get(env_name)
            if not base:
                continue
            candidates.append(Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe")
    elif sys.platform == "darwin":
        candidates.append(
            Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
        )
    else:
        for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
            found = shutil.which(name)
            if found:
                candidates.append(Path(found))

    for candidate in candidates:
        if candidate.is_file():
            return candidate

    msg = (
        "Chrome executable not found. Install Google Chrome or set CHROME_PATH "
        "to the full path of chrome.exe."
    )
    raise FileNotFoundError(msg)


def _fetch_json(url: str, timeout: float = 2.0) -> Any:
    """Fetch JSON from CDP HTTP endpoint, bypassing system HTTP proxy."""
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request, timeout=timeout) as response:
        return json.loads(response.read().decode())


@dataclass
class ChromeCDP:
    """Manage a Chrome instance exposed over CDP."""

    port: int = DEFAULT_CDP_PORT
    profile_dir: Path = field(default_factory=lambda: DEFAULT_PROFILE_DIR.resolve())
    start_url: str = DEFAULT_START_URL
    headless: bool = False
    extra_args: list[str] = field(default_factory=list)
    chrome_path: Path | None = None

    _process: subprocess.Popen[str] | None = field(default=None, init=False, repr=False)

    @property
    def cdp_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @property
    def is_running(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def build_command(self) -> list[str]:
        chrome = self.chrome_path or find_chrome_executable()
        self.profile_dir.mkdir(parents=True, exist_ok=True)

        command = [
            str(chrome),
            f"--remote-debugging-port={self.port}",
            "--remote-debugging-address=127.0.0.1",
            f"--user-data-dir={self.profile_dir}",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-sync",
            "--disable-background-networking",
            self.start_url,
        ]

        if self.headless:
            command.insert(1, "--headless=new")

        command.extend(self.extra_args)
        return command

    def wait_until_ready(self, timeout: float = 30.0) -> dict[str, Any]:
        """Block until CDP HTTP endpoint responds."""
        deadline = time.monotonic() + timeout
        last_error: Exception | None = None

        while time.monotonic() < deadline:
            if self._process and self._process.poll() is not None:
                msg = f"Chrome exited with code {self._process.returncode}"
                raise RuntimeError(msg)

            try:
                version_info = _fetch_json(f"{self.cdp_url}/json/version")
                if isinstance(version_info, dict):
                    return version_info
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                last_error = exc
                time.sleep(0.25)

        msg = f"CDP endpoint not ready on {self.cdp_url} within {timeout}s"
        if last_error:
            msg = f"{msg}: {last_error}"
        raise TimeoutError(msg)

    def start(self, wait: bool = True) -> dict[str, Any] | None:
        """Launch Chrome and optionally wait for CDP readiness."""
        if self.is_running:
            return self.wait_until_ready() if wait else None

        creationflags = 0
        if sys.platform == "win32":
            creationflags = subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]

        self._process = subprocess.Popen(
            self.build_command(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
        )

        if wait:
            return self.wait_until_ready()
        return None

    def stop(self) -> None:
        """Terminate the Chrome process."""
        if not self._process:
            return

        if self._process.poll() is None:
            self._process.terminate()
            try:
                self._process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._process.kill()
                self._process.wait(timeout=5)

        self._process = None

    def list_targets(self) -> list[dict[str, Any]]:
        """Return open CDP targets (tabs, extensions, etc.)."""
        targets = _fetch_json(f"{self.cdp_url}/json/list")
        if isinstance(targets, list):
            return targets
        return []

    def connect_playwright(self) -> Any:
        """Connect Playwright to the running Chrome instance over CDP."""
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            msg = "Install playwright: pip install playwright"
            raise ImportError(msg) from exc

        if not self.is_running:
            self.start()

        playwright = sync_playwright().start()
        browser = playwright.chromium.connect_over_cdp(self.cdp_url)
        return browser, playwright


def launch_chrome(
    *,
    port: int = DEFAULT_CDP_PORT,
    url: str = DEFAULT_START_URL,
    profile_dir: Path | str | None = None,
    headless: bool = False,
    wait: bool = True,
) -> ChromeCDP:
    """Convenience helper: start Chrome with CDP and return the manager."""
    resolved_profile = (
        Path(profile_dir).resolve()
        if profile_dir is not None
        else DEFAULT_PROFILE_DIR.resolve()
    )
    launcher = ChromeCDP(
        port=port,
        profile_dir=resolved_profile,
        start_url=url,
        headless=headless,
    )
    launcher.start(wait=wait)
    return launcher


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Launch Google Chrome with Chrome DevTools Protocol (CDP) enabled.",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("CDP_PORT", DEFAULT_CDP_PORT)),
        help=f"Remote debugging port (default: {DEFAULT_CDP_PORT})",
    )
    parser.add_argument(
        "--url",
        default=os.environ.get("CDP_START_URL", DEFAULT_START_URL),
        help="Initial URL to open",
    )
    parser.add_argument(
        "--profile-dir",
        type=Path,
        default=Path(os.environ.get("CDP_PROFILE_DIR", DEFAULT_PROFILE_DIR)),
        help="Chrome user data directory",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Run Chrome in headless mode",
    )
    parser.add_argument(
        "--keep-alive",
        action="store_true",
        help="Keep script running until Ctrl+C",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    args = _build_parser().parse_args(argv)

    launcher = ChromeCDP(
        port=args.port,
        profile_dir=args.profile_dir.resolve(),
        start_url=args.url,
        headless=args.headless,
    )

    print("Starting Chrome with CDP...")
    print(f"  Chrome: {find_chrome_executable()}")
    print(f"  Profile: {launcher.profile_dir}")
    print(f"  Command: {' '.join(launcher.build_command())}")

    version_info = launcher.start()
    ws_url = version_info.get("webSocketDebuggerUrl", "n/a") if version_info else "n/a"

    print()
    print("Chrome is ready.")
    print(f"  CDP HTTP:  {launcher.cdp_url}")
    print(f"  CDP WS:    {ws_url}")
    print(f"  Browser:   {version_info.get('Browser', 'n/a') if version_info else 'n/a'}")
    print()
    print("Connect examples:")
    print(f'  Playwright: chromium.connect_over_cdp("{launcher.cdp_url}")')
    print(f"  DevTools:   open chrome://inspect in another Chrome window")
    print(f"  Targets:    {launcher.cdp_url}/json/list")
    print()

    if args.keep_alive:
        print("Press Ctrl+C to stop Chrome...")
        try:
            while launcher.is_running:
                time.sleep(1)
        except KeyboardInterrupt:
            print("\nStopping Chrome...")
        finally:
            launcher.stop()
    else:
        print("Chrome keeps running in background. Close the browser window manually.")
        print("Re-run with --keep-alive to auto-stop on Ctrl+C.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
