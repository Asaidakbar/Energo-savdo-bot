#!/usr/bin/env python3
"""Dump grid rows after legal filter."""

from __future__ import annotations

import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
sys.path.insert(0, str(_SRC))

from dotenv import load_dotenv
from playwright.sync_api import sync_playwright

from app.billing.navigation import (
    LEGAL_MENU_PATH,
    LEGAL_REVOLVING_URL,
    apply_filter_modal,
    close_filter_modal,
    filter_grid_modal,
    goto_billing_page,
    open_grid_filter_modal,
    read_visible_grid_rows,
    select_district,
    set_filter_modal_field,
    wait_for_ag_grid,
)
from app.browser.cdp import ChromeCDP, DEFAULT_CDP_PORT

LABEL = "\u041a\u043e\u0434 \u043f\u043e\u0442\u0440\u0435\u0431\u0438\u0442\u0435\u043b\u044f"


def main() -> int:
    load_dotenv(_ROOT / ".env")
    launcher = ChromeCDP(port=DEFAULT_CDP_PORT)
    launcher.wait_until_ready(timeout=3)
    pw = sync_playwright().start()
    page = pw.chromium.connect_over_cdp(launcher.cdp_url).contexts[0].pages[-1]
    goto_billing_page(
        page,
        LEGAL_REVOLVING_URL,
        url_fragment="legal-consumer-invoices",
        menu_path=LEGAL_MENU_PATH,
    )
    select_district(page, "26264")
    filter_grid_modal(page, LABEL, "100010")
    rows = read_visible_grid_rows(page, max_rows=5)
    pw.stop()
    out = _ROOT / "data" / "legal_filter_rows.json"
    out.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"rows={len(rows)} wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
