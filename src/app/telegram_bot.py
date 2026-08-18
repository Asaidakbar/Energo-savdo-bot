"""Telegram bot: send HET Excel reports and refresh from billing."""

from __future__ import annotations

import asyncio
import atexit
import json
import logging
import os
import shutil
import sys
import tempfile
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputFile,
    KeyboardButton,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    Update,
    User,
)
from telegram.constants import ParseMode
from telegram.error import BadRequest, Conflict, TimedOut
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)
from telegram.request import HTTPXRequest

from app.admin_access import (
    is_admin_revoked,
    is_super_admin,
    link_super_admin_by_phone,
    list_admin_users,
    list_bot_users,
    needs_super_admin_bootstrap,
    record_admin_login,
    record_bot_user,
    restore_admin,
    revoke_admin,
)
from app.billing.cancellation import CancelledError
from app.billing.districts import TASHKENT_DISTRICTS, District, get_district
from app.billing.paths import DEFAULT_EXPORT_ROOT
from app.browser.cdp import DEFAULT_CDP_PORT
from app.pipeline import run_pipeline

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
LATEST_POINTER = PROJECT_ROOT / "data" / "exports" / "debtors" / "latest.json"
ARCHIVE_ROOT = PROJECT_ROOT / "data" / "exports" / "debtors" / "by-district"
PASSWORD_STORE = PROJECT_ROOT / "data" / "bot_password.txt"
BOT_LOCK_FILE = PROJECT_ROOT / "data" / "het_bot.lock"
DEFAULT_PASSWORD = "1111"
MENU_VERSION = "v6"
ADMIN_USERS_PAGE_SIZE = 8

# Callback data keys
CB_SUMMARY = "file:summary"
CB_DASHBOARD = "file:dashboard"
CB_BOTH = "file:both"
CB_MENU = "menu:home"
CB_HELP = "menu:help"
CB_STATUS = "menu:status"
CB_DISTRICTS = "menu:districts"
CB_REFRESH = "action:refresh"
CB_CHANGE_PASSWORD = "action:change_password"
CB_SEARCH = "action:search"
CB_METER_SEARCH = "action:meter_search"
CB_STOP = "action:stop"
CB_ROLE_INSPECTOR = "role:inspector"
CB_ROLE_ADMIN = "role:admin"
CB_ROLE_SUPER = "role:super"
CB_ADMIN_USERS = "super:admins"
CB_ADMIN_USERS_PAGE_PREFIX = "super:admins_page:"
CB_BOT_USERS = "super:bot_users"
CB_BOT_USERS_PAGE_PREFIX = "super:bot_users_page:"
CB_ADMIN_REVOKE_PREFIX = "super:revoke:"
CB_ADMIN_RESTORE_PREFIX = "super:restore:"
CB_DISTRICT_PREFIX = "dist:"
CB_METER_DISTRICT_PREFIX = "meter_dist:"
CB_SEARCH_DISTRICT_PREFIX = "search_dist:"
CB_INSP_DISTRICT_PREFIX = "insp_dist:"
CB_INSP_PREFIX = "insp:"
CB_INSP_PAGE_PREFIX = "insp_page:"

# Auth flow states in user_data
AUTH_PENDING_ACTION = "pending_action"
AUTH_AWAITING_PASSWORD = "awaiting_password"
AUTH_OK = "authenticated"
AUTH_CHANGE_STEP = "change_password_step"  # None | "old" | "new"
SEARCH_MODE = "consumer_search_mode"
METER_MODE = "meter_search_mode"
METER_PICK_DISTRICT = "meter_pick_district"
SEARCH_PICK_DISTRICT = "search_pick_district"
SEARCH_DISTRICT_CODE = "search_district_code"
INSP_DISTRICT_CODE = "insp_district_code"
INSP_LIST = "insp_list"
INSP_PAGE = "insp_page"
OPERATION_ID = "operation_id"
ACTIVE_TASK = "active_task"
CANCEL_EVENT = "cancel_event"
INSP_PAGE_SIZE = 10

_refresh_lock = asyncio.Lock()


@dataclass(frozen=True, slots=True)
class RefreshInfo:
    code: int
    finished_at: datetime | None
    districts_ok: int
    districts_failed: int
    summary_updated: bool
    dashboard_updated: bool


@dataclass(frozen=True, slots=True)
class ReportFile:
    key: str
    title: str
    filename: str
    path: Path
    description: str
    emoji: str
    send_as: str


def get_bot_password() -> str:
    """Current bot password: file override, then .env, then default."""
    if PASSWORD_STORE.exists():
        value = PASSWORD_STORE.read_text(encoding="utf-8").strip()
        if value:
            return value
    return os.environ.get("TELEGRAM_BOT_PASSWORD", DEFAULT_PASSWORD).strip() or DEFAULT_PASSWORD


def set_bot_password(new_password: str) -> None:
    PASSWORD_STORE.parent.mkdir(parents=True, exist_ok=True)
    PASSWORD_STORE.write_text(new_password.strip(), encoding="utf-8")


def _load_latest_refresh() -> dict | None:
    if not LATEST_POINTER.exists():
        return None
    try:
        return json.loads(LATEST_POINTER.read_text(encoding="utf-8"))
    except Exception:
        logger.exception("Failed to read latest.json")
        return None


def _parse_refresh_datetime(info: dict | None) -> datetime | None:
    if not info:
        return None
    raw = info.get("finished_at")
    if not raw:
        return None
    try:
        return datetime.fromisoformat(str(raw))
    except ValueError:
        return None


def _effective_file_datetime(path: Path) -> datetime | None:
    """Best display time: billing refresh finished_at or file mtime."""
    refresh_dt = _parse_refresh_datetime(_load_latest_refresh())
    if path.exists():
        mtime = datetime.fromtimestamp(path.stat().st_mtime)
        if refresh_dt is not None:
            return max(refresh_dt, mtime)
        return mtime
    return refresh_dt


def _format_datetime(dt: datetime | None) -> str:
    if dt is None:
        return "—"
    return dt.strftime("%d.%m.%Y %H:%M")


def _align_workbook_timestamps(finished_at: datetime) -> None:
    """Set workbook mtimes to billing refresh completion time."""
    ts = finished_at.timestamp()
    for report in _reports().values():
        if report.path.exists():
            os.utime(report.path, (ts, ts))


def _reports() -> dict[str, ReportFile]:
    return {
        "summary": ReportFile(
            key="summary",
            title="Обобщение",
            filename="Обобщение.xlsx",
            path=PROJECT_ROOT / "Обобщение.xlsx",
            description="Operativ svodka + barcha tumanlar bo‘yicha batafsil ro‘yxat",
            emoji="📊",
            send_as="Obobshenie.xlsx",
        ),
        "dashboard": ReportFile(
            key="dashboard",
            title="Дашборд",
            filename="Дашборд.xlsx",
            path=PROJECT_ROOT / "Дашборд.xlsx",
            description="Grafiklar: ustunli, doiraviy va KPI ko‘rsatkichlar",
            emoji="📈",
            send_as="Dashboard.xlsx",
        ),
    }


def _effective_user_id(update: Update) -> int | None:
    user = update.effective_user
    return int(user.id) if user is not None else None


def _user_full_name(user: User | None) -> str:
    if user is None:
        return "Noma'lum"
    return (user.full_name or user.username or f"id:{user.id}").strip()


def _role_keyboard(user_id: int | None = None) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton("👷  Inspektor", callback_data=CB_ROLE_INSPECTOR)],
        [InlineKeyboardButton("🛠  Admin (hisobotlar)", callback_data=CB_ROLE_ADMIN)],
    ]
    if is_super_admin(user_id):
        rows.append(
            [
                InlineKeyboardButton(
                    "👑  Adminlarni boshqarish",
                    callback_data=CB_ROLE_SUPER,
                )
            ]
        )
    return InlineKeyboardMarkup(rows)


def _main_keyboard(user_id: int | None = None) -> InlineKeyboardMarkup:
    reports = _reports()
    rows: list[list[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(
                f"{reports['summary'].emoji}  Обобщение",
                callback_data=CB_SUMMARY,
            ),
            InlineKeyboardButton(
                f"{reports['dashboard'].emoji}  Дашборд",
                callback_data=CB_DASHBOARD,
            ),
        ],
        [
            InlineKeyboardButton("📦  Ikkalasi", callback_data=CB_BOTH),
            InlineKeyboardButton("🏙  Tumanlar", callback_data=CB_DISTRICTS),
        ],
        [
            InlineKeyboardButton("📟  Hisoblagich", callback_data=CB_METER_SEARCH),
            InlineKeyboardButton("🔍  Potrebitel", callback_data=CB_SEARCH),
        ],
        [
            InlineKeyboardButton("👷  Inspektor", callback_data=CB_ROLE_INSPECTOR),
        ],
    ]
    if is_super_admin(user_id):
        rows.append(
            [
                InlineKeyboardButton(
                    "🔄  Billingdan yangilash",
                    callback_data=CB_REFRESH,
                )
            ]
        )
    rows.extend(
        [
            [
                InlineKeyboardButton("ℹ️ Holat", callback_data=CB_STATUS),
                InlineKeyboardButton("❓ Yordam", callback_data=CB_HELP),
            ],
            [
                InlineKeyboardButton(
                    "🔑  Parolni o‘zgartirish",
                    callback_data=CB_CHANGE_PASSWORD,
                )
            ],
        ]
    )
    return InlineKeyboardMarkup(rows)


def _districts_keyboard() -> InlineKeyboardMarkup:
    return _district_picker_keyboard(CB_DISTRICT_PREFIX)


def _district_picker_keyboard(prefix: str) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    row: list[InlineKeyboardButton] = []
    for district in TASHKENT_DISTRICTS:
        short = district.name.replace(" TET", "")
        row.append(
            InlineKeyboardButton(
                short,
                callback_data=f"{prefix}{district.code}",
            )
        )
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([InlineKeyboardButton("⏹  Stop", callback_data=CB_STOP)])
    rows.append([InlineKeyboardButton("⬅️  Asosiy menyu", callback_data=CB_MENU)])
    return InlineKeyboardMarkup(rows)


def _district_short_name(code: str) -> str:
    district = get_district(code)
    if district is None:
        return code
    return district.name.replace(" TET", "")


def _back_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("⬅️  Asosiy menyu", callback_data=CB_MENU)]]
    )


def _active_keyboard() -> InlineKeyboardMarkup:
    """Keyboard during search, refresh, or other long-running flows."""
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("⏹  Stop", callback_data=CB_STOP)],
            [InlineKeyboardButton("⬅️  Asosiy menyu", callback_data=CB_MENU)],
        ]
    )


def _districts_back_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("🏙  Tumanlar ro‘yxati", callback_data=CB_DISTRICTS)],
            [InlineKeyboardButton("⬅️  Asosiy menyu", callback_data=CB_MENU)],
        ]
    )


def _role_welcome_text(user_id: int | None = None) -> str:
    lines = [
        "⚡️ <b>HET Energo-savdo bot</b>",
        "━━━━━━━━━━━━━━━━━━━━",
        "",
        "Rolni tanlang:",
        "• <b>Inspektor</b> — tuman → o‘zingiz → svet o‘chirish topshirig‘i",
        "• <b>Admin</b> — hisobotlar, qidiruv (parol bilan)",
    ]
    if is_super_admin(user_id):
        lines.append(
            "• <b>Adminlarni boshqarish</b> — adminlar va bot foydalanuvchilari"
        )
        lines.append("• <b>Billingdan yangilash</b> — faqat bosh admin")
    lines.extend(["", f"<i>Menyu {MENU_VERSION}</i>"])
    return "\n".join(lines)


def _wrong_text_message(user_id: int | None = None) -> str:
    return (
        "❌ <b>Noto‘g‘ri xabar yubordingiz!</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "Iltimos, faqat pastdagi <b>tugmalar</b>dan foydalaning.\n\n"
        + _role_welcome_text(user_id)
    )


def _admin_revoked_text() -> str:
    return (
        "⛔ <b>Admin huquqi olib tashlangan</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "Sizning <b>Admin (hisobotlar)</b> kirishingiz bloklangan.\n"
        "Hisobotlar va admin funksiyalaridan foydalana olmaysiz.\n\n"
        "Qayta ruxsat uchun bosh admin bilan bog‘laning."
    )


def _super_admin_contact_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        [
            [
                KeyboardButton(
                    "📱 Telefonni ulash (super admin)",
                    request_contact=True,
                )
            ]
        ],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


def _admin_users_list_text(*, page: int, total: int) -> str:
    max_page = max(0, (total - 1) // ADMIN_USERS_PAGE_SIZE) if total else 0
    page = max(0, min(page, max_page))
    return (
        "👑 <b>Admin foydalanuvchilar</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "Parol terib <b>Admin (hisobotlar)</b> dan foydalanganlar ro‘yxati.\n"
        "Huquqni olib tashlash yoki qayta berish mumkin.\n\n"
        f"Jami: <b>{total}</b>\n"
        f"Sahifa: <b>{page + 1}</b> / <b>{max_page + 1}</b>"
    )


def _admin_users_keyboard(page: int = 0) -> InlineKeyboardMarkup:
    users = list_admin_users()
    total = len(users)
    max_page = max(0, (total - 1) // ADMIN_USERS_PAGE_SIZE) if total else 0
    page = max(0, min(page, max_page))
    start = page * ADMIN_USERS_PAGE_SIZE
    chunk = users[start : start + ADMIN_USERS_PAGE_SIZE]

    rows: list[list[InlineKeyboardButton]] = []
    for user in chunk:
        status_mark = "🚫" if user.is_revoked else "✅"
        rows.append(
            [
                InlineKeyboardButton(
                    f"{status_mark} {user.display_name}"[:60],
                    callback_data=f"{CB_ADMIN_USERS_PAGE_PREFIX}{page}",
                )
            ]
        )
        action_row: list[InlineKeyboardButton] = []
        if user.is_revoked:
            action_row.append(
                InlineKeyboardButton(
                    "✅  Tiklash",
                    callback_data=f"{CB_ADMIN_RESTORE_PREFIX}{user.user_id}",
                )
            )
        else:
            action_row.append(
                InlineKeyboardButton(
                    "❌  Huquqni olish",
                    callback_data=f"{CB_ADMIN_REVOKE_PREFIX}{user.user_id}",
                )
            )
        rows.append(action_row)

    nav: list[InlineKeyboardButton] = []
    if page > 0:
        nav.append(
            InlineKeyboardButton(
                "⬅️ Oldingi sahifa",
                callback_data=f"{CB_ADMIN_USERS_PAGE_PREFIX}{page - 1}",
            )
        )
    if page < max_page:
        nav.append(
            InlineKeyboardButton(
                "➡️ Keyingi sahifaga o'tish",
                callback_data=f"{CB_ADMIN_USERS_PAGE_PREFIX}{page + 1}",
            )
        )
    if nav:
        rows.append(nav)

    rows.append(
        [InlineKeyboardButton("⬅️  Boshqaruv menyusi", callback_data=CB_ROLE_SUPER)]
    )
    rows.append([InlineKeyboardButton("🏠  Asosiy menyu", callback_data=CB_MENU)])
    return InlineKeyboardMarkup(rows)


def _super_hub_text() -> str:
    admin_count = len(list_admin_users())
    bot_count = len(list_bot_users(exclude_admin_users=True))
    return (
        "👑 <b>Boshqaruv paneli</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "Qaysi ro‘yxatni ko‘rmoqchisiz?\n\n"
        f"🛠 Admin (hisobotlar): <b>{admin_count}</b> ta\n"
        f"👥 Bot foydalanuvchilari: <b>{bot_count}</b> ta\n"
        "<i>(adminlardan tashqari)</i>"
    )


def _super_hub_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    "🛠  Admin foydalanuvchilar",
                    callback_data=CB_ADMIN_USERS,
                )
            ],
            [
                InlineKeyboardButton(
                    "👥  Bot foydalanuvchilari",
                    callback_data=CB_BOT_USERS,
                )
            ],
            [InlineKeyboardButton("⬅️  Asosiy menyu", callback_data=CB_MENU)],
        ]
    )


def _bot_users_list_text(*, page: int, total: int) -> str:
    max_page = max(0, (total - 1) // ADMIN_USERS_PAGE_SIZE) if total else 0
    page = max(0, min(page, max_page))
    return (
        "👥 <b>Bot foydalanuvchilari</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "Botdan foydalanganlar (Admin hisobotlaridan <b>tashqari</b>).\n\n"
        f"Jami: <b>{total}</b>\n"
        f"Sahifa: <b>{page + 1}</b> / <b>{max_page + 1}</b>"
    )


def _bot_users_keyboard(page: int = 0) -> InlineKeyboardMarkup:
    users = list_bot_users(exclude_admin_users=True)
    total = len(users)
    max_page = max(0, (total - 1) // ADMIN_USERS_PAGE_SIZE) if total else 0
    page = max(0, min(page, max_page))
    start = page * ADMIN_USERS_PAGE_SIZE
    chunk = users[start : start + ADMIN_USERS_PAGE_SIZE]

    rows: list[list[InlineKeyboardButton]] = []
    for user in chunk:
        rows.append(
            [
                InlineKeyboardButton(
                    f"👤 {user.display_name}"[:60],
                    callback_data=f"{CB_BOT_USERS_PAGE_PREFIX}{page}",
                )
            ]
        )

    nav: list[InlineKeyboardButton] = []
    if page > 0:
        nav.append(
            InlineKeyboardButton(
                "⬅️ Oldingi sahifa",
                callback_data=f"{CB_BOT_USERS_PAGE_PREFIX}{page - 1}",
            )
        )
    if page < max_page:
        nav.append(
            InlineKeyboardButton(
                "➡️ Keyingi sahifaga o'tish",
                callback_data=f"{CB_BOT_USERS_PAGE_PREFIX}{page + 1}",
            )
        )
    if nav:
        rows.append(nav)

    rows.append(
        [InlineKeyboardButton("⬅️  Boshqaruv menyusi", callback_data=CB_ROLE_SUPER)]
    )
    rows.append([InlineKeyboardButton("🏠  Asosiy menyu", callback_data=CB_MENU)])
    return InlineKeyboardMarkup(rows)


def _welcome_text(user_id: int | None = None) -> str:
    refresh_dt = _parse_refresh_datetime(_load_latest_refresh())
    last_line = (
        f"🕐 Oxirgi yangilash: <b>{_format_datetime(refresh_dt)}</b>"
        if refresh_dt
        else "🕐 Oxirgi yangilash: hali yo‘q"
    )
    features = [
        "• <b>Обобщение</b> — operativ svodka",
        "• <b>Дашборд</b> — grafiklar va KPI",
        "• <b>Tumanlar</b> — 12 ta tuman Exceli",
        "• <b>Hisoblagich</b> — tuman tanlab, seriya raqam bo‘yicha qidiruv",
        "• <b>Potrebitel</b> — tuman tanlab, kod yoki schet bo‘yicha qidiruv",
        "• <b>Inspektor</b> — svet o‘chirish topshirig‘i",
    ]
    if is_super_admin(user_id):
        features.append("• <b>Yangilash</b> — billingdan qayta yuklash (faqat bosh admin)")
    return (
        "⚡️ <b>HET Billing — Excel bot</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "Kerakli hisobotni tugma orqali tanlang.\n"
        "Birinchi amalda <b>parol</b> so‘raladi.\n\n"
        "📁 <b>Imkoniyatlar:</b>\n"
        + "\n".join(features)
        + "\n\n"
        f"{last_line}\n"
        f"<i>Menyu {MENU_VERSION}</i>\n\n"
        "Pastdagi tugmalardan birini bosing 👇"
    )


def _help_text() -> str:
    return (
        "❓ <b>Yordam</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "<b>Buyruqlar:</b>\n"
        "/start — asosiy menyu\n"
        "/menu — tugmalar menyusi\n"
        "/summary — Обобщение.xlsx\n"
        "/dashboard — Дашборд.xlsx\n"
        "/both — ikkala fayl\n"
        "/districts — tumanlar menyusi\n"
        "/refresh — billingdan yangilash\n"
        "/search — potrebitel qidirish (avval tuman)\n"
        "/meter — hisoblagich qidirish (avval tuman)\n"
        "/stop — jarayonni to‘xtatish\n"
        "/changepassword — parolni o‘zgartirish\n"
        "/status — fayllar holati\n"
        "/help — shu yordam\n\n"
        "<b>Inspektor:</b> /start → Inspektor → tuman → o‘zingiz → "
        "svet o‘chirish Excel topshirig‘i (parol kerak emas).\n\n"
        "<b>Parol:</b> Admin tugmalari uchun birinchi marta so‘raladi.\n"
        "<b>Bosh admin:</b> Admin (hisobotlar) dan foydalanganlarni "
        "boshqarish (bloklash / tiklash).\n\n"
        "<b>Yangilash:</b> Chrome ochiq bo‘lishi va "
        "HET login/parol <code>.env</code> da to‘g‘ri bo‘lishi kerak."
    )


def _districts_menu_text() -> str:
    return (
        "🏙 <b>Tumanlar</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "Kerakli tumanni tanlang — bot o‘sha tumanning "
        "<b>Excel</b> faylini yuboradi.\n\n"
        "Jami: <b>12</b> ta tuman 👇"
    )


def _password_prompt_text() -> str:
    return (
        "🔐 <b>Parol kerak</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "Davom etish uchun bot parolini yuboring.\n"
        "Parol faqat bir marta so‘raladi."
    )


def find_district_export(district: District) -> Path | None:
    """Return the newest available Excel export for a district."""
    if LATEST_POINTER.exists():
        try:
            pointer = json.loads(LATEST_POINTER.read_text(encoding="utf-8"))
            manifest_path = PROJECT_ROOT / pointer["run_dir"] / "manifest.json"
            if manifest_path.exists():
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                for item in manifest.get("results", []):
                    code = str(item.get("district", {}).get("code", ""))
                    if code != district.code:
                        continue
                    archive = item.get("archive_copy") or item.get("run_copy")
                    if archive:
                        path = Path(archive)
                        if not path.is_absolute():
                            path = PROJECT_ROOT / path
                        if path.exists() and path.stat().st_size > 0:
                            return path
        except Exception:
            logger.exception("Failed to read latest manifest for %s", district.code)

    district_dir = ARCHIVE_ROOT / district.slug
    if district_dir.is_dir():
        candidates = sorted(
            district_dir.glob("*/spisok_dolzhnikov.xlsx"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        for path in candidates:
            if path.exists() and path.stat().st_size > 0:
                return path

    return None


def _format_file_status(report: ReportFile) -> str:
    if not report.path.exists():
        return f"{report.emoji} <b>{report.filename}</b>\n   ❌ Topilmadi"

    size_mb = report.path.stat().st_size / (1024 * 1024)
    updated = _effective_file_datetime(report.path)
    return (
        f"{report.emoji} <b>{report.filename}</b>\n"
        f"   ✅ Tayyor · {size_mb:.2f} MB · {_format_datetime(updated)}"
    )


def _status_text() -> str:
    lines = [
        "ℹ️ <b>Fayllar holati</b>",
        "━━━━━━━━━━━━━━━━━━━━",
        "",
    ]
    for report in _reports().values():
        lines.append(_format_file_status(report))
        lines.append("")

    ready = sum(1 for d in TASHKENT_DISTRICTS if find_district_export(d) is not None)
    lines.append(f"🏙 <b>Tumanlar:</b> {ready}/12 Excel tayyor")

    info = _load_latest_refresh()
    refresh_dt = _parse_refresh_datetime(info)
    if refresh_dt:
        ok = info.get("districts_ok", "?") if info else "?"
        failed = info.get("districts_failed", 0) if info else 0
        lines.append("")
        lines.append(f"🕐 <b>Billing yangilangan:</b> {_format_datetime(refresh_dt)}")
        lines.append(f"📦 Eksport: <b>{ok}</b> OK" + (f", <b>{failed}</b> xato" if failed else ""))

    lines.append("")
    lines.append("Yangilash: tugma <b>Billingdan yangilash</b> yoki /refresh")
    return "\n".join(lines)


def _refresh_result_text(info: RefreshInfo) -> str:
    if info.code == 0:
        head = "✅ <b>Billingdan yangilash muvaffaqiyatli!</b>"
    elif info.code == 2:
        head = "⚠️ <b>Yangilash tugadi, lekin ba’zi tumanlarda xato.</b>"
    else:
        head = "❌ <b>Yangilash muvaffaqiyatsiz tugadi.</b>"

    lines = [
        head,
        "━━━━━━━━━━━━━━━━━━━━",
        "",
        f"🕐 <b>Yangilangan sana:</b> {_format_datetime(info.finished_at)}",
        f"🏙 <b>Tumanlar:</b> {info.districts_ok} OK"
        + (f", {info.districts_failed} xato" if info.districts_failed else ""),
        "",
        "📁 <b>Fayllar tekshiruvi:</b>",
        f"  {'✅' if info.summary_updated else '❌'} Обобщение.xlsx",
        f"  {'✅' if info.dashboard_updated else '❌'} Дашборд.xlsx",
    ]
    if info.code == 0 and info.summary_updated and info.dashboard_updated:
        lines.append("")
        lines.append("Barcha hisobotlar yangilandi — yuborish mumkin.")
    elif info.code != 0:
        lines.append("")
        lines.append("Loglarni tekshiring yoki qayta urinib ko‘ring.")
    return "\n".join(lines)


def _is_authenticated(context: ContextTypes.DEFAULT_TYPE) -> bool:
    return bool(context.user_data.get(AUTH_OK))


def _mark_authenticated(context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data[AUTH_OK] = True
    context.user_data[AUTH_AWAITING_PASSWORD] = False
    context.user_data[AUTH_CHANGE_STEP] = None


def _reset_transient_user_state(context: ContextTypes.DEFAULT_TYPE) -> None:
    """Clear in-progress flows; keep authentication."""
    context.user_data[SEARCH_MODE] = False
    context.user_data[METER_MODE] = False
    context.user_data[METER_PICK_DISTRICT] = False
    context.user_data[SEARCH_PICK_DISTRICT] = False
    context.user_data.pop(SEARCH_DISTRICT_CODE, None)
    context.user_data.pop(INSP_DISTRICT_CODE, None)
    context.user_data.pop(INSP_LIST, None)
    context.user_data.pop(INSP_PAGE, None)
    context.user_data[AUTH_AWAITING_PASSWORD] = False
    context.user_data[AUTH_CHANGE_STEP] = None
    context.user_data.pop(AUTH_PENDING_ACTION, None)
    task = context.user_data.pop(ACTIVE_TASK, None)
    if task is not None and not task.done():
        task.cancel()


def _begin_operation(context: ContextTypes.DEFAULT_TYPE) -> tuple[int, threading.Event]:
    from app.billing.cancellation import abort_session

    old_op = int(context.user_data.get(OPERATION_ID, 0))
    if old_op:
        abort_session(old_op)
    old_event = context.user_data.get(CANCEL_EVENT)
    if isinstance(old_event, threading.Event):
        old_event.set()

    op_id = old_op + 1
    context.user_data[OPERATION_ID] = op_id
    cancel_event = threading.Event()
    context.user_data[CANCEL_EVENT] = cancel_event
    return op_id, cancel_event


def _cancel_operations(context: ContextTypes.DEFAULT_TYPE) -> None:
    """Invalidate in-flight work and clear interactive modes."""
    from app.billing.cancellation import abort_session

    op_id = int(context.user_data.get(OPERATION_ID, 0))
    if op_id:
        abort_session(op_id)
    cancel_event = context.user_data.get(CANCEL_EVENT)
    if isinstance(cancel_event, threading.Event):
        cancel_event.set()
    _reset_transient_user_state(context)
    context.user_data[OPERATION_ID] = op_id + 1
    context.user_data.pop(CANCEL_EVENT, None)


def _is_operation_current(context: ContextTypes.DEFAULT_TYPE, op_id: int) -> bool:
    return int(context.user_data.get(OPERATION_ID, 0)) == op_id


async def _do_stop(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query is not None:
        try:
            await query.answer("⏹ To'xtatilmoqda…")
        except Exception:
            pass

    _cancel_operations(context)
    chat = update.effective_chat
    if chat is None:
        return
    user_id = _effective_user_id(update)
    await context.bot.send_message(
        chat_id=chat.id,
        text=(
            "⏹ <b>Jarayon to'xtatildi</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "Qidiruv, yangilash yoki yuborish bekor qilindi.\n"
            "Asosiy menyudan davom eting."
        ),
        parse_mode=ParseMode.HTML,
        reply_markup=_role_keyboard(user_id),
    )


async def _answer_callback(query) -> None:
    try:
        await query.answer()
    except Exception:
        pass


async def _reply_or_edit(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    *,
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
    parse_mode: str = ParseMode.HTML,
) -> None:
    """Update the callback message in place, or send a new one if edit is impossible."""
    query = update.callback_query
    if query is not None and query.message is not None:
        try:
            await query.message.edit_text(
                text=text,
                parse_mode=parse_mode,
                reply_markup=reply_markup,
            )
            return
        except BadRequest as exc:
            if "message is not modified" in str(exc).lower():
                return
            logger.debug("edit_text failed, sending new message: %s", exc)
        except Exception:
            logger.exception("edit_text failed, sending new message")

    chat = update.effective_chat
    if chat is None:
        return
    await context.bot.send_message(
        chat_id=chat.id,
        text=text,
        parse_mode=parse_mode,
        reply_markup=reply_markup,
    )


async def _deny_revoked_admin(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    context.user_data[AUTH_OK] = False
    context.user_data[AUTH_AWAITING_PASSWORD] = False
    context.user_data.pop(AUTH_PENDING_ACTION, None)
    if update.callback_query is not None:
        await _answer_callback(update.callback_query)
    await _reply_or_edit(
        update,
        context,
        text=_admin_revoked_text(),
        reply_markup=_role_keyboard(_effective_user_id(update)),
    )


async def _require_auth(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    pending_action: str,
) -> bool:
    """Return True if already authenticated; otherwise ask password and store action."""
    user_id = _effective_user_id(update)
    if is_admin_revoked(user_id):
        await _deny_revoked_admin(update, context)
        return False

    if _is_authenticated(context):
        return True

    context.user_data[AUTH_PENDING_ACTION] = pending_action
    context.user_data[AUTH_AWAITING_PASSWORD] = True
    context.user_data[AUTH_CHANGE_STEP] = None

    chat = update.effective_chat
    if chat is None:
        return False

    if update.callback_query:
        await _answer_callback(update.callback_query)

    await _reply_or_edit(
        update,
        context,
        text=_password_prompt_text(),
        reply_markup=_active_keyboard(),
    )
    return False


def _record_admin_from_update(update: Update) -> None:
    user = update.effective_user
    if user is None:
        return
    record_admin_login(
        user_id=int(user.id),
        full_name=_user_full_name(user),
        username=user.username,
    )
    record_bot_user(
        user_id=int(user.id),
        full_name=_user_full_name(user),
        username=user.username,
    )


def _record_bot_from_update(update: Update) -> None:
    user = update.effective_user
    if user is None:
        return
    record_bot_user(
        user_id=int(user.id),
        full_name=_user_full_name(user),
        username=user.username,
    )


async def _require_super_admin_refresh(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> bool:
    user_id = _effective_user_id(update)
    if is_super_admin(user_id):
        return True
    if update.callback_query is not None:
        await _answer_callback(update.callback_query)
    await _reply_or_edit(
        update,
        context,
        text=(
            "⛔ <b>Billingdan yangilash</b> faqat <b>bosh admin</b> uchun.\n\n"
            "Oddiy admin hisobotlarni ko‘ra oladi, lekin yangilay olmaydi."
        ),
        reply_markup=_main_keyboard(user_id),
    )
    return False


def _run_billing_refresh_sync(
    cancel_event: threading.Event | None = None,
    session_id: int | None = None,
) -> RefreshInfo:
    """Blocking full pipeline for use in a worker thread."""
    reports = _reports()
    before_summary = (
        reports["summary"].path.stat().st_mtime
        if reports["summary"].path.exists()
        else 0.0
    )
    before_dashboard = (
        reports["dashboard"].path.stat().st_mtime
        if reports["dashboard"].path.exists()
        else 0.0
    )

    port = int(os.environ.get("CDP_PORT", DEFAULT_CDP_PORT))
    export_root = Path(os.environ.get("HET_EXPORT_ROOT", DEFAULT_EXPORT_ROOT))
    if not export_root.is_absolute():
        export_root = PROJECT_ROOT / export_root

    code = run_pipeline(
        port=port,
        export_root=export_root,
        skip_existing=False,
        only_code=None,
        summary_only=False,
        cancel_event=cancel_event,
        session_id=session_id,
    )

    info = _load_latest_refresh()
    finished_at = _parse_refresh_datetime(info)
    districts_ok = int(info.get("districts_ok", 0)) if info else 0
    districts_failed = int(info.get("districts_failed", 0)) if info else 0

    summary_updated = (
        reports["summary"].path.exists()
        and reports["summary"].path.stat().st_mtime > before_summary
    )
    dashboard_updated = (
        reports["dashboard"].path.exists()
        and reports["dashboard"].path.stat().st_mtime > before_dashboard
    )

    if code in (0, 2) and finished_at is not None:
        _align_workbook_timestamps(finished_at)
        summary_updated = reports["summary"].path.exists()
        dashboard_updated = reports["dashboard"].path.exists()

    return RefreshInfo(
        code=code,
        finished_at=finished_at,
        districts_ok=districts_ok,
        districts_failed=districts_failed,
        summary_updated=summary_updated,
        dashboard_updated=dashboard_updated,
    )


async def _send_document(
    *,
    chat_id: int,
    context: ContextTypes.DEFAULT_TYPE,
    path: Path,
    filename: str,
    caption: str,
    reply_markup: InlineKeyboardMarkup | None = None,
    op_id: int | None = None,
) -> None:
    if op_id is not None and not _is_operation_current(context, op_id):
        return
    size_mb = path.stat().st_size / (1024 * 1024)
    status_msg = await context.bot.send_message(
        chat_id=chat_id,
        text=f"⏳ <b>{filename}</b> yuborilmoqda… ({size_mb:.1f} MB)",
        parse_mode=ParseMode.HTML,
        reply_markup=_active_keyboard(),
    )

    # Copy to a short ASCII temp path — avoids Windows/Cyrillic path issues.
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp:
            tmp_path = Path(tmp.name)
        shutil.copy2(path, tmp_path)

        last_error: Exception | None = None
        for attempt in range(1, 4):
            if op_id is not None and not _is_operation_current(context, op_id):
                return
            try:
                with tmp_path.open("rb") as handle:
                    await context.bot.send_document(
                        chat_id=chat_id,
                        document=InputFile(handle, filename=filename),
                        caption=caption,
                        parse_mode=ParseMode.HTML,
                        reply_markup=reply_markup or _back_keyboard(),
                        read_timeout=300,
                        write_timeout=300,
                        connect_timeout=60,
                    )
                last_error = None
                break
            except TimedOut as exc:
                last_error = exc
                logger.warning("Timeout sending %s (attempt %s/3)", filename, attempt)
                await asyncio.sleep(2 * attempt)
            except Exception as exc:
                last_error = exc
                logger.exception("Failed to send %s", filename)
                break

        if last_error is not None:
            await context.bot.send_message(
                chat_id=chat_id,
                text=(
                    f"❌ Yuborishda xato: <code>{last_error}</code>\n\n"
                    f"Fayl katta bo‘lishi mumkin ({size_mb:.1f} MB). "
                    f"Qayta urinib ko‘ring yoki internetni tekshiring."
                ),
                parse_mode=ParseMode.HTML,
                reply_markup=_back_keyboard(),
            )
    finally:
        try:
            await status_msg.delete()
        except Exception:
            pass
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except Exception:
                pass


async def _send_report(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    report: ReportFile,
    *,
    via_callback: bool,
    op_id: int | None = None,
) -> None:
    chat = update.effective_chat
    if chat is None:
        return

    if op_id is None:
        op_id, _ = _begin_operation(context)
    if not _is_operation_current(context, op_id):
        return

    if via_callback and update.callback_query:
        pass  # answered in on_callback

    if not report.path.exists():
        await context.bot.send_message(
            chat_id=chat.id,
            text=(
                f"❌ <b>{report.filename}</b> topilmadi.\n\n"
                f"Avval <b>Billingdan yangilash</b> tugmasini bosing "
                f"yoki <code>python het.py</code> ni ishga tushiring."
            ),
            parse_mode=ParseMode.HTML,
            reply_markup=_back_keyboard(),
        )
        return

    caption = (
        f"{report.emoji} <b>{report.title}</b>\n"
        f"{report.description}\n\n"
        f"📅 Yangilangan: {_format_datetime(_effective_file_datetime(report.path))}"
    )
    await _send_document(
        chat_id=chat.id,
        context=context,
        path=report.path,
        filename=report.send_as,
        caption=caption,
        op_id=op_id,
    )


async def _send_district_file(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    district: District,
) -> None:
    chat = update.effective_chat
    if chat is None:
        return

    op_id, _ = _begin_operation(context)
    if not _is_operation_current(context, op_id):
        return

    path = find_district_export(district)
    if path is None:
        await context.bot.send_message(
            chat_id=chat.id,
            text=(
                f"❌ <b>{district.name}</b> uchun Excel topilmadi.\n\n"
                f"Avval <b>Billingdan yangilash</b> tugmasini bosing."
            ),
            parse_mode=ParseMode.HTML,
            reply_markup=_districts_back_keyboard(),
        )
        return

    filename = f"{district.slug}.xlsx"
    caption = (
        f"🏙 <b>{district.name}</b>\n"
        f"Kod: <code>{district.code}</code>\n\n"
        f"📅 Yangilangan: {_format_datetime(_effective_file_datetime(path))}"
    )
    await _send_document(
        chat_id=chat.id,
        context=context,
        path=path,
        filename=filename,
        caption=caption,
        reply_markup=_districts_back_keyboard(),
        op_id=op_id,
    )


async def _do_refresh(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat = update.effective_chat
    if chat is None:
        return

    if _refresh_lock.locked():
        await context.bot.send_message(
            chat_id=chat.id,
            text="⏳ Yangilash allaqachon ketmoqda. Kuting…",
            parse_mode=ParseMode.HTML,
            reply_markup=_active_keyboard(),
        )
        return

    async with _refresh_lock:
        op_id, cancel_event = _begin_operation(context)
        progress = await context.bot.send_message(
            chat_id=chat.id,
            text=(
                "🔄 <b>Billingdan yangilash boshlandi</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n\n"
                "1) Chrome CDP\n"
                "2) HET avtorizatsiya\n"
                "3) 12 ta tuman eksporti\n"
                "4) Обобщение + Дашборд\n\n"
                "⏱ Bu 10–30 daqiqa olishi mumkin.\n"
                "To‘xtatish: <b>Stop</b> tugmasi."
            ),
            parse_mode=ParseMode.HTML,
            reply_markup=_active_keyboard(),
        )
        try:
            refresh_info = await asyncio.to_thread(
                _run_billing_refresh_sync,
                cancel_event,
                op_id,
            )
        except CancelledError:
            return
        except Exception as exc:
            logger.exception("Refresh failed")
            if _is_operation_current(context, op_id):
                await context.bot.send_message(
                    chat_id=chat.id,
                    text=f"❌ Yangilash xatosi:\n<code>{exc}</code>",
                    parse_mode=ParseMode.HTML,
                    reply_markup=_back_keyboard(),
                )
            return
        finally:
            try:
                await progress.delete()
            except Exception:
                pass

        if not _is_operation_current(context, op_id):
            return

        await context.bot.send_message(
            chat_id=chat.id,
            text=f"{_refresh_result_text(refresh_info)}\n\n{_status_text()}",
            parse_mode=ParseMode.HTML,
            reply_markup=_main_keyboard(_effective_user_id(update)),
        )


async def _execute_pending_action(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    action: str,
) -> None:
    reports = _reports()

    if action == CB_MENU:
        chat = update.effective_chat
        user_id = _effective_user_id(update)
        if chat:
            await _reply_or_edit(
                update,
                context,
                text=_role_welcome_text(user_id),
                reply_markup=_role_keyboard(user_id),
            )
        return

    if action == CB_ROLE_ADMIN:
        chat = update.effective_chat
        user_id = _effective_user_id(update)
        if chat and _is_authenticated(context):
            _record_admin_from_update(update)
            await _reply_or_edit(
                update,
                context,
                text=_welcome_text(user_id),
                reply_markup=_main_keyboard(user_id),
            )
        return

    if action == CB_ROLE_SUPER:
        await _show_super_hub(update, context)
        return

    if action == CB_ADMIN_USERS:
        await _show_admin_users(update, context, page=0)
        return

    if action == CB_BOT_USERS:
        await _show_bot_users(update, context, page=0)
        return

    if action.startswith(CB_BOT_USERS_PAGE_PREFIX):
        try:
            page = int(action.removeprefix(CB_BOT_USERS_PAGE_PREFIX))
        except ValueError:
            return
        await _show_bot_users(update, context, page=page)
        return

    if action.startswith(CB_ADMIN_USERS_PAGE_PREFIX):
        try:
            page = int(action.removeprefix(CB_ADMIN_USERS_PAGE_PREFIX))
        except ValueError:
            return
        await _show_admin_users(update, context, page=page)
        return

    if action.startswith(CB_ADMIN_REVOKE_PREFIX):
        try:
            target_id = int(action.removeprefix(CB_ADMIN_REVOKE_PREFIX))
        except ValueError:
            return
        await _super_revoke_admin(update, context, target_id)
        return

    if action.startswith(CB_ADMIN_RESTORE_PREFIX):
        try:
            target_id = int(action.removeprefix(CB_ADMIN_RESTORE_PREFIX))
        except ValueError:
            return
        await _super_restore_admin(update, context, target_id)
        return

    if action == CB_ROLE_INSPECTOR:
        await _start_inspector_flow(update, context)
        return

    if action.startswith(CB_INSP_DISTRICT_PREFIX):
        code = action.removeprefix(CB_INSP_DISTRICT_PREFIX)
        district = get_district(code)
        if district is not None:
            await _show_inspectors_for_district(update, context, district)
        return

    if action.startswith(CB_INSP_PAGE_PREFIX):
        try:
            page = int(action.removeprefix(CB_INSP_PAGE_PREFIX))
        except ValueError:
            return
        await _show_inspectors_page(update, context, page)
        return

    if action.startswith(CB_INSP_PREFIX):
        try:
            index = int(action.removeprefix(CB_INSP_PREFIX))
        except ValueError:
            return
        await _send_inspector_task(update, context, index)
        return

    if action == CB_HELP:
        chat = update.effective_chat
        if chat:
            await context.bot.send_message(
                chat_id=chat.id,
                text=_help_text(),
                parse_mode=ParseMode.HTML,
                reply_markup=_back_keyboard(),
            )
        return

    if action == CB_STATUS:
        chat = update.effective_chat
        if chat:
            await context.bot.send_message(
                chat_id=chat.id,
                text=_status_text(),
                parse_mode=ParseMode.HTML,
                reply_markup=_back_keyboard(),
            )
        return

    if action == CB_DISTRICTS:
        chat = update.effective_chat
        if chat:
            await _reply_or_edit(
                update,
                context,
                text=_districts_menu_text(),
                reply_markup=_districts_keyboard(),
            )
        return

    if action == CB_REFRESH:
        if not await _require_super_admin_refresh(update, context):
            return
        await _do_refresh(update, context)
        return

    if action == CB_SUMMARY:
        await _send_report(update, context, reports["summary"], via_callback=False)
        return

    if action == CB_DASHBOARD:
        await _send_report(update, context, reports["dashboard"], via_callback=False)
        return

    if action == CB_BOTH:
        op_id, _ = _begin_operation(context)
        await _send_report(
            update, context, reports["summary"], via_callback=False, op_id=op_id
        )
        if not _is_operation_current(context, op_id):
            return
        await _send_report(
            update, context, reports["dashboard"], via_callback=False, op_id=op_id
        )
        return

    if action == CB_CHANGE_PASSWORD:
        await _start_change_password(update, context)
        return

    if action == CB_SEARCH:
        await _start_consumer_search(update, context)
        return

    if action == CB_METER_SEARCH:
        await _start_meter_search(update, context)
        return

    if action.startswith(CB_METER_DISTRICT_PREFIX):
        code = action.removeprefix(CB_METER_DISTRICT_PREFIX)
        if get_district(code) is not None:
            await _on_meter_district_selected(update, context, code)
        return

    if action.startswith(CB_SEARCH_DISTRICT_PREFIX):
        code = action.removeprefix(CB_SEARCH_DISTRICT_PREFIX)
        if get_district(code) is not None:
            await _on_consumer_district_selected(update, context, code)
        return

    if action.startswith(CB_DISTRICT_PREFIX):
        code = action.removeprefix(CB_DISTRICT_PREFIX)
        district = get_district(code)
        if district is not None:
            await _send_district_file(update, context, district)
        return


async def _start_meter_search(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    chat = update.effective_chat
    if chat is None:
        return

    context.user_data[METER_PICK_DISTRICT] = True
    context.user_data[METER_MODE] = False
    context.user_data[SEARCH_MODE] = False
    context.user_data[SEARCH_PICK_DISTRICT] = False
    context.user_data.pop(SEARCH_DISTRICT_CODE, None)
    await _reply_or_edit(
        update,
        context,
        text=(
            "📟 <b>Hisoblagich qidiruv</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "Avval <b>qaysi tumandan</b> qidirish kerakligini tanlang.\n\n"
            "Keyin hisoblagich seriya raqamini yuborasiz."
        ),
        reply_markup=_district_picker_keyboard(CB_METER_DISTRICT_PREFIX),
    )


async def _on_meter_district_selected(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    district_code: str,
) -> None:
    chat = update.effective_chat
    if chat is None:
        return

    context.user_data[SEARCH_DISTRICT_CODE] = district_code
    context.user_data[METER_PICK_DISTRICT] = False
    context.user_data[METER_MODE] = True
    district_name = _district_short_name(district_code)
    await _reply_or_edit(
        update,
        context,
        text=(
            f"📟 <b>Hisoblagich qidiruv</b>\n"
            f"🏙 Tuman: <b>{district_name}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "Hisoblagich <b>seriya raqamini</b> yuboring.\n\n"
            "Masalan:\n"
            "<code>12345678901</code>"
        ),
        reply_markup=_active_keyboard(),
    )


async def _start_consumer_search(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    chat = update.effective_chat
    if chat is None:
        return

    context.user_data[SEARCH_PICK_DISTRICT] = True
    context.user_data[SEARCH_MODE] = False
    context.user_data[METER_MODE] = False
    context.user_data[METER_PICK_DISTRICT] = False
    context.user_data.pop(SEARCH_DISTRICT_CODE, None)
    await _reply_or_edit(
        update,
        context,
        text=(
            "🔍 <b>Potrebitel qidirish</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "Avval <b>qaysi tumandan</b> qidirish kerakligini tanlang.\n\n"
            "Keyin kod, dogovor yoki litsевoy schet yuborasiz."
        ),
        reply_markup=_district_picker_keyboard(CB_SEARCH_DISTRICT_PREFIX),
    )


async def _on_consumer_district_selected(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    district_code: str,
) -> None:
    chat = update.effective_chat
    if chat is None:
        return

    context.user_data[SEARCH_DISTRICT_CODE] = district_code
    context.user_data[SEARCH_PICK_DISTRICT] = False
    context.user_data[SEARCH_MODE] = True
    district_name = _district_short_name(district_code)
    await _reply_or_edit(
        update,
        context,
        text=(
            f"🔍 <b>Potrebitel qidirish</b>\n"
            f"🏙 Tuman: <b>{district_name}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "Yuboring:\n"
            "• <b>Юр. лицо</b> — kod potrebitelya yoki № dogovora\n"
            "• <b>Fiz. lico</b> — litsевoy schet yoki № schetchika\n\n"
            "Masalan: <code>100010</code>, <code>0143001</code>"
        ),
        reply_markup=_active_keyboard(),
    )


async def _run_meter_search(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    meter_serial: str,
) -> None:
    from app.billing.consumer_search import search_meter

    chat = update.effective_chat
    if chat is None:
        return

    serial = meter_serial.strip()
    if not serial:
        context.user_data[METER_MODE] = True
        await context.bot.send_message(
            chat_id=chat.id,
            text="❌ Seriya raqam bo‘sh. Qayta yuboring.",
            reply_markup=_active_keyboard(),
        )
        return

    district_code = context.user_data.get(SEARCH_DISTRICT_CODE)
    if not district_code:
        await _start_meter_search(update, context)
        return

    district_name = _district_short_name(str(district_code))
    op_id, cancel_event = _begin_operation(context)
    progress = await context.bot.send_message(
        chat_id=chat.id,
        text=(
            f"📟 Qidirilmoqda: <code>{serial}</code>\n"
            f"🏙 Tuman: <b>{district_name}</b>\n"
            "⏳ Billing tizimida hisoblagich izlanmoqda…"
        ),
        parse_mode=ParseMode.HTML,
        reply_markup=_active_keyboard(),
    )
    try:
        hits = await asyncio.to_thread(
            search_meter,
            serial,
            district_code=str(district_code),
            cancel_event=cancel_event,
            session_id=op_id,
        )
    except CancelledError:
        return
    except Exception as exc:
        logger.exception("Meter search failed")
        if not _is_operation_current(context, op_id):
            return
        context.user_data[METER_MODE] = True
        await context.bot.send_message(
            chat_id=chat.id,
            text=(
                f"❌ Qidiruv xatosi:\n<code>{exc}</code>\n\n"
                "Chrome CDP ochiq va billingga login qilinganini tekshiring."
            ),
            parse_mode=ParseMode.HTML,
            reply_markup=_active_keyboard(),
        )
        return
    finally:
        try:
            await progress.delete()
        except Exception:
            pass

    if not _is_operation_current(context, op_id):
        return

    if not hits:
        context.user_data[METER_MODE] = True
        await context.bot.send_message(
            chat_id=chat.id,
            text=(
                f"❌ <b>{district_name}</b> tumanda "
                f"<code>{serial}</code> seriya raqamli hisoblagich topilmadi.\n\n"
                "Raqamni tekshiring yoki boshqa seriya yuboring."
            ),
            parse_mode=ParseMode.HTML,
            reply_markup=_active_keyboard(),
        )
        return

    context.user_data[METER_MODE] = False
    await context.bot.send_message(
        chat_id=chat.id,
        text=f"✅ <b>{len(hits)}</b> ta natija topildi.",
        parse_mode=ParseMode.HTML,
    )
    for hit in hits[:3]:
        if not _is_operation_current(context, op_id):
            return
        await context.bot.send_message(
            chat_id=chat.id,
            text=hit.format_meter_message(),
            parse_mode=ParseMode.HTML,
            reply_markup=_back_keyboard(),
        )
    if len(hits) > 3:
        await context.bot.send_message(
            chat_id=chat.id,
            text=f"… va yana <b>{len(hits) - 3}</b> ta natija.",
            parse_mode=ParseMode.HTML,
            reply_markup=_back_keyboard(),
        )


async def _run_consumer_search(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    query: str,
) -> None:
    from app.billing.consumer_search import search_consumer

    chat = update.effective_chat
    if chat is None:
        return

    district_code = context.user_data.get(SEARCH_DISTRICT_CODE)
    if not district_code:
        await _start_consumer_search(update, context)
        return

    district_name = _district_short_name(str(district_code))
    op_id, cancel_event = _begin_operation(context)
    progress = await context.bot.send_message(
        chat_id=chat.id,
        text=(
            f"🔍 Qidirilmoqda: <code>{query}</code>\n"
            f"🏙 Tuman: <b>{district_name}</b>\n"
            "⏳ Billing tizimida…"
        ),
        parse_mode=ParseMode.HTML,
        reply_markup=_active_keyboard(),
    )
    try:
        hits = await asyncio.to_thread(
            search_consumer,
            query,
            district_code=str(district_code),
            cancel_event=cancel_event,
            session_id=op_id,
        )
    except CancelledError:
        return
    except Exception as exc:
        logger.exception("Consumer search failed")
        if not _is_operation_current(context, op_id):
            return
        context.user_data[SEARCH_MODE] = True
        await context.bot.send_message(
            chat_id=chat.id,
            text=(
                f"❌ Qidiruv xatosi:\n<code>{exc}</code>\n\n"
                "Chrome CDP ochiq va billingga login qilinganini tekshiring."
            ),
            parse_mode=ParseMode.HTML,
            reply_markup=_active_keyboard(),
        )
        return
    finally:
        try:
            await progress.delete()
        except Exception:
            pass

    if not _is_operation_current(context, op_id):
        return

    if not hits:
        context.user_data[SEARCH_MODE] = True
        await context.bot.send_message(
            chat_id=chat.id,
            text=(
                f"❌ <b>{district_name}</b> tumanda "
                f"<code>{query}</code> bo‘yicha topilmadi.\n\n"
                "Boshqa raqam yuboring."
            ),
            parse_mode=ParseMode.HTML,
            reply_markup=_active_keyboard(),
        )
        return

    context.user_data[SEARCH_MODE] = False
    for hit in hits[:5]:
        if not _is_operation_current(context, op_id):
            return
        await context.bot.send_message(
            chat_id=chat.id,
            text=hit.format_message(),
            parse_mode=ParseMode.HTML,
            reply_markup=_back_keyboard(),
        )
    if len(hits) > 5:
        await context.bot.send_message(
            chat_id=chat.id,
            text=f"… va yana {len(hits) - 5} ta natija.",
            reply_markup=_back_keyboard(),
        )


async def _start_change_password(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    chat = update.effective_chat
    if chat is None:
        return

    context.user_data[AUTH_CHANGE_STEP] = "old"
    context.user_data[AUTH_AWAITING_PASSWORD] = False
    await context.bot.send_message(
        chat_id=chat.id,
        text=(
            "🔑 <b>Parolni o‘zgartirish</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "Avval <b>joriy parol</b>ni yuboring."
        ),
        parse_mode=ParseMode.HTML,
        reply_markup=_active_keyboard(),
    )


def _inspectors_keyboard(
    inspectors: list[tuple[str, int]],
    *,
    page: int = 0,
) -> InlineKeyboardMarkup:
    total = len(inspectors)
    start = page * INSP_PAGE_SIZE
    end = min(start + INSP_PAGE_SIZE, total)
    rows: list[list[InlineKeyboardButton]] = []
    for index in range(start, end):
        name, count = inspectors[index]
        label = name if len(name) <= 48 else name[:45] + "…"
        rows.append(
            [
                InlineKeyboardButton(
                    f"{label} ({count})",
                    callback_data=f"{CB_INSP_PREFIX}{index}",
                )
            ]
        )

    nav_rows: list[list[InlineKeyboardButton]] = []
    if page > 0:
        nav_rows.append(
            [
                InlineKeyboardButton(
                    "⬅️  Oldingi sahifaga qaytish",
                    callback_data=f"{CB_INSP_PAGE_PREFIX}{page - 1}",
                )
            ]
        )
    if end < total:
        nav_rows.append(
            [
                InlineKeyboardButton(
                    "📄  Keyingi sahifaga o'tish  ➡️",
                    callback_data=f"{CB_INSP_PAGE_PREFIX}{page + 1}",
                )
            ]
        )
    rows.extend(nav_rows)

    rows.append(
        [
            InlineKeyboardButton(
                "🏙  Tuman tanlash",
                callback_data=CB_ROLE_INSPECTOR,
            )
        ]
    )
    rows.append([InlineKeyboardButton("⬅️  Asosiy menyu", callback_data=CB_MENU)])
    return InlineKeyboardMarkup(rows)


def _inspectors_list_text(
    district_name: str,
    *,
    total: int,
    page: int,
    max_page: int,
) -> str:
    pages = max_page + 1
    lines = [
        f"👷 <b>{district_name}</b> — inspektorlar",
        "━━━━━━━━━━━━━━━━━━━━",
        "",
        f"Jami: <b>{total}</b> ta"
        + (f" · <b>{pages}</b> sahifa" if pages > 1 else "")
        + ".",
    ]
    if pages > 1:
        lines.append(f"📄 Sahifa: <b>{page + 1}</b> / <b>{pages}</b>")
        lines.append("")
        lines.append(
            "Pastdagi <b>«Keyingi sahifaga o'tish»</b> / "
            "<b>«Oldingi sahifaga qaytish»</b> tugmalaridan foydalaning."
        )
    lines.append("")
    lines.append("O‘zingizni tanlang 👇")
    return "\n".join(lines)


async def _start_inspector_flow(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    chat = update.effective_chat
    if chat is None:
        return

    context.user_data.pop(INSP_DISTRICT_CODE, None)
    context.user_data.pop(INSP_LIST, None)
    context.user_data.pop(INSP_PAGE, None)
    await _reply_or_edit(
        update,
        context,
        text=(
            "👷 <b>Inspektor topshirig‘i</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "Avval <b>tumanni</b> tanlang.\n"
            "Keyin o‘zingizni ro‘yxatdan tanlaysiz — "
            "bot faqat sizga biriktirilgan qarzdorlarni Excelda yuboradi."
        ),
        reply_markup=_district_picker_keyboard(CB_INSP_DISTRICT_PREFIX),
    )


async def _show_inspectors_for_district(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    district: District,
) -> None:
    from app.billing.inspector_tasks import InspectorTaskError, list_inspectors

    chat = update.effective_chat
    if chat is None:
        return

    try:
        inspectors = await asyncio.to_thread(list_inspectors, district)
    except InspectorTaskError as exc:
        await _reply_or_edit(
            update,
            context,
            text=f"❌ {exc}",
            reply_markup=_district_picker_keyboard(CB_INSP_DISTRICT_PREFIX),
        )
        return
    except Exception as exc:
        logger.exception("Failed to list inspectors")
        await _reply_or_edit(
            update,
            context,
            text=f"❌ Inspektorlar o‘qilmadi:\n<code>{exc}</code>",
            reply_markup=_district_picker_keyboard(CB_INSP_DISTRICT_PREFIX),
        )
        return

    if not inspectors:
        await _reply_or_edit(
            update,
            context,
            text=(
                f"❌ <b>{district.name}</b> uchun inspektor topilmadi.\n"
                "Обобщение.xlsx ni yangilang."
            ),
            reply_markup=_district_picker_keyboard(CB_INSP_DISTRICT_PREFIX),
        )
        return

    packed = [(item.name, item.debtors_count) for item in inspectors]
    context.user_data[INSP_DISTRICT_CODE] = district.code
    context.user_data[INSP_LIST] = packed
    context.user_data[INSP_PAGE] = 0
    max_page = max(0, (len(packed) - 1) // INSP_PAGE_SIZE)
    await _reply_or_edit(
        update,
        context,
        text=_inspectors_list_text(
            district.name,
            total=len(packed),
            page=0,
            max_page=max_page,
        ),
        reply_markup=_inspectors_keyboard(packed, page=0),
    )


async def _show_inspectors_page(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    page: int,
) -> None:
    chat = update.effective_chat
    if chat is None:
        return

    packed = context.user_data.get(INSP_LIST)
    district_code = context.user_data.get(INSP_DISTRICT_CODE)
    if not isinstance(packed, list) or not district_code:
        await _start_inspector_flow(update, context)
        return

    max_page = max(0, (len(packed) - 1) // INSP_PAGE_SIZE)
    page = max(0, min(page, max_page))
    context.user_data[INSP_PAGE] = page
    district = get_district(str(district_code))
    title = district.name if district else str(district_code)
    await _reply_or_edit(
        update,
        context,
        text=_inspectors_list_text(
            title,
            total=len(packed),
            page=page,
            max_page=max_page,
        ),
        reply_markup=_inspectors_keyboard(packed, page=page),
    )


async def _send_inspector_task(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    index: int,
) -> None:
    from app.billing.inspector_tasks import (
        InspectorTaskError,
        build_inspector_task_xlsx,
        format_disconnect_task_message,
    )

    chat = update.effective_chat
    if chat is None:
        return

    packed = context.user_data.get(INSP_LIST)
    district_code = context.user_data.get(INSP_DISTRICT_CODE)
    if not isinstance(packed, list) or not district_code:
        await _start_inspector_flow(update, context)
        return
    if index < 0 or index >= len(packed):
        await context.bot.send_message(
            chat_id=chat.id,
            text="❌ Inspektor tanlovi eskirgan. Qayta tanlang.",
            reply_markup=_role_keyboard(_effective_user_id(update)),
        )
        return

    district = get_district(str(district_code))
    if district is None:
        await _start_inspector_flow(update, context)
        return

    inspector_name, _count = packed[index]
    op_id, _ = _begin_operation(context)
    progress = await context.bot.send_message(
        chat_id=chat.id,
        text=(
            f"⏳ Topshiriq tayyorlanmoqda…\n"
            f"👷 <b>{inspector_name}</b>"
        ),
        parse_mode=ParseMode.HTML,
        reply_markup=_active_keyboard(),
    )

    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp:
            tmp_path = Path(tmp.name)
        path, debtors_count = await asyncio.to_thread(
            build_inspector_task_xlsx,
            district,
            inspector_name,
            output_path=tmp_path,
        )
        if not _is_operation_current(context, op_id):
            return

        caption = format_disconnect_task_message(
            district=district,
            inspector=inspector_name,
            debtors_count=debtors_count,
        )
        safe_name = "".join(
            ch if ch.isalnum() or ch in ("-", "_") else "_"
            for ch in inspector_name
        )[:40]
        filename = f"topshiriq_{district.code}_{safe_name}.xlsx"
        await _send_document(
            chat_id=chat.id,
            context=context,
            path=path,
            filename=filename,
            caption=caption,
            reply_markup=_back_keyboard(),
            op_id=op_id,
        )
    except InspectorTaskError as exc:
        if _is_operation_current(context, op_id):
            await context.bot.send_message(
                chat_id=chat.id,
                text=f"❌ {exc}",
                reply_markup=_district_picker_keyboard(CB_INSP_DISTRICT_PREFIX),
            )
    except Exception as exc:
        logger.exception("Inspector task failed")
        if _is_operation_current(context, op_id):
            await context.bot.send_message(
                chat_id=chat.id,
                text=f"❌ Topshiriq xatosi:\n<code>{exc}</code>",
                parse_mode=ParseMode.HTML,
                reply_markup=_back_keyboard(),
            )
    finally:
        try:
            await progress.delete()
        except Exception:
            pass
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except Exception:
                pass


async def _show_super_hub(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    await _reply_or_edit(
        update,
        context,
        text=_super_hub_text(),
        reply_markup=_super_hub_keyboard(),
    )


async def _show_admin_users(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    *,
    page: int = 0,
) -> None:
    users = list_admin_users()
    await _reply_or_edit(
        update,
        context,
        text=_admin_users_list_text(page=page, total=len(users)),
        reply_markup=_admin_users_keyboard(page),
    )


async def _show_bot_users(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    *,
    page: int = 0,
) -> None:
    users = list_bot_users(exclude_admin_users=True)
    await _reply_or_edit(
        update,
        context,
        text=_bot_users_list_text(page=page, total=len(users)),
        reply_markup=_bot_users_keyboard(page),
    )


async def _super_revoke_admin(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    target_id: int,
) -> None:
    actor_id = _effective_user_id(update)
    if not is_super_admin(actor_id):
        await _reply_or_edit(
            update,
            context,
            text="⛔ Bu amal faqat bosh admin uchun.",
            reply_markup=_role_keyboard(actor_id),
        )
        return
    if actor_id is not None and int(target_id) == int(actor_id):
        await _reply_or_edit(
            update,
            context,
            text="⚠️ O‘zingizning huquqingizni olib tashlab bo‘lmaydi.",
            reply_markup=_admin_users_keyboard(0),
        )
        return

    record = revoke_admin(target_id)
    if record is None:
        text = "❌ Foydalanuvchi topilmadi."
    else:
        text = (
            f"❌ <b>{record.display_name}</b> dan Admin huquqi olib tashlandi.\n\n"
            + _admin_users_list_text(page=0, total=len(list_admin_users()))
        )
    await _reply_or_edit(
        update,
        context,
        text=text,
        reply_markup=_admin_users_keyboard(0),
    )


async def _super_restore_admin(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    target_id: int,
) -> None:
    actor_id = _effective_user_id(update)
    if not is_super_admin(actor_id):
        await _reply_or_edit(
            update,
            context,
            text="⛔ Bu amal faqat bosh admin uchun.",
            reply_markup=_role_keyboard(actor_id),
        )
        return

    record = restore_admin(target_id)
    if record is None:
        text = "❌ Foydalanuvchi topilmadi."
    else:
        text = (
            f"✅ <b>{record.display_name}</b> ga Admin huquqi qaytarildi.\n\n"
            + _admin_users_list_text(page=0, total=len(list_admin_users()))
        )
    await _reply_or_edit(
        update,
        context,
        text=text,
        reply_markup=_admin_users_keyboard(0),
    )


async def cmd_stop(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _do_stop(update, context)


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message is None:
        return
    _cancel_operations(context)
    user_id = _effective_user_id(update)
    _record_bot_from_update(update)
    await update.message.reply_text(
        _role_welcome_text(user_id),
        parse_mode=ParseMode.HTML,
        reply_markup=_role_keyboard(user_id),
    )
    if needs_super_admin_bootstrap() and not is_super_admin(user_id):
        await update.message.reply_text(
            "👑 Bosh adminni birinchi marta ulash uchun "
            "pastdagi <b>Telefonni ulash</b> tugmasini bosing.\n"
            "Faqat ruxsat etilgan raqam (+998 90 124 66 13) qabul qilinadi.",
            parse_mode=ParseMode.HTML,
            reply_markup=_super_admin_contact_keyboard(),
        )


async def cmd_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await cmd_start(update, context)


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message is None:
        return
    if not await _require_auth(update, context, CB_HELP):
        return
    await update.message.reply_text(
        _help_text(),
        parse_mode=ParseMode.HTML,
        reply_markup=_back_keyboard(),
    )


async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message is None:
        return
    if not await _require_auth(update, context, CB_STATUS):
        return
    await update.message.reply_text(
        _status_text(),
        parse_mode=ParseMode.HTML,
        reply_markup=_back_keyboard(),
    )


async def cmd_summary(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _require_auth(update, context, CB_SUMMARY):
        return
    await _send_report(update, context, _reports()["summary"], via_callback=False)


async def cmd_dashboard(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _require_auth(update, context, CB_DASHBOARD):
        return
    await _send_report(update, context, _reports()["dashboard"], via_callback=False)


async def cmd_both(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _require_auth(update, context, CB_BOTH):
        return
    reports = _reports()
    op_id, _ = _begin_operation(context)
    await _send_report(
        update, context, reports["summary"], via_callback=False, op_id=op_id
    )
    if not _is_operation_current(context, op_id):
        return
    await _send_report(
        update, context, reports["dashboard"], via_callback=False, op_id=op_id
    )


async def cmd_districts(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message is None:
        return
    if not await _require_auth(update, context, CB_DISTRICTS):
        return
    await update.message.reply_text(
        _districts_menu_text(),
        parse_mode=ParseMode.HTML,
        reply_markup=_districts_keyboard(),
    )


async def cmd_refresh(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _require_auth(update, context, CB_REFRESH):
        return
    if not await _require_super_admin_refresh(update, context):
        return
    await _do_refresh(update, context)


async def cmd_search(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _require_auth(update, context, CB_SEARCH):
        return
    await _start_consumer_search(update, context)


async def cmd_meter(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _require_auth(update, context, CB_METER_SEARCH):
        return
    await _start_meter_search(update, context)


async def cmd_change_password(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _require_auth(update, context, CB_CHANGE_PASSWORD):
        return
    await _start_change_password(update, context)


async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query is None or query.data is None:
        return

    data = query.data
    user_id = _effective_user_id(update)
    _record_bot_from_update(update)

    # Home / role selection — always available without password.
    if data == CB_MENU:
        await _answer_callback(query)
        _cancel_operations(context)
        await _reply_or_edit(
            update,
            context,
            text=_role_welcome_text(user_id),
            reply_markup=_role_keyboard(user_id),
        )
        return

    if data == CB_STOP:
        await _answer_callback(query)
        await _do_stop(update, context)
        return

    # Inspector flow does not require admin password.
    if data == CB_ROLE_INSPECTOR or data.startswith(
        (CB_INSP_DISTRICT_PREFIX, CB_INSP_PREFIX, CB_INSP_PAGE_PREFIX)
    ):
        await _answer_callback(query)
        await _execute_pending_action(update, context, data)
        return

    # Super-admin management — only for linked super admin, no shared bot password.
    if data == CB_ROLE_SUPER or data.startswith(
        (
            CB_ADMIN_USERS_PAGE_PREFIX,
            CB_BOT_USERS_PAGE_PREFIX,
            CB_ADMIN_REVOKE_PREFIX,
            CB_ADMIN_RESTORE_PREFIX,
            CB_ADMIN_USERS,
            CB_BOT_USERS,
        )
    ):
        if not is_super_admin(user_id):
            await _answer_callback(query)
            await _reply_or_edit(
                update,
                context,
                text="⛔ Bu bo‘lim faqat bosh admin uchun.",
                reply_markup=_role_keyboard(user_id),
            )
            return
        await _answer_callback(query)
        await _execute_pending_action(update, context, data)
        return

    # Billing refresh is super-admin only (even if somehow triggered).
    if data == CB_REFRESH:
        if not await _require_auth(update, context, data):
            return
        if not await _require_super_admin_refresh(update, context):
            return
        await _answer_callback(query)
        await _execute_pending_action(update, context, data)
        return

    # Admin role and all report actions require password (and not revoked).
    if not await _require_auth(update, context, data):
        return

    await _answer_callback(query)
    await _execute_pending_action(update, context, data)


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message is None or update.message.text is None:
        return

    text = update.message.text.strip()
    chat = update.effective_chat
    if chat is None:
        return

    # Password change flow
    change_step = context.user_data.get(AUTH_CHANGE_STEP)
    if change_step == "old":
        if text == get_bot_password():
            context.user_data[AUTH_CHANGE_STEP] = "new"
            await update.message.reply_text(
                "✅ Joriy parol to'g'ri.\n\nEndi <b>yangi parol</b>ni yuboring.",
                parse_mode=ParseMode.HTML,
                reply_markup=_active_keyboard(),
            )
        else:
            await update.message.reply_text(
                "❌ Noto'g'ri joriy parol. Qayta yuboring.",
                reply_markup=_active_keyboard(),
            )
        return

    if change_step == "new":
        if len(text) < 4:
            await update.message.reply_text(
                "❌ Yangi parol kamida 4 belgidan iborat bo'lsin.",
                reply_markup=_active_keyboard(),
            )
            return
        set_bot_password(text)
        context.user_data[AUTH_CHANGE_STEP] = None
        _mark_authenticated(context)
        await update.message.reply_text(
            "✅ Parol muvaffaqiyatli o‘zgartirildi.",
            reply_markup=_main_keyboard(_effective_user_id(update)),
        )
        return

    # Meter / consumer: waiting for district button, not text
    if context.user_data.get(METER_PICK_DISTRICT) and _is_authenticated(context):
        await update.message.reply_text(
            "🏙 Avval pastdagi tugmalardan <b>tumanni</b> tanlang.",
            parse_mode=ParseMode.HTML,
            reply_markup=_district_picker_keyboard(CB_METER_DISTRICT_PREFIX),
        )
        return

    if context.user_data.get(SEARCH_PICK_DISTRICT) and _is_authenticated(context):
        await update.message.reply_text(
            "🏙 Avval pastdagi tugmalardan <b>tumanni</b> tanlang.",
            parse_mode=ParseMode.HTML,
            reply_markup=_district_picker_keyboard(CB_SEARCH_DISTRICT_PREFIX),
        )
        return

    # Meter search mode (after auth + district)
    if context.user_data.get(METER_MODE) and _is_authenticated(context):
        await _run_meter_search(update, context, text)
        return

    # Consumer search mode (after auth)
    if context.user_data.get(SEARCH_MODE) and _is_authenticated(context):
        await _run_consumer_search(update, context, text)
        return

    # First-time auth
    if context.user_data.get(AUTH_AWAITING_PASSWORD):
        user_id = _effective_user_id(update)
        if is_admin_revoked(user_id):
            await _deny_revoked_admin(update, context)
            return
        if text == get_bot_password():
            pending = context.user_data.pop(AUTH_PENDING_ACTION, CB_MENU)
            _mark_authenticated(context)
            _record_admin_from_update(update)
            await update.message.reply_text("✅ Parol qabul qilindi.")
            await _execute_pending_action(update, context, pending)
        else:
            await update.message.reply_text(
                "❌ Noto‘g‘ri parol. Qayta yuboring.",
            )
        return

    user_id = _effective_user_id(update)
    _record_bot_from_update(update)
    await update.message.reply_text(
        _wrong_text_message(user_id),
        parse_mode=ParseMode.HTML,
        reply_markup=_role_keyboard(user_id),
    )


async def on_contact(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Bootstrap / re-link super admin by shared phone contact."""
    if update.message is None or update.message.contact is None:
        return
    user = update.effective_user
    contact = update.message.contact
    if user is None:
        return

    # Accept only the user's own contact card.
    if contact.user_id and int(contact.user_id) != int(user.id):
        await update.message.reply_text(
            "❌ Faqat o‘z telefon raqamingizni yuboring.",
            reply_markup=ReplyKeyboardRemove(),
        )
        return

    phone = contact.phone_number or ""
    linked = link_super_admin_by_phone(int(user.id), phone)
    if not linked:
        await update.message.reply_text(
            "❌ Bu raqam bosh admin sifatida ruxsat etilmagan.",
            reply_markup=ReplyKeyboardRemove(),
        )
        return

    record_admin_login(
        user_id=int(user.id),
        full_name=_user_full_name(user),
        username=user.username,
        phone=phone,
    )
    await update.message.reply_text(
        "✅ Telefon tasdiqlandi. Siz <b>bosh admin</b> sifatida ulandingiz.",
        parse_mode=ParseMode.HTML,
        reply_markup=ReplyKeyboardRemove(),
    )
    await update.message.reply_text(
        _role_welcome_text(int(user.id)),
        parse_mode=ParseMode.HTML,
        reply_markup=_role_keyboard(int(user.id)),
    )


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes

        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
        if handle:
            ctypes.windll.kernel32.CloseHandle(handle)
            return True
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    else:
        return True


def _pid_is_het_bot(pid: int) -> bool:
    """True only if the PID belongs to a running het_bot / telegram_bot process."""
    if not _pid_alive(pid):
        return False
    if sys.platform == "win32":
        try:
            import subprocess

            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            result = subprocess.run(
                ["wmic", "process", "where", f"ProcessId={pid}", "get", "CommandLine", "/value"],
                capture_output=True,
                text=True,
                timeout=10,
                creationflags=flags,
            )
            cmd = (result.stdout or "").lower()
            return "het_bot" in cmd or "telegram_bot" in cmd
        except Exception:
            return False
    try:
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()
        cmd = raw.decode("utf-8", errors="replace").replace("\x00", " ").lower()
        return "het_bot" in cmd or "telegram_bot" in cmd
    except Exception:
        return False


def _acquire_bot_lock() -> bool:
    """Ensure only one bot process polls Telegram."""
    current = os.getpid()
    if BOT_LOCK_FILE.exists():
        try:
            old_pid = int(BOT_LOCK_FILE.read_text(encoding="utf-8").strip())
        except ValueError:
            old_pid = 0
        if old_pid and old_pid != current and _pid_is_het_bot(old_pid):
            print("❌ Bot allaqachon ishlayapti!")
            print(f"   Jarayon PID: {old_pid}")
            print("   Task Manager → python.exe ni to‘xtating, keyin qayta urining.")
            return False
        if old_pid and old_pid != current:
            print(f"ℹ️ Eski lock topildi (PID {old_pid}) — yangi bot ishga tushiriladi.")
    _write_bot_lock()
    atexit.register(_remove_bot_lock)
    return True


def _write_bot_lock() -> None:
    BOT_LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    BOT_LOCK_FILE.write_text(str(os.getpid()), encoding="utf-8")


def _remove_bot_lock() -> None:
    try:
        if BOT_LOCK_FILE.exists() and BOT_LOCK_FILE.read_text(encoding="utf-8").strip() == str(os.getpid()):
            BOT_LOCK_FILE.unlink(missing_ok=True)
    except Exception:
        pass


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    err = context.error
    if isinstance(err, Conflict):
        logger.critical(
            "Telegram Conflict: boshqa bot jarayoni ishlayapti. "
            "Faqat bitta het_bot.py ishlashi kerak."
        )
        context.application.stop_running()
        return
    logger.exception("Bot handler error", exc_info=err)


def build_application(token: str) -> Application:
    request = HTTPXRequest(
        connect_timeout=60.0,
        read_timeout=300.0,
        write_timeout=300.0,
        pool_timeout=60.0,
    )
    app = (
        Application.builder()
        .token(token)
        .request(request)
        .get_updates_request(HTTPXRequest(connect_timeout=30.0, read_timeout=60.0))
        .build()
    )
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("menu", cmd_menu))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(CommandHandler("summary", cmd_summary))
    app.add_handler(CommandHandler("dashboard", cmd_dashboard))
    app.add_handler(CommandHandler("both", cmd_both))
    app.add_handler(CommandHandler("districts", cmd_districts))
    app.add_handler(CommandHandler("refresh", cmd_refresh))
    app.add_handler(CommandHandler("search", cmd_search))
    app.add_handler(CommandHandler("meter", cmd_meter))
    app.add_handler(CommandHandler("stop", cmd_stop))
    app.add_handler(CommandHandler("changepassword", cmd_change_password))
    app.add_handler(CallbackQueryHandler(on_callback))
    app.add_handler(MessageHandler(filters.CONTACT, on_contact))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    app.add_error_handler(on_error)
    return app


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
    )

    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        print("TELEGRAM_BOT_TOKEN .env faylida topilmadi.")
        print("Misolda: TELEGRAM_BOT_TOKEN=123456:ABC...")
        return 1

    # Ensure default password file exists for easy change later.
    if not PASSWORD_STORE.exists():
        set_bot_password(get_bot_password())

    if not _acquire_bot_lock():
        return 1

    print("Telegram bot ishga tushmoqda…", flush=True)
    print(f"Fayllar papkasi: {PROJECT_ROOT}")
    print(f"Parol fayli: {PASSWORD_STORE}")
    for report in _reports().values():
        mark = "OK" if report.path.exists() else "YO‘Q"
        size = ""
        if report.path.exists():
            size = f" ({report.path.stat().st_size / (1024 * 1024):.1f} MB)"
        print(f"  [{mark}] {report.filename}{size}")

    ready = sum(1 for d in TASHKENT_DISTRICTS if find_district_export(d) is not None)
    print(f"  Tumanlar Excel: {ready}/12")

    app = build_application(token)
    print(f"Menyu versiyasi: {MENU_VERSION}")
    print("Bot tayyor. Telegramda /start yuboring.")
    print("DIQQAT: faqat bitta bot jarayoni ishlashi kerak!", flush=True)
    try:
        app.run_polling(
            allowed_updates=Update.ALL_TYPES,
            drop_pending_updates=True,
        )
    except KeyboardInterrupt:
        print("\nBot to‘xtatildi.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
