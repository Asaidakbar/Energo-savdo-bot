"""Tests for Telegram bot helpers (no network)."""

from __future__ import annotations

from pathlib import Path

from app.billing.districts import TASHKENT_DISTRICTS
from app.telegram_bot import (
    CB_CHANGE_PASSWORD,
    CB_DISTRICT_PREFIX,
    CB_DISTRICTS,
    CB_METER_SEARCH,
    CB_MENU,
    CB_REFRESH,
    CB_ROLE_INSPECTOR,
    CB_ROLE_SUPER,
    CB_SEARCH,
    CB_STOP,
    DEFAULT_PASSWORD,
    MENU_VERSION,
    RefreshInfo,
    _active_keyboard,
    _admin_users_keyboard,
    _districts_keyboard,
    _format_datetime,
    _help_text,
    _main_keyboard,
    _refresh_result_text,
    _reports,
    _role_keyboard,
    _role_welcome_text,
    _status_text,
    _welcome_text,
    find_district_export,
    get_bot_password,
    set_bot_password,
)


def test_reports_paths_point_to_xlsx() -> None:
    reports = _reports()
    assert "summary" in reports
    assert "dashboard" in reports
    assert reports["summary"].filename.endswith(".xlsx")
    assert reports["dashboard"].filename.endswith(".xlsx")
    assert reports["summary"].send_as.endswith(".xlsx")


def test_welcome_and_help_not_empty() -> None:
    assert "HET" in _welcome_text()
    assert MENU_VERSION in _welcome_text()
    assert "/start" in _help_text()
    assert "/refresh" in _help_text()
    assert "Tumanlar" in _welcome_text()
    assert "parol" in _welcome_text().lower()
    assert "Holat" in _status_text() or "holati" in _status_text().lower()
    assert "Inspektor" in _role_welcome_text()
    assert "Inspektor" in _help_text()


def test_main_keyboard_has_new_buttons() -> None:
    markup = _main_keyboard()
    flat = [btn.callback_data for row in markup.inline_keyboard for btn in row]
    assert "file:summary" in flat
    assert "file:dashboard" in flat
    assert "file:both" in flat
    assert CB_DISTRICTS in flat
    assert CB_CHANGE_PASSWORD in flat
    assert CB_SEARCH in flat
    assert CB_METER_SEARCH in flat
    assert CB_ROLE_INSPECTOR in flat
    assert CB_REFRESH not in flat


def test_main_keyboard_refresh_only_for_super_admin(monkeypatch) -> None:
    monkeypatch.setattr("app.telegram_bot.is_super_admin", lambda user_id: user_id == 9)
    markup = _main_keyboard(9)
    flat = [btn.callback_data for row in markup.inline_keyboard for btn in row]
    assert CB_REFRESH in flat
    assert CB_REFRESH not in [
        btn.callback_data for row in _main_keyboard(1).inline_keyboard for btn in row
    ]


def test_role_keyboard_has_inspector_and_admin() -> None:
    markup = _role_keyboard()
    flat = [btn.callback_data for row in markup.inline_keyboard for btn in row]
    assert CB_ROLE_INSPECTOR in flat
    assert "role:admin" in flat
    assert CB_ROLE_SUPER not in flat


def test_role_keyboard_shows_super_for_super_admin(monkeypatch) -> None:
    monkeypatch.setattr("app.telegram_bot.is_super_admin", lambda user_id: user_id == 7)
    markup = _role_keyboard(7)
    flat = [btn.callback_data for row in markup.inline_keyboard for btn in row]
    labels = [btn.text for row in markup.inline_keyboard for btn in row]
    assert CB_ROLE_SUPER in flat
    assert any("Adminlarni boshqarish" in text for text in labels)
    assert "Adminlarni boshqarish" in _role_welcome_text(7)


def test_admin_users_keyboard_has_home() -> None:
    markup = _admin_users_keyboard(0)
    flat = [btn.callback_data for row in markup.inline_keyboard for btn in row]
    assert CB_MENU in flat
    assert CB_ROLE_SUPER in flat


def test_super_hub_and_bot_users_keyboard() -> None:
    from app.telegram_bot import _bot_users_keyboard, _super_hub_keyboard

    hub = _super_hub_keyboard()
    hub_flat = [btn.callback_data for row in hub.inline_keyboard for btn in row]
    assert "super:admins" in hub_flat
    assert "super:bot_users" in hub_flat

    bot_kb = _bot_users_keyboard(0)
    bot_flat = [btn.callback_data for row in bot_kb.inline_keyboard for btn in row]
    assert CB_ROLE_SUPER in bot_flat
    assert CB_MENU in bot_flat


def test_wrong_text_message_shows_start() -> None:
    from app.telegram_bot import _wrong_text_message

    text = _wrong_text_message()
    assert "Noto‘g‘ri xabar" in text
    assert "Inspektor" in text


def test_inspectors_keyboard_next_page_label_is_clear() -> None:
    from app.telegram_bot import _inspectors_keyboard

    inspectors = [(f"INS-{i}", i) for i in range(15)]
    markup = _inspectors_keyboard(inspectors, page=0)
    labels = [btn.text for row in markup.inline_keyboard for btn in row]
    assert any("Keyingi sahifaga o'tish" in text for text in labels)
    assert any("➡️" in text for text in labels)


def test_inspectors_list_text_includes_page_info() -> None:
    from app.telegram_bot import _inspectors_list_text

    text = _inspectors_list_text("UCHTEPA TET", total=25, page=1, max_page=2)
    assert "Sahifa: <b>2</b> / <b>3</b>" in text
    assert "Keyingi sahifaga o'tish" in text


def test_active_keyboard_has_stop() -> None:
    markup = _active_keyboard()
    flat = [btn.callback_data for row in markup.inline_keyboard for btn in row]
    assert CB_STOP in flat
    assert CB_MENU in flat


def test_districts_keyboard_has_all_12() -> None:
    markup = _districts_keyboard()
    flat = [btn.callback_data for row in markup.inline_keyboard for btn in row]
    district_cbs = [cb for cb in flat if cb and cb.startswith(CB_DISTRICT_PREFIX)]
    assert len(district_cbs) == 12
    for district in TASHKENT_DISTRICTS:
        assert f"{CB_DISTRICT_PREFIX}{district.code}" in district_cbs


def test_meter_district_picker_has_all_12() -> None:
    from app.telegram_bot import CB_METER_DISTRICT_PREFIX, _district_picker_keyboard

    markup = _district_picker_keyboard(CB_METER_DISTRICT_PREFIX)
    flat = [btn.callback_data for row in markup.inline_keyboard for btn in row]
    district_cbs = [cb for cb in flat if cb and cb.startswith(CB_METER_DISTRICT_PREFIX)]
    assert len(district_cbs) == 12


def test_find_district_export_returns_none_or_path() -> None:
    district = TASHKENT_DISTRICTS[0]
    path = find_district_export(district)
    assert path is None or path.suffix.lower() == ".xlsx"


def test_refresh_result_text_shows_file_checks() -> None:
    info = RefreshInfo(
        code=0,
        finished_at=None,
        districts_ok=12,
        districts_failed=0,
        summary_updated=True,
        dashboard_updated=True,
    )
    text = _refresh_result_text(info)
    assert "muvaffaqiyatli" in text.lower()
    assert "Обобщение" in text
    assert "Дашборд" in text


def test_format_datetime_handles_none() -> None:
    assert _format_datetime(None) == "—"


def test_password_default_and_change(tmp_path: Path, monkeypatch) -> None:
    store = tmp_path / "bot_password.txt"
    monkeypatch.setattr("app.telegram_bot.PASSWORD_STORE", store)
    monkeypatch.delenv("TELEGRAM_BOT_PASSWORD", raising=False)

    assert get_bot_password() == DEFAULT_PASSWORD
    set_bot_password("2222")
    assert store.read_text(encoding="utf-8").strip() == "2222"
    assert get_bot_password() == "2222"
