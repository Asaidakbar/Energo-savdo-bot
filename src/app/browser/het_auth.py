"""Automated login flow for het.xdevs.uz billing system."""

from __future__ import annotations

import logging
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlparse

from app.browser.cdp import DEFAULT_CDP_PORT, ChromeCDP
from app.browser.isigner import watch_isigner_dialog

if TYPE_CHECKING:
    from playwright.sync_api import Browser, Locator, Page, Playwright

logger = logging.getLogger(__name__)

DEFAULT_SIGN_IN_URL = "https://het.xdevs.uz/sign-in?redirectURL=%2F"
DEFAULT_HOME_PATH = "/home"
EDS_KEY_DIALOG_TEXT = "Выберите ключ"
EDS_KEY_LABEL_TEXT = "Ключ ЭЦП"
EDS_CONFIRM_TEXT = "Подтвердить"
EDS_SELECT_ATTEMPTS = 4


@dataclass
class HetCredentials:
    sign_in_url: str
    login: str
    password: str
    dkey_password: str

    @classmethod
    def from_env(cls) -> HetCredentials:
        login = os.environ.get("HET_LOGIN", "").strip()
        password = os.environ.get("HET_PASSWORD", "").strip()
        dkey_password = os.environ.get("HET_DKEY_PASSWORD", "").strip()
        sign_in_url = os.environ.get("HET_SIGN_IN_URL", DEFAULT_SIGN_IN_URL).strip()

        missing = [
            name
            for name, value in (
                ("HET_LOGIN", login),
                ("HET_PASSWORD", password),
                ("HET_DKEY_PASSWORD", dkey_password),
            )
            if not value
        ]
        if missing:
            msg = f"Missing environment variables: {', '.join(missing)}"
            raise ValueError(msg)

        return cls(
            sign_in_url=sign_in_url,
            login=login,
            password=password,
            dkey_password=dkey_password,
        )


def connect_browser(port: int = DEFAULT_CDP_PORT) -> tuple[Browser, Playwright, ChromeCDP]:
    """Connect Playwright to an existing Chrome CDP session or launch a new one."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        msg = "Install playwright: pip install playwright"
        raise ImportError(msg) from exc

    launcher = ChromeCDP(port=port)
    try:
        launcher.wait_until_ready(timeout=3)
        print(f"Подключение к Chrome CDP: {launcher.cdp_url}")
    except TimeoutError:
        print("Chrome CDP не найден, запускаю новый Chrome...")
        launcher.start()

    playwright = sync_playwright().start()
    browser = playwright.chromium.connect_over_cdp(launcher.cdp_url)
    return browser, playwright, launcher


def get_active_page(browser: Browser) -> Page:
    """Return the most recently opened page in the connected browser."""
    if not browser.contexts:
        return browser.new_context().new_page()

    context = browser.contexts[0]
    if not context.pages:
        return context.new_page()

    return context.pages[-1]


def ensure_authenticated(*, port: int = DEFAULT_CDP_PORT) -> None:
    """Log in only when the billing session is not already active."""
    browser, playwright, _launcher = connect_browser(port=port)
    try:
        page = get_active_page(browser)
        if is_authenticated_session(page):
            print("Сессия активна — вход не требуется.")
            return

        creds = HetCredentials.from_env()
        _run_login_flow(page, creds, wait_for_home=True)
        print("Вход выполнен успешно.")
    finally:
        playwright.stop()


def login_to_het(
    credentials: HetCredentials | None = None,
    *,
    port: int = DEFAULT_CDP_PORT,
    wait_for_home: bool = True,
) -> Page:
    """Run full login: credentials -> ISigner -> last EDS key -> billing home."""
    creds = credentials or HetCredentials.from_env()
    browser, playwright, _launcher = connect_browser(port=port)

    try:
        page = get_active_page(browser)
        return _run_login_flow(page, creds, wait_for_home=wait_for_home)
    except Exception:
        playwright.stop()
        raise


def _run_login_flow(page: Page, creds: HetCredentials, *, wait_for_home: bool) -> Page:
    isigner_result: dict[str, bool] = {"ok": False}

    def _isigner_worker() -> None:
        isigner_result["ok"] = watch_isigner_dialog(creds.dkey_password)

    print(f"Открываю страницу входа: {creds.sign_in_url}")
    page.goto(creds.sign_in_url, wait_until="domcontentloaded")
    page.bring_to_front()
    page.wait_for_timeout(1500)

    if is_on_home_page(page):
        print("Уже авторизован — главная страница биллинга открыта.")
        return page

    isigner_thread = threading.Thread(target=_isigner_worker, daemon=True)
    isigner_thread.start()

    print("Ввожу логин и пароль...")
    _fill_sign_in_form(page, creds.login, creds.password)

    print("Нажимаю «Войти»...")
    page.locator("button").filter(has_text="Войти").last.click()

    isigner_thread.join(timeout=180)
    if not isigner_result["ok"]:
        print("Продолжаю — возможно, ISigner уже был пройден ранее.")

    print("Ожидаю окно выбора ключа ЭЦП...")
    _wait_for_eds_key_modal(page)
    print("Выбираю последний ключ ЭЦП...")
    _select_last_eds_key(page)

    if wait_for_home:
        print("Ожидаю главную страницу биллинга...")
        try:
            page.wait_for_url(f"**{DEFAULT_HOME_PATH}**", timeout=120_000)
        except Exception:
            if not is_on_home_page(page):
                _save_debug_artifact(page, "login_home_timeout")
                raise
        print(f"Готово: {page.url}")

    return page


def _save_debug_artifact(page: Page, name: str) -> None:
    debug_dir = Path("data/debug")
    debug_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    screenshot_path = debug_dir / f"{name}_{stamp}.png"
    try:
        page.screenshot(path=str(screenshot_path), full_page=True)
        logger.warning("Saved debug screenshot: %s", screenshot_path)
        print(f"Сохранён скриншот для отладки: {screenshot_path}")
    except Exception as exc:
        logger.warning("Failed to save debug screenshot: %s", exc)


def _fill_sign_in_form(page: Page, login: str, password: str) -> None:
    page.locator('[formcontrolname="login"] input').wait_for(timeout=30_000)
    page.locator('[formcontrolname="login"] input').fill(login)
    page.locator('[formcontrolname="password"] input').fill(password)


def _wait_for_eds_key_modal(page: Page, timeout: float = 120.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if _eds_key_modal_visible(page):
            page.wait_for_timeout(800)
            return
        page.wait_for_timeout(400)

    _log_eds_debug_state(page)
    _save_debug_artifact(page, "eds_key_modal_timeout")
    msg = "Модальное окно «Выберите ключ» не появилось"
    raise RuntimeError(msg)


def _eds_key_modal_visible(page: Page) -> bool:
    return bool(
        page.evaluate(
            """() => {
                const isVisible = (node) => {
                    if (!node) return false;
                    const style = window.getComputedStyle(node);
                    if (style.display === 'none' || style.visibility === 'hidden' || Number(style.opacity) === 0) {
                        return false;
                    }
                    const rect = node.getBoundingClientRect();
                    return rect.width > 40 && rect.height > 40;
                };
                const nodes = [
                    ...document.querySelectorAll(
                        'mat-dialog-container, .mat-mdc-dialog-container, .ant-modal, .ant-modal-content, .cdk-overlay-pane, [role="dialog"]'
                    ),
                ];
                return nodes.some((node) => {
                    const text = node.innerText || '';
                    return isVisible(node)
                        && text.includes('Выберите ключ')
                        && text.includes('Ключ ЭЦП');
                });
            }"""
        )
    )


def _log_eds_debug_state(page: Page) -> None:
    try:
        state = page.evaluate(
            """() => {
                const body = document.body?.innerText || '';
                return {
                    hasChooseKey: body.includes('Выберите ключ'),
                    hasKeyLabel: body.includes('Ключ ЭЦП'),
                    hasSignIn: body.includes('Вход в систему'),
                    antSelects: document.querySelectorAll('.ant-select').length,
                    matSelects: document.querySelectorAll('mat-select').length,
                    antDropdowns: document.querySelectorAll('.ant-select-dropdown').length,
                    matOptions: document.querySelectorAll('mat-option').length,
                };
            }"""
        )
        logger.warning("EDS debug state: %s", state)
        print(f"Состояние страницы при ошибке: {state}")
    except Exception as exc:
        logger.warning("Failed to collect EDS debug state: %s", exc)


def _select_last_eds_key(page: Page) -> None:
    if not _eds_key_modal_visible(page):
        _wait_for_eds_key_modal(page)

    last_error: Exception | None = None
    for attempt in range(1, EDS_SELECT_ATTEMPTS + 1):
        try:
            print(f"Попытка выбора ключа ЭЦП: {attempt}/{EDS_SELECT_ATTEMPTS}")
            _open_eds_key_dropdown(page)
            key_name = _pick_last_eds_key_option(page)
            print(f"Выбран ключ: {key_name}")
            page.wait_for_timeout(800)
            _confirm_eds_key(page)
            return
        except Exception as exc:
            last_error = exc
            logger.warning("EDS key selection attempt %s failed: %s", attempt, exc)
            page.wait_for_timeout(800)

    _log_eds_debug_state(page)
    _save_debug_artifact(page, "eds_key_select_failed")
    msg = f"Не удалось выбрать ключ ЭЦП после {EDS_SELECT_ATTEMPTS} попыток"
    raise RuntimeError(msg) from last_error


def _eds_key_modal(page: Page) -> Locator:
    return page.locator(
        "mat-dialog-container, .mat-mdc-dialog-container, .ant-modal, .ant-modal-content, .cdk-overlay-pane, [role='dialog']"
    ).filter(has_text=EDS_KEY_DIALOG_TEXT).last


def _open_eds_key_dropdown(page: Page) -> None:
    if _eds_key_options_visible(page):
        return

    modal = _eds_key_modal(page)
    triggers = [
        modal.locator(".ant-select-arrow").last,
        modal.locator("nz-select .ant-select-arrow").last,
        modal.locator(".ant-select .ant-select-selector").last,
        modal.locator(".ant-select-selector").last,
        modal.locator("mat-select .mat-mdc-select-arrow").first,
        modal.locator("mat-select .mat-mdc-select-trigger").first,
        modal.locator("mat-select").first,
        page.get_by_text(EDS_KEY_LABEL_TEXT, exact=False).locator(
            "xpath=ancestor::*[contains(@class,'ant-select') or contains(@class,'select')][1]"
            "//span[contains(@class,'ant-select-arrow') or contains(@class,'mat-mdc-select-arrow')]"
        ),
        page.locator(".ant-select").filter(has_text=EDS_KEY_LABEL_TEXT).locator(".ant-select-arrow").first,
        page.locator(".ant-select-arrow").last,
        page.locator(".ant-select-selector").last,
    ]

    for trigger in triggers:
        if trigger.count() == 0:
            continue
        try:
            trigger.scroll_into_view_if_needed(timeout=3000)
            trigger.click(timeout=5000)
            page.wait_for_timeout(700)
            if _eds_key_options_visible(page):
                return
        except Exception as exc:
            logger.debug("EDS dropdown trigger click failed: %s", exc)

    if _open_eds_key_dropdown_js(page):
        page.wait_for_timeout(700)
        if _eds_key_options_visible(page):
            return

    if _open_eds_key_dropdown_keyboard(page):
        page.wait_for_timeout(700)
        if _eds_key_options_visible(page):
            return

    msg = "Не удалось открыть выпадающий список ключей ЭЦП"
    raise RuntimeError(msg)


def _open_eds_key_dropdown_js(page: Page) -> bool:
    return bool(
        page.evaluate(
            """() => {
                const modal = [...document.querySelectorAll(
                    'mat-dialog-container, .mat-mdc-dialog-container, .ant-modal, .ant-modal-content, .cdk-overlay-pane, [role="dialog"]'
                )].find((node) => {
                    const text = node.innerText || '';
                    return text.includes('Выберите ключ') && text.includes('Ключ ЭЦП');
                });
                if (!modal) return false;

                const select = modal.querySelector('nz-select, .ant-select, mat-select, [class*="select"]');
                if (!select) return false;

                const trigger = select.querySelector(
                    '.ant-select-arrow, .ant-select-selector, .mat-mdc-select-arrow, .mat-mdc-select-trigger, .mat-select-trigger'
                ) || select;
                trigger.dispatchEvent(new MouseEvent('mousedown', { bubbles: true }));
                trigger.click();
                return true;
            }"""
        )
    )


def _open_eds_key_dropdown_keyboard(page: Page) -> bool:
    try:
        selector = page.locator(".ant-select-selector, .mat-mdc-select-trigger").last
        if selector.count() == 0:
            return False
        selector.click(timeout=3000)
        page.wait_for_timeout(300)
        page.keyboard.press("ArrowDown")
        return True
    except Exception:
        return False


def _eds_key_options_visible(page: Page) -> bool:
    return len(_list_eds_key_option_labels(page)) > 0


def _list_eds_key_option_labels(page: Page) -> list[str]:
    labels = page.evaluate(
        """() => {
            const selectors = [
                '.ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option',
                '.ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item',
                '.cdk-overlay-pane mat-option',
                '.cdk-overlay-pane .mat-mdc-option',
                '[role="listbox"] [role="option"]',
            ];
            for (const selector of selectors) {
                const options = [...document.querySelectorAll(selector)]
                    .map((node) => (node.innerText || node.textContent || '').trim())
                    .filter(Boolean);
                if (options.length) return options;
            }
            return [];
        }"""
    )
    return list(labels or [])


def _pick_last_eds_key_option(page: Page) -> str:
    labels = _list_eds_key_option_labels(page)
    if not labels:
        msg = "Список ключей ЭЦП пуст или не открылся"
        raise RuntimeError(msg)

    print(f"Найдено ключей в списке: {len(labels)}")
    print(f"Последний ключ: {labels[-1]}")

    key_name = _click_last_eds_key_option_js(page)
    if key_name:
        return key_name

    if _pick_last_eds_key_option_keyboard(page):
        selected = page.locator(".ant-select-selection-item, .mat-mdc-select-value-text").last
        if selected.count() > 0:
            return selected.inner_text().strip()
        return labels[-1]

    options = _eds_key_option_locators(page)
    count = options.count()
    if count == 0:
        msg = "Не удалось получить элементы списка ключей ЭЦП"
        raise RuntimeError(msg)

    index = _last_eds_option_index(options, count)
    option = options.nth(index)
    option.scroll_into_view_if_needed(timeout=5000)
    key_name = option.inner_text().strip()
    option.click(timeout=5000)
    return key_name


def _pick_last_eds_key_option_keyboard(page: Page) -> bool:
    try:
        page.keyboard.press("End")
        page.wait_for_timeout(200)
        page.keyboard.press("Enter")
        page.wait_for_timeout(500)
        return True
    except Exception:
        return False


def _click_last_eds_key_option_js(page: Page) -> str | None:
    return page.evaluate(
        """() => {
            const selectors = [
                '.ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option',
                '.ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item',
                '.cdk-overlay-pane mat-option',
                '.cdk-overlay-pane .mat-mdc-option',
                '[role="listbox"] [role="option"]',
            ];
            for (const selector of selectors) {
                const dropdown = document.querySelector('.ant-select-dropdown:not(.ant-select-dropdown-hidden)');
                if (dropdown) {
                    const scroller = dropdown.querySelector('.rc-virtual-list-holder, .cdk-virtual-scroll-viewport');
                    if (scroller) scroller.scrollTop = scroller.scrollHeight;
                }
                const options = [...document.querySelectorAll(selector)]
                    .filter((node) => (node.innerText || node.textContent || '').trim());
                if (!options.length) continue;
                const last = options.at(-1);
                last.scrollIntoView({ block: 'nearest' });
                last.dispatchEvent(new MouseEvent('mousedown', { bubbles: true }));
                last.click();
                return (last.innerText || last.textContent || '').trim();
            }
            return null;
        }"""
    )


def _eds_key_option_locators(page: Page) -> Locator:
    ant_dropdown = page.locator(
        ".ant-select-dropdown:not(.ant-select-dropdown-hidden)"
    ).last
    if ant_dropdown.count() > 0:
        options = ant_dropdown.locator(".ant-select-item-option, .ant-select-item")
        if options.count() > 0:
            return options

    mat_overlay = page.locator(".cdk-overlay-pane").filter(
        has=page.locator("mat-option, .mat-mdc-option")
    ).last
    if mat_overlay.count() > 0:
        return mat_overlay.locator("mat-option, .mat-mdc-option")

    return page.locator(
        ".ant-select-item-option, .ant-select-item, mat-option, .mat-mdc-option, [role='option']"
    )


def _last_eds_option_index(options, count: int) -> int:
    """Pick the last option by position; skip trailing empty rows in the list."""
    for index in range(count - 1, -1, -1):
        text = options.nth(index).inner_text().strip()
        if text:
            return index
    return max(0, count - 1)


def _confirm_eds_key(page: Page) -> None:
    print("Нажимаю «Подтвердить»...")
    modal = _eds_key_modal(page)
    confirm = modal.locator("button").filter(has_text=EDS_CONFIRM_TEXT).last
    if confirm.count() == 0:
        confirm = page.locator("button").filter(has_text=EDS_CONFIRM_TEXT).last
    confirm.wait_for(state="visible", timeout=30_000)
    confirm.click(timeout=10_000)
    page.wait_for_timeout(1000)


def is_on_home_page(page: Page) -> bool:
    path = urlparse(page.url).path.rstrip("/")
    return path.endswith(DEFAULT_HOME_PATH)


def is_authenticated_session(page: Page) -> bool:
    """True when billing app is open and user is past the sign-in screen."""
    parsed = urlparse(page.url)
    if "het.xdevs.uz" not in (parsed.netloc or ""):
        return False
    path = parsed.path.rstrip("/")
    if path.endswith("/sign-in") or path == "/sign-in":
        return False
    return True
