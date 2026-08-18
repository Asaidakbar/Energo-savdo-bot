"""Tests for admin access registry."""

from __future__ import annotations

from pathlib import Path

from app.admin_access import (
    get_admin_user,
    is_admin_revoked,
    is_super_admin,
    link_super_admin_by_phone,
    list_admin_users,
    needs_super_admin_bootstrap,
    normalize_phone,
    record_admin_login,
    restore_admin,
    revoke_admin,
)


def test_normalize_phone_variants() -> None:
    assert normalize_phone("+998 90 124 66 13") == "+998901246613"
    assert normalize_phone("998901246613") == "+998901246613"
    assert normalize_phone("901246613") == "+998901246613"


def test_record_revoke_restore(tmp_path: Path, monkeypatch) -> None:
    store = tmp_path / "admin_access.json"
    monkeypatch.delenv("SUPER_ADMIN_USER_ID", raising=False)
    monkeypatch.delenv("SUPER_ADMIN_PHONE", raising=False)

    record_admin_login(
        user_id=101,
        full_name="Test User",
        username="tester",
        path=store,
    )
    assert not is_admin_revoked(101, path=store)
    assert len(list_admin_users(path=store)) == 1

    revoked = revoke_admin(101, path=store)
    assert revoked is not None
    assert revoked.is_revoked
    assert is_admin_revoked(101, path=store)

    restored = restore_admin(101, path=store)
    assert restored is not None
    assert not restored.is_revoked
    assert not is_admin_revoked(101, path=store)


def test_super_admin_link_by_phone(tmp_path: Path, monkeypatch) -> None:
    store = tmp_path / "admin_access.json"
    monkeypatch.setenv("SUPER_ADMIN_PHONE", "+998901246613")
    monkeypatch.delenv("SUPER_ADMIN_USER_ID", raising=False)

    assert needs_super_admin_bootstrap(path=store)
    assert not is_super_admin(55, path=store)

    assert link_super_admin_by_phone(55, "90 124 66 13", path=store)
    assert is_super_admin(55, path=store)
    assert not needs_super_admin_bootstrap(path=store)
    assert not link_super_admin_by_phone(56, "+998901111111", path=store)


def test_super_admin_not_considered_revoked(tmp_path: Path, monkeypatch) -> None:
    store = tmp_path / "admin_access.json"
    monkeypatch.setenv("SUPER_ADMIN_USER_ID", "77")
    record_admin_login(user_id=77, full_name="Boss", path=store)
    revoke_admin(77, path=store)
    assert get_admin_user(77, path=store) is not None
    assert get_admin_user(77, path=store).is_revoked  # type: ignore[union-attr]
    assert not is_admin_revoked(77, path=store)


def test_bot_users_exclude_admins(tmp_path: Path, monkeypatch) -> None:
    from app.admin_access import list_bot_users, record_bot_user

    store = tmp_path / "admin_access.json"
    monkeypatch.delenv("SUPER_ADMIN_USER_ID", raising=False)
    record_bot_user(user_id=1, full_name="Inspector", username="ins", path=store)
    record_bot_user(user_id=2, full_name="AdminGuy", username="adm", path=store)
    record_admin_login(user_id=2, full_name="AdminGuy", username="adm", path=store)

    all_users = list_bot_users(path=store)
    only_others = list_bot_users(exclude_admin_users=True, path=store)
    assert {u.user_id for u in all_users} == {1, 2}
    assert {u.user_id for u in only_others} == {1}
