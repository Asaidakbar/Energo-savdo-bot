"""Handle native ISigner / D-KEY authentication dialogs on Windows."""

from __future__ import annotations

import logging
import sys
import time

logger = logging.getLogger(__name__)

ISIGNER_TITLE_RE = r".*(D-KEY Authentication|isigner).*"
ISIGNER_PASSWORD_LABEL = "Enter D-KEY password:"


def handle_isigner_dialog(password: str, timeout: float = 120.0) -> bool:
    """
    Fill D-KEY password and click OK in the native ISigner window.

    Returns True when the dialog was handled, False on timeout.
    """
    if sys.platform != "win32":
        logger.warning("ISigner dialog automation is only supported on Windows.")
        return False

    deadline = time.monotonic() + timeout
    last_error: Exception | None = None

    while time.monotonic() < deadline:
        try:
            if _submit_isigner_password("uia", password):
                logger.info("ISigner dialog submitted.")
                return True
        except Exception as exc:
            last_error = exc

        try:
            if _submit_isigner_password("win32", password):
                logger.info("ISigner dialog submitted (win32 backend).")
                return True
        except Exception as exc:
            last_error = exc

        time.sleep(0.4)

    if last_error:
        logger.error("ISigner dialog not found: %s", last_error)
    return False


def _submit_isigner_password(backend: str, password: str) -> bool:
    try:
        from pywinauto import Application
    except ImportError as exc:
        msg = "Install pywinauto: pip install pywinauto"
        raise ImportError(msg) from exc

    app = Application(backend=backend).connect(title_re=ISIGNER_TITLE_RE, timeout=1)
    dialog = app.window(title_re=ISIGNER_TITLE_RE)
    dialog.wait("visible", timeout=2)

    password_field = _find_password_field(dialog)
    password_field.set_focus()
    password_field.set_edit_text(password)

    ok_button = dialog.child_window(title="OK", control_type="Button")
    if ok_button.exists(timeout=1):
        ok_button.click()
        return True

    dialog.child_window(title_re="^OK$").click()
    return True


def _find_password_field(dialog: object) -> object:
    for control_type in ("Edit", "ComboBox"):
        for field in dialog.descendants(control_type=control_type):  # type: ignore[attr-defined]
            return field

    for field in dialog.descendants():  # type: ignore[attr-defined]
        name = getattr(field, "window_text", lambda: "")()
        if ISIGNER_PASSWORD_LABEL.lower() in str(name).lower():
            siblings = field.parent().children()  # type: ignore[attr-defined]
            for sibling in siblings:
                if sibling.friendly_class_name() in {"Edit", "ComboBox"}:
                    return sibling

    msg = "ISigner password field not found"
    raise RuntimeError(msg)


def watch_isigner_dialog(password: str, timeout: float = 180.0) -> bool:
    """Blocking helper used by the login flow."""
    print("Ожидание окна ISigner (D-KEY)...")
    handled = handle_isigner_dialog(password, timeout=timeout)
    if not handled:
        print("Окно ISigner не найдено. Введите пароль D-KEY вручную.")
    return handled
