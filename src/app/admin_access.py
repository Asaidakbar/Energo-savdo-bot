"""Persistent admin access registry for the Telegram bot."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock

DEFAULT_SUPER_ADMIN_PHONE = "+998901246613"
DEFAULT_STORE_PATH = Path(__file__).resolve().parents[2] / "data" / "admin_access.json"

_lock = Lock()


@dataclass(frozen=True, slots=True)
class BotUserRecord:
    user_id: int
    full_name: str
    username: str | None
    first_seen_at: str
    last_seen_at: str

    @property
    def display_name(self) -> str:
        if self.username:
            return f"{self.full_name} (@{self.username})"
        return self.full_name or f"id:{self.user_id}"


@dataclass(frozen=True, slots=True)
class AdminUserRecord:
    user_id: int
    full_name: str
    username: str | None
    phone: str | None
    status: str  # active | revoked
    first_admin_at: str
    last_admin_at: str

    @property
    def is_revoked(self) -> bool:
        return self.status == "revoked"

    @property
    def display_name(self) -> str:
        if self.username:
            return f"{self.full_name} (@{self.username})"
        return self.full_name or f"id:{self.user_id}"


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().replace(microsecond=0).isoformat()


def normalize_phone(raw: str | None) -> str:
    """Normalize phone to +998XXXXXXXXX when possible."""
    if not raw:
        return ""
    digits = re.sub(r"\D+", "", str(raw))
    if not digits:
        return ""
    if digits.startswith("998") and len(digits) == 12:
        return f"+{digits}"
    if len(digits) == 9:
        return f"+998{digits}"
    if len(digits) == 12 and digits.startswith("998"):
        return f"+{digits}"
    if digits.startswith("0") and len(digits) == 10:
        return f"+998{digits[1:]}"
    return f"+{digits}" if not str(raw).strip().startswith("+") else f"+{digits}"


def get_super_admin_phones() -> list[str]:
    raw = os.environ.get("SUPER_ADMIN_PHONE", DEFAULT_SUPER_ADMIN_PHONE)
    phones: list[str] = []
    for part in str(raw).split(","):
        phone = normalize_phone(part)
        if phone and phone not in phones:
            phones.append(phone)
    return phones


def get_configured_super_admin_user_ids() -> set[int]:
    raw = os.environ.get("SUPER_ADMIN_USER_ID", "").strip()
    ids: set[int] = set()
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            ids.add(int(part))
        except ValueError:
            continue
    return ids


def _store_path(path: Path | None = None) -> Path:
    return path or DEFAULT_STORE_PATH


def _empty_store() -> dict:
    return {"super_admin_ids": [], "users": {}, "bot_users": {}}


def _load_store(path: Path | None = None) -> dict:
    store_file = _store_path(path)
    if not store_file.exists():
        return _empty_store()
    try:
        data = json.loads(store_file.read_text(encoding="utf-8"))
    except Exception:
        return _empty_store()
    if not isinstance(data, dict):
        return _empty_store()
    users = data.get("users")
    if not isinstance(users, dict):
        users = {}
    bot_users = data.get("bot_users")
    if not isinstance(bot_users, dict):
        bot_users = {}
    super_ids = data.get("super_admin_ids")
    if not isinstance(super_ids, list):
        super_ids = []
    cleaned_ids: list[int] = []
    for item in super_ids:
        try:
            cleaned_ids.append(int(item))
        except (TypeError, ValueError):
            continue
    return {
        "super_admin_ids": cleaned_ids,
        "users": users,
        "bot_users": bot_users,
    }


def _save_store(data: dict, path: Path | None = None) -> None:
    store_file = _store_path(path)
    store_file.parent.mkdir(parents=True, exist_ok=True)
    store_file.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def list_super_admin_ids(*, path: Path | None = None) -> set[int]:
    with _lock:
        data = _load_store(path)
        return set(data["super_admin_ids"]) | get_configured_super_admin_user_ids()


def is_super_admin(user_id: int | None, *, path: Path | None = None) -> bool:
    if user_id is None:
        return False
    return int(user_id) in list_super_admin_ids(path=path)


def needs_super_admin_bootstrap(*, path: Path | None = None) -> bool:
    """True until at least one super-admin Telegram id is known."""
    if get_configured_super_admin_user_ids():
        return False
    if not get_super_admin_phones():
        return False
    with _lock:
        data = _load_store(path)
        return not data["super_admin_ids"]


def link_super_admin_by_phone(
    user_id: int,
    phone: str,
    *,
    path: Path | None = None,
) -> bool:
    """Link Telegram user as super admin when phone matches configured list."""
    normalized = normalize_phone(phone)
    if normalized not in get_super_admin_phones():
        return False
    with _lock:
        data = _load_store(path)
        if int(user_id) not in data["super_admin_ids"]:
            data["super_admin_ids"].append(int(user_id))
            _save_store(data, path)
    return True


def _record_from_dict(user_id: int, raw: dict) -> AdminUserRecord:
    return AdminUserRecord(
        user_id=int(user_id),
        full_name=str(raw.get("full_name") or f"id:{user_id}"),
        username=(str(raw["username"]) if raw.get("username") else None),
        phone=(str(raw["phone"]) if raw.get("phone") else None),
        status=str(raw.get("status") or "active"),
        first_admin_at=str(raw.get("first_admin_at") or _now_iso()),
        last_admin_at=str(raw.get("last_admin_at") or _now_iso()),
    )


def record_admin_login(
    *,
    user_id: int,
    full_name: str,
    username: str | None = None,
    phone: str | None = None,
    path: Path | None = None,
) -> AdminUserRecord:
    """Remember a user who successfully entered Admin (hisobotlar)."""
    now = _now_iso()
    with _lock:
        data = _load_store(path)
        key = str(int(user_id))
        existing = data["users"].get(key, {})
        if not isinstance(existing, dict):
            existing = {}
        status = str(existing.get("status") or "active")
        first_at = str(existing.get("first_admin_at") or now)
        record = {
            "user_id": int(user_id),
            "full_name": full_name or existing.get("full_name") or f"id:{user_id}",
            "username": username or existing.get("username"),
            "phone": normalize_phone(phone) or existing.get("phone"),
            "status": status if status in {"active", "revoked"} else "active",
            "first_admin_at": first_at,
            "last_admin_at": now,
        }
        data["users"][key] = record
        _save_store(data, path)
        return _record_from_dict(user_id, record)


def get_admin_user(user_id: int, *, path: Path | None = None) -> AdminUserRecord | None:
    with _lock:
        data = _load_store(path)
        raw = data["users"].get(str(int(user_id)))
        if not isinstance(raw, dict):
            return None
        return _record_from_dict(user_id, raw)


def is_admin_revoked(user_id: int | None, *, path: Path | None = None) -> bool:
    if user_id is None:
        return False
    if is_super_admin(user_id, path=path):
        return False
    record = get_admin_user(int(user_id), path=path)
    return bool(record and record.is_revoked)


def set_admin_status(
    user_id: int,
    status: str,
    *,
    path: Path | None = None,
) -> AdminUserRecord | None:
    if status not in {"active", "revoked"}:
        raise ValueError(f"Unsupported status: {status}")
    with _lock:
        data = _load_store(path)
        key = str(int(user_id))
        raw = data["users"].get(key)
        if not isinstance(raw, dict):
            return None
        raw["status"] = status
        raw["last_admin_at"] = _now_iso()
        data["users"][key] = raw
        _save_store(data, path)
        return _record_from_dict(user_id, raw)


def revoke_admin(user_id: int, *, path: Path | None = None) -> AdminUserRecord | None:
    return set_admin_status(user_id, "revoked", path=path)


def restore_admin(user_id: int, *, path: Path | None = None) -> AdminUserRecord | None:
    return set_admin_status(user_id, "active", path=path)


def list_admin_users(*, path: Path | None = None) -> list[AdminUserRecord]:
    with _lock:
        data = _load_store(path)
        records = [
            _record_from_dict(int(user_id), raw)
            for user_id, raw in data["users"].items()
            if isinstance(raw, dict)
        ]
    records.sort(key=lambda item: item.last_admin_at, reverse=True)
    return records


def _bot_record_from_dict(user_id: int, raw: dict) -> BotUserRecord:
    return BotUserRecord(
        user_id=int(user_id),
        full_name=str(raw.get("full_name") or f"id:{user_id}"),
        username=(str(raw["username"]) if raw.get("username") else None),
        first_seen_at=str(raw.get("first_seen_at") or _now_iso()),
        last_seen_at=str(raw.get("last_seen_at") or _now_iso()),
    )


def record_bot_user(
    *,
    user_id: int,
    full_name: str,
    username: str | None = None,
    path: Path | None = None,
) -> BotUserRecord:
    """Remember anyone who interacted with the bot."""
    now = _now_iso()
    with _lock:
        data = _load_store(path)
        key = str(int(user_id))
        existing = data["bot_users"].get(key, {})
        if not isinstance(existing, dict):
            existing = {}
        record = {
            "user_id": int(user_id),
            "full_name": full_name or existing.get("full_name") or f"id:{user_id}",
            "username": username or existing.get("username"),
            "first_seen_at": str(existing.get("first_seen_at") or now),
            "last_seen_at": now,
        }
        data["bot_users"][key] = record
        _save_store(data, path)
        return _bot_record_from_dict(user_id, record)


def list_bot_users(
    *,
    exclude_admin_users: bool = False,
    path: Path | None = None,
) -> list[BotUserRecord]:
    with _lock:
        data = _load_store(path)
        admin_ids = set()
        if exclude_admin_users:
            admin_ids = {
                int(user_id)
                for user_id, raw in data["users"].items()
                if isinstance(raw, dict)
            }
        records = [
            _bot_record_from_dict(int(user_id), raw)
            for user_id, raw in data["bot_users"].items()
            if isinstance(raw, dict) and int(user_id) not in admin_ids
        ]
    records.sort(key=lambda item: item.last_seen_at, reverse=True)
    return records
