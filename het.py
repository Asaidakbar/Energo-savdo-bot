#!/usr/bin/env python3
"""HET billing pipeline — one command: Chrome → login → export → Обобщение.xlsx."""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from dotenv import load_dotenv

from app.pipeline import main

if __name__ == "__main__":
    load_dotenv(_ROOT / ".env")
    raise SystemExit(main())
