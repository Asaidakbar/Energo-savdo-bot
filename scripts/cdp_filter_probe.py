#!/usr/bin/env python3
"""Probe HET billing filter modal structure via CDP."""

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
    HOUSEHOLD_REVOLVING_URL,
    LEGAL_MENU_PATH,
    LEGAL_REVOLVING_URL,
    close_overlays,
    goto_billing_page,
    select_district,
    wait_for_ag_grid,
)
from app.browser.cdp import ChromeCDP, DEFAULT_CDP_PORT
from playwright.sync_api import sync_playwright


def probe_filter(page, kind: str) -> dict:
    if kind == "legal":
        goto_billing_page(
            page,
            LEGAL_REVOLVING_URL,
            url_fragment="legal-consumer-invoices",
            menu_path=LEGAL_MENU_PATH,
        )
    else:
        goto_billing_page(
            page,
            HOUSEHOLD_REVOLVING_URL,
            url_fragment="settlements-negotiable-card",
            menu_path=HOUSEHOLD_MENU_PATH,
        )
    select_district(page, "26264")
    wait_for_ag_grid(page)

    buttons = page.evaluate(
        """() => [...document.querySelectorAll('button, mat-icon-button')].map(el => ({
            text: (el.innerText || '').trim().slice(0, 50),
            title: el.getAttribute('title') || '',
            aria: el.getAttribute('aria-label') || '',
            icon: (el.querySelector('mat-icon')?.innerText || '').trim()
        })).filter(b => b.text || b.title || b.icon || b.aria)"""
    )

    close_overlays(page)
    clicked = None
    selectors = [
        'button[title*="Фильтр"]',
        'button[aria-label*="Фильтр"]',
        'button:has(mat-icon:text-is("filter_list"))',
        'button:has(mat-icon:text-is("filter_alt"))',
        'button:has(mat-icon:text-is("tune"))',
    ]
    for sel in selectors:
        loc = page.locator(sel)
        if loc.count() > 0:
            try:
                loc.first.click(timeout=5000)
                clicked = sel
                break
            except Exception:
                pass

    if not clicked:
        icons = page.locator("mat-icon")
        for i in range(min(icons.count(), 40)):
            txt = icons.nth(i).inner_text().strip()
            if txt in ("filter_list", "filter_alt", "tune"):
                icons.nth(i).locator("xpath=ancestor::button[1]").click(timeout=3000)
                clicked = f"mat-icon:{txt}"
                break

    time.sleep(1.2)

    modal_text = page.evaluate(
        """() => {
            const panes = [...document.querySelectorAll('.cdk-overlay-pane, mat-dialog-container')];
            const pane = panes.find(p => (p.innerText || '').includes('Фильтр'));
            return pane ? (pane.innerText || '').trim() : null;
        }"""
    )

    fields = page.evaluate(
        """() => {
            const pane = [...document.querySelectorAll('.cdk-overlay-pane, mat-dialog-container')]
                .find(p => (p.innerText || '').includes('Фильтр'));
            if (!pane) return [];
            const out = [];
            for (const field of pane.querySelectorAll('mat-form-field, .mat-mdc-form-field')) {
                const label = (field.querySelector('mat-label, label')?.innerText || '').trim();
                const input = field.querySelector('input:not([type=hidden]), textarea');
                const select = field.querySelector('mat-select');
                out.push({
                    label,
                    hasInput: !!input,
                    hasSelect: !!select,
                    inputName: input?.getAttribute('name') || input?.getAttribute('formcontrolname') || null,
                });
            }
            return out;
        }"""
    )

    headers = page.evaluate(
        """() => [...document.querySelectorAll('.ag-header-cell[col-id]')].map(h => ({
            colId: h.getAttribute('col-id'),
            text: (h.innerText || '').trim().split('\\n')[0]
        }))"""
    )

    return {
        "kind": kind,
        "url": page.url,
        "clicked": clicked,
        "modal_opened": bool(modal_text),
        "modal_preview": (modal_text or "")[:800],
        "filter_fields": fields,
        "toolbar_buttons": buttons[:30],
        "grid_headers": headers,
    }


def main() -> int:
    load_dotenv(_ROOT / ".env")
    port = int(__import__("os").environ.get("CDP_PORT", DEFAULT_CDP_PORT))
    try:
        launcher = ChromeCDP(port=port)
        launcher.wait_until_ready(timeout=3)
    except TimeoutError:
        print("Chrome CDP not running")
        return 1

    pw = sync_playwright().start()
    browser = pw.chromium.connect_over_cdp(launcher.cdp_url)
    page = browser.contexts[0].pages[-1]
    results = []
    for kind in ("legal", "household"):
        results.append(probe_filter(page, kind))
    pw.stop()
    out_path = _ROOT / "data" / "filter_probe.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
