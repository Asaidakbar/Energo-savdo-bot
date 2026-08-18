#!/usr/bin/env python3
"""Map filter label to input DOM relationship."""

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
    open_grid_filter_modal,
    select_district,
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
    open_grid_filter_modal(page)
    time.sleep(0.5)

    info = page.evaluate(
        """(labelText) => {
            const pane = [...document.querySelectorAll('.cdk-overlay-pane')]
                .find(p => (p.innerText || '').includes('Фильтр'));
            if (!pane) return {error: 'no pane'};
            const labels = [...pane.querySelectorAll('mat-label, label, .mdc-floating-label, .mat-mdc-floating-label')];
            const hits = labels.filter(l => (l.innerText || '').trim() === labelText);
            return hits.map((lab, i) => {
                const field = lab.closest('mat-form-field');
                const mdc = lab.closest('.mat-mdc-form-field');
                const parent = lab.parentElement;
                const input = pane.querySelectorAll('input:not([type=hidden])');
                return {
                    i,
                    tag: lab.tagName,
                    className: lab.className,
                    hasMatFormFieldAncestor: !!field,
                    hasMdcAncestor: !!mdc,
                    parentTag: parent?.tagName,
                    parentClass: parent?.className?.slice?.(0, 80),
                    siblingInput: parent?.querySelector?.('input') ? true : false,
                    fieldInput: field?.querySelector('input') ? true : false,
                    mdcInput: mdc?.querySelector('input') ? true : false,
                };
            });
        }""",
        LABEL,
    )

    # Try input index approach: labels order matches inputs order
    mapping = page.evaluate(
        """() => {
            const pane = [...document.querySelectorAll('.cdk-overlay-pane')]
                .find(p => (p.innerText || '').includes('Фильтр'));
            const labels = [...pane.querySelectorAll('mat-label')]
                .map(l => (l.innerText || '').trim()).filter(Boolean);
            const inputs = [...pane.querySelectorAll('input:not([type=hidden])')];
            return {labels: labels.slice(0, 20), inputCount: inputs.length};
        }"""
    )

    out = {"label_info": info, "mapping": mapping}
    path = _ROOT / "data" / "filter_label_map.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {path}")
    pw.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
