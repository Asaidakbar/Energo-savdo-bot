#!/usr/bin/env python3
"""CDP probe: analyze HET consumer search pages (column ids, sample rows)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from dotenv import load_dotenv

from app.billing.consumer_search import ConsumerKind, probe_grid_columns
from app.browser.cdp import DEFAULT_CDP_PORT, ChromeCDP


def main() -> int:
    load_dotenv(_ROOT / ".env")
    port = int(__import__("os").environ.get("CDP_PORT", DEFAULT_CDP_PORT))

    launcher = ChromeCDP(port=port)
    try:
        info = launcher.wait_until_ready(timeout=3)
        print("CDP OK:", info.get("Browser", "n/a"))
        print("URL:", launcher.cdp_url)
    except TimeoutError:
        print("Chrome CDP не запущен. Сначала: python het.py или chrome_cdp")
        return 1

    district = sys.argv[1] if len(sys.argv) > 1 else "26264"
    print(f"\n=== Юридические (район {district}) ===")
    legal = probe_grid_columns(kind=ConsumerKind.LEGAL, district_code=district, port=port)
    print(json.dumps(legal, ensure_ascii=False, indent=2))

    print(f"\n=== Бытовые (район {district}) ===")
    household = probe_grid_columns(kind=ConsumerKind.HOUSEHOLD, district_code=district, port=port)
    print(json.dumps(household, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
