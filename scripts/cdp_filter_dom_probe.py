#!/usr/bin/env python3
"""Inspect filter modal DOM structure."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
sys.path.insert(0, str(_SRC))

from dotenv import load_dotenv
from playwright.sync_api import sync_playwright

from app.billing.navigation import (
    LEGAL_MENU_PATH,
    LEGAL_REVOLVING_URL,
    goto_billing_page,
    select_district,
    wait_for_ag_grid,
)
from app.browser.cdp import ChromeCDP, DEFAULT_CDP_PORT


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
    wait_for_ag_grid(page)
    page.locator('button:has(mat-icon:text-is("filter_list"))').last.click()
    time.sleep(1)

    structure = page.evaluate(
        """() => {
            const pane = [...document.querySelectorAll('.cdk-overlay-pane, mat-dialog-container')]
                .find(p => (p.innerText || '').includes('Фильтр'));
            if (!pane) return {error: 'no pane'};
            const inputs = [...pane.querySelectorAll('input:not([type=hidden])')];
            return inputs.slice(0, 15).map((input, idx) => {
                const field = input.closest('mat-form-field, .mat-mdc-form-field, .field, .form-field');
                const parent = input.parentElement;
                return {
                    idx,
                    value: input.value,
                    name: input.getAttribute('name'),
                    formcontrolname: input.getAttribute('formcontrolname'),
                    placeholder: input.getAttribute('placeholder'),
                    fieldText: field ? (field.innerText || '').replace(/\\s+/g, ' ').trim().slice(0, 120) : null,
                    parentText: parent ? (parent.innerText || '').slice(0, 80) : null,
                    prevSibling: input.previousElementSibling
                        ? (input.previousElementSibling.innerText || '').slice(0, 80) : null,
                };
            });
        }"""
    )

    labels = page.evaluate(
        """() => {
            const pane = [...document.querySelectorAll('.cdk-overlay-pane')]
                .find(p => (p.innerText || '').includes('Фильтр'));
            if (!pane) return [];
            return [...pane.querySelectorAll('label, mat-label, .mat-mdc-floating-label, .field-label, span')]
                .map(el => (el.innerText || el.textContent || '').trim())
                .filter(t => t && t.length < 80)
                .slice(0, 40);
        }"""
    )

    pw.stop()
    out = {"inputs": structure, "labels": labels}
    path = _ROOT / "data" / "filter_dom.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
