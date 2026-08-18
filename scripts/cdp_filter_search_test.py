#!/usr/bin/env python3
"""Test filter modal search on HET billing."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from dotenv import load_dotenv

from app.billing.navigation import (
    HOUSEHOLD_MENU_PATH,
    HOUSEHOLD_METER_URL,
    HOUSEHOLD_REVOLVING_URL,
    LEGAL_MENU_PATH,
    LEGAL_REVOLVING_URL,
    goto_billing_page,
    read_visible_grid_rows,
    select_district,
    wait_for_ag_grid,
)
from app.browser.cdp import ChromeCDP, DEFAULT_CDP_PORT
from playwright.sync_api import sync_playwright


def fill_and_apply(page, label: str, value: str) -> dict:
    page.locator('button:has(mat-icon:text-is("filter_list"))').last.click(timeout=10_000)
    time.sleep(0.8)
    modal = page.locator(".cdk-overlay-pane").filter(has_text="Фильтр").last
    field = modal.locator("mat-form-field").filter(has_text=label).first
    inp = field.locator("input:not([type=hidden])").first
    inp.click()
    inp.fill("")
    inp.fill(value)
    modal.get_by_role("button", name="Применить").click()
    time.sleep(1.5)
    wait_for_ag_grid(page)
    rows = read_visible_grid_rows(page, max_rows=3)
    return {"label": label, "value": value, "rows": rows, "row_count": len(rows)}


def probe_meter_page(page, url, fragment, menu):
    goto_billing_page(page, url, url_fragment=fragment, menu_path=menu)
    select_district(page, "26264")
    wait_for_ag_grid(page)
    page.locator('button:has(mat-icon:text-is("filter_list"))').last.click(timeout=10_000)
    time.sleep(0.8)
    text = page.evaluate(
        """() => {
            const pane = [...document.querySelectorAll('.cdk-overlay-pane')]
                .find(p => (p.innerText || '').includes('Фильтр'));
            return pane ? pane.innerText : null;
        }"""
    )
    page.keyboard.press("Escape")
    return text


def main() -> int:
    load_dotenv(_ROOT / ".env")
    port = int(__import__("os").environ.get("CDP_PORT", DEFAULT_CDP_PORT))
    launcher = ChromeCDP(port=port)
    launcher.wait_until_ready(timeout=3)
    pw = sync_playwright().start()
    page = pw.chromium.connect_over_cdp(launcher.cdp_url).contexts[0].pages[-1]

    out: dict = {}

    goto_billing_page(
        page,
        LEGAL_REVOLVING_URL,
        url_fragment="legal-consumer-invoices",
        menu_path=LEGAL_MENU_PATH,
    )
    select_district(page, "26264")
    out["legal_consumer_code"] = fill_and_apply(page, "Код потребителя", "100010")

    goto_billing_page(
        page,
        HOUSEHOLD_REVOLVING_URL,
        url_fragment="settlements-negotiable-card",
        menu_path=HOUSEHOLD_MENU_PATH,
    )
    select_district(page, "26264")
    out["household_account"] = fill_and_apply(page, "Лицевой счет", "0143001")

    out["household_meter_page_filter"] = probe_meter_page(
        page,
        HOUSEHOLD_METER_URL,
        "household-meter-reading",
        HOUSEHOLD_MENU_PATH,
    )

    pw.stop()
    path = _ROOT / "data" / "filter_search_test.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
