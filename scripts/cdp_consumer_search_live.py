#!/usr/bin/env python3
"""Live CDP test for filter-modal consumer search."""

from __future__ import annotations

import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from dotenv import load_dotenv

from app.billing.consumer_search import ConsumerKind, SearchField, search_consumer
from app.browser.cdp import ChromeCDP, DEFAULT_CDP_PORT


def main() -> int:
    load_dotenv(_ROOT / ".env")
    port = int(__import__("os").environ.get("CDP_PORT", DEFAULT_CDP_PORT))
    try:
        ChromeCDP(port=port).wait_until_ready(timeout=3)
    except TimeoutError:
        print("Chrome CDP not running")
        return 1

    results = {}
    for label, query, kind, field in [
        ("legal_code", "100010", ConsumerKind.LEGAL, SearchField.CONSUMER_CODE),
        ("household_ls", "0143001", ConsumerKind.HOUSEHOLD, SearchField.PERSONAL_ACCOUNT),
    ]:
        hits = search_consumer(query, kind=kind, field=field, district_code="26264", port=port)
        results[label] = [
            {
                "district": h.district.code,
                "field": h.field.value,
                "title": h.title,
                "row": h.row,
            }
            for h in hits
        ]

    out = _ROOT / "data" / "consumer_search_live.json"
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {out}")
    for key, hits in results.items():
        print(key, "hits:", len(hits))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
