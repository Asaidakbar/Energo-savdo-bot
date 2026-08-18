#!/usr/bin/env python3
"""Telegram bot — Excel hisobotlarni yuborish."""

from __future__ import annotations

import sys
import traceback
from pathlib import Path

_ROOT = Path(__file__).resolve().parent
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from dotenv import load_dotenv

from app.telegram_bot import main

if __name__ == "__main__":
    load_dotenv(_ROOT / ".env")
    try:
        raise SystemExit(main())
    except Exception:
        traceback.print_exc()
        print("\nXATO: bot ishga tushmadi. Yuqoridagi xabarni o‘qing.", flush=True)
        raise SystemExit(1)
