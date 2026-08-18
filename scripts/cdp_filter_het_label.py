#!/usr/bin/env python3
"""Find input near het-label."""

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
            const hetLabels = [...pane.querySelectorAll('het-label')];
            const results = [];
            for (const hl of hetLabels) {
                const text = (hl.innerText || '').trim();
                if (!text.includes(labelText)) continue;
                let node = hl;
                let input = null;
                for (let depth = 0; depth < 6 && node && node !== pane; depth++) {
                    const parent = node.parentElement;
                    if (!parent) break;
                    const inputs = [...parent.querySelectorAll('input:not([type=hidden])')]
                        .filter(i => !hl.contains(i));
                    if (inputs.length === 1) { input = inputs[0]; break; }
                    if (inputs.length > 1) {
                        // pick closest following input in DOM order
                        const all = [...parent.querySelectorAll('input:not([type=hidden])')];
                        const hlIndex = all.findIndex(() => false);
                        input = all.find((inp, idx) => {
                            return (hl.compareDocumentPosition(inp) & Node.DOCUMENT_POSITION_FOLLOWING);
                        }) || inputs[0];
                        break;
                    }
                    node = parent;
                }
                results.push({
                    text,
                    foundInput: !!input,
                    inputValue: input ? input.value : null,
                    rowHtml: hl.parentElement?.outerHTML?.slice(0, 300) || null,
                });
            }
            return results;
        }""",
        LABEL,
    )

    path = _ROOT / "data" / "filter_het_label.json"
    path.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {path}")
    pw.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
