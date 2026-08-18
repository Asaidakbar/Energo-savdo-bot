#!/usr/bin/env python3
"""Search HET consumers by contract, personal account, or meter number."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from dotenv import load_dotenv

from app.billing.consumer_search import ConsumerKind, SearchField, search_consumer


def main(argv: list[str] | None = None) -> int:
    load_dotenv(_ROOT / ".env")
    parser = argparse.ArgumentParser(description="Search HET billing consumers via CDP")
    parser.add_argument("query", help="Contract / лицевой счет / meter / consumer code")
    parser.add_argument("--legal", action="store_true", help="Only legal consumers")
    parser.add_argument("--household", action="store_true", help="Only household consumers")
    parser.add_argument("--district", type=str, default="", help="District code e.g. 26264")
    parser.add_argument(
        "--field",
        choices=["contract", "consumer_code", "personal_account", "meter"],
        default="",
    )
    args = parser.parse_args(argv)

    kind = None
    if args.legal:
        kind = ConsumerKind.LEGAL
    elif args.household:
        kind = ConsumerKind.HOUSEHOLD

    field = SearchField(args.field) if args.field else None
    district = args.district.strip() or None

    print(f"Поиск: {args.query!r} …")
    hits = search_consumer(
        args.query,
        kind=kind,
        field=field,
        district_code=district,
    )
    if not hits:
        print("Ничего не найдено.")
        return 1

    for index, hit in enumerate(hits, start=1):
        print(f"\n--- Результат {index} ---")
        print(hit.format_message().replace("<b>", "").replace("</b>", "").replace("<code>", "").replace("</code>", ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
