"""Shared HET billing UI navigation helpers."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from playwright.sync_api import Page

BASE_URL = "https://het.xdevs.uz"

# Consumer search pages (from Angular route cache + live UI)
LEGAL_REVOLVING_URL = f"{BASE_URL}/accounting-settlement-lc/legal-consumer-invoices"
HOUSEHOLD_REVOLVING_URL = f"{BASE_URL}/accounting-settlement-hc/settlements-negotiable-card"
LEGAL_DETAILS_URL = f"{BASE_URL}/accounting-settlement-lc/legal-consumer-details"
LEGAL_METER_URL = f"{BASE_URL}/accounting-settlement-lc/legal-meter/for-reading"
HOUSEHOLD_METER_URL = f"{BASE_URL}/accounting-settlement-hc/household-meter-reading"

LEGAL_MENU_PATH = (
    "Учет и расчет с юридическими потребителями",
    "Расчеты и оборотная карточка (юридические потребители)",
)

HOUSEHOLD_MENU_PATH = (
    "Учет и расчет с бытовыми потребителями",
    "Расчеты и оборотная карточка - БЫТ",
)

HOUSEHOLD_METER_MENU_PATH = (
    "Учет и расчет с бытовыми потребителями",
    "Текущие показания счетчика",
    "Ввод показаний счетчиков",
)


def close_overlays(page: Page) -> None:
    for _ in range(4):
        page.keyboard.press("Escape")
        page.wait_for_timeout(150)


def navigate_menu(page: Page, *items: str) -> None:
    close_overlays(page)
    page.get_by_role("button", name="Меню").click(timeout=10_000)
    page.wait_for_timeout(400)
    for item in items:
        page.locator("fuse-vertical-navigation").get_by_text(item, exact=False).first.click(
            timeout=15_000
        )
        page.wait_for_timeout(500)


def goto_billing_page(page: Page, url: str, *, url_fragment: str, menu_path: tuple[str, ...]) -> None:
    close_overlays(page)
    if url_fragment not in page.url:
        page.goto(url, wait_until="domcontentloaded", timeout=90_000)
        page.wait_for_timeout(800)
        close_overlays(page)
    if url_fragment not in page.url:
        navigate_menu(page, *menu_path)
        page.wait_for_url(f"**{url_fragment}**", timeout=60_000)
    wait_for_ag_grid(page)


def wait_for_ag_grid(page: Page) -> None:
    try:
        loader = page.locator(".ag-overlay-loading-center")
        if loader.count() > 0:
            loader.first.wait_for(state="hidden", timeout=30_000)
    except Exception:
        pass
    page.locator(".ag-root-wrapper").first.wait_for(timeout=60_000)
    page.wait_for_timeout(400)


def get_current_district_code(page: Page) -> str:
    return page.locator('input[name="code"]').first.input_value().strip()


def select_district(page: Page, district_code: str) -> None:
    """Switch enterprise/district via the code picker (same as debtors export)."""
    if get_current_district_code(page) == district_code:
        return

    close_overlays(page)
    code_input = page.locator('input[name="code"]').first
    code_input.wait_for(timeout=30_000)
    code_input.dblclick(force=True)
    page.wait_for_timeout(800)

    modal = page.locator(".cdk-overlay-pane").filter(has_text="Область")
    row = modal.locator(".ag-row").filter(has_text=district_code)
    if row.count() == 0:
        msg = f"Район {district_code} не найден в окне выбора"
        raise RuntimeError(msg)
    row.first.dblclick(force=True)
    page.wait_for_timeout(600)
    close_overlays(page)

    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if get_current_district_code(page) == district_code:
            wait_for_ag_grid(page)
            return
        time.sleep(0.25)
    msg = f"Район не переключился на {district_code}"
    raise TimeoutError(msg)


def filter_ag_grid_column(page: Page, col_id: str, value: str) -> None:
    """Apply AG Grid floating filter on a column by col-id."""
    wait_for_ag_grid(page)
    filter_input = page.locator(f'.ag-header-cell[col-id="{col_id}"] input[type="text"]').first
    if filter_input.count() == 0:
        filter_input = page.locator(f'.ag-floating-filter input').nth(_column_index(page, col_id))
    filter_input.wait_for(timeout=10_000)
    filter_input.click()
    filter_input.fill("")
    filter_input.fill(value)
    page.keyboard.press("Enter")
    page.wait_for_timeout(1200)
    wait_for_ag_grid(page)


def _column_index(page: Page, col_id: str) -> int:
    cells = page.locator(f'.ag-header-cell[col-id="{col_id}"]')
    if cells.count() == 0:
        return 0
    # Use evaluate to get index among visible header cells
    return page.evaluate(
        """(colId) => {
            const headers = [...document.querySelectorAll('.ag-header-cell')];
            return headers.findIndex(h => h.getAttribute('col-id') === colId);
        }""",
        col_id,
    )


def read_visible_grid_rows(page: Page, max_rows: int = 10) -> list[dict[str, str]]:
    """Read visible AG Grid rows as col-id -> text dicts (all pinned/center columns)."""
    return page.evaluate(
        """(maxRows) => {
            const rowNodes = [...document.querySelectorAll('.ag-center-cols-container .ag-row, .ag-pinned-left-cols-container .ag-row')];
            const seen = new Set();
            const uniqueRows = [];
            for (const row of rowNodes) {
                const id = row.getAttribute('row-id') || row.getAttribute('row-index') || uniqueRows.length;
                if (seen.has(id)) continue;
                seen.add(id);
                uniqueRows.push(row);
            }
            return uniqueRows.slice(0, maxRows).map((row) => {
                const rowIndex = row.getAttribute('row-index');
                const cells = rowIndex !== null
                    ? [...document.querySelectorAll(`.ag-row[row-index="${rowIndex}"] .ag-cell`)]
                    : [...row.querySelectorAll('.ag-cell')];
                const data = {};
                for (const cell of cells) {
                    const colId = cell.getAttribute('col-id');
                    if (colId) data[colId] = (cell.innerText || '').trim();
                }
                return data;
            });
        }""",
        max_rows,
    )


def open_grid_filter_modal(page: Page) -> None:
    """Open the grid toolbar filter dialog (funnel / filter_list button)."""
    close_filter_modal(page)
    close_overlays(page)
    wait_for_ag_grid(page)
    btn = page.locator('button:has(mat-icon:text-is("filter_list"))').last
    btn.wait_for(state="visible", timeout=15_000)
    try:
        btn.click(timeout=10_000)
    except Exception:
        close_overlays(page)
        page.wait_for_timeout(400)
        btn.click(force=True, timeout=10_000)
    page.locator(".cdk-overlay-pane, mat-dialog-container").filter(has_text="Фильтр").last.wait_for(
        state="visible",
        timeout=15_000,
    )
    page.wait_for_timeout(300)


def _filter_modal_locator(page: Page):
    return page.locator(".cdk-overlay-pane, mat-dialog-container").filter(has_text="Фильтр").last


def set_filter_modal_field(page: Page, label: str, value: str) -> None:
    """Fill a text field in the open filter modal by its Russian label."""
    modal = _filter_modal_locator(page)
    modal.wait_for(state="visible", timeout=10_000)

    # HET filter uses custom <het-label> rows (.hel-select-row), not mat-form-field.
    row = modal.locator("het-label").filter(has_text=label).first.locator(
        "xpath=ancestor::div[contains(@class,'hel-select-row')][1]"
    )
    if row.count() == 0:
        row = modal.locator("het-label").filter(has_text=label).first.locator(
            "xpath=ancestor::div[contains(@class,'group')][1]"
        )

    if row.count() == 0:
        msg = f"Поле фильтра не найдено: {label}"
        raise RuntimeError(msg)

    inp = row.locator('input:not([type="hidden"]):not([readonly]), textarea:not([readonly])').first
    if inp.count() == 0:
        msg = f"Поле фильтра без input: {label}"
        raise RuntimeError(msg)
    inp.wait_for(state="visible", timeout=10_000)
    inp.click()
    inp.fill("")
    inp.fill(value)
    page.wait_for_timeout(150)


def apply_filter_modal(page: Page) -> None:
    modal = _filter_modal_locator(page)
    modal.get_by_role("button", name="Применить").click(timeout=10_000)
    page.wait_for_timeout(1200)
    wait_for_ag_grid(page)


def clear_filter_modal(page: Page) -> None:
    modal = _filter_modal_locator(page)
    if modal.count() == 0:
        return
    try:
        modal.get_by_role("button", name="Очистить").click(timeout=5000)
        page.wait_for_timeout(400)
    except Exception:
        pass


def close_filter_modal(page: Page) -> None:
    modal = _filter_modal_locator(page)
    if modal.count() > 0:
        try:
            modal.get_by_role("button", name="Отмена").click(timeout=3000)
        except Exception:
            pass
    close_overlays(page)


def filter_grid_modal(page: Page, label: str, value: str) -> None:
    """Open filter modal, set one field, apply."""
    open_grid_filter_modal(page)
    set_filter_modal_field(page, label, value)
    apply_filter_modal(page)
    close_filter_modal(page)


def select_first_grid_row(page: Page) -> None:
    row = page.locator(".ag-center-cols-container .ag-row").first
    row.wait_for(timeout=10_000)
    row.click(force=True)
    page.wait_for_timeout(600)


def read_detail_footer(page: Page) -> dict[str, str]:
    """Read summary labels/values from the bottom detail panel after row selection."""
    return page.evaluate(
        """() => {
            const result = {};
            const add = (label, value) => {
                const k = (label || '').replace(/\\s+/g, ' ').trim();
                const v = (value || '').replace(/\\s+/g, ' ').trim();
                if (!k || !v || k === v || k.length > 80) return;
                result[k] = v;
            };

            const footerRoots = [
                ...document.querySelectorAll(
                    '.hel-footer, .footer-panel, [class*="footer"], [class*="summary-panel"], fuse-card'
                ),
            ];
            const root = footerRoots.find(el => {
                const t = el.innerText || '';
                return /Сальдо|Показание|платеж|обход/i.test(t);
            }) || document.body;

            for (const hl of root.querySelectorAll('het-label')) {
                const label = (hl.innerText || '').trim();
                const row = hl.closest('.hel-select-row, .group, div');
                if (!row) continue;
                const inp = row.querySelector('input:not([type=hidden]), textarea');
                if (inp) add(label, inp.value || inp.getAttribute('value') || '');
            }

            for (const ff of root.querySelectorAll('mat-form-field, .mat-form-field')) {
                const label = (ff.querySelector('mat-label, label')?.innerText || '').trim();
                const inp = ff.querySelector('input:not([type=hidden]), textarea');
                if (label && inp) add(label, inp.value || '');
            }

            const known = [
                'Сальдо входящее', 'Сальдо исходящее', 'Сальдо на начало', 'Сальдо на конец',
                'Оборотная сальдо на конец', 'Сумма платежа', 'Показание обхода', 'Дата расчета',
                'Дата последный оплаты', 'Дата оплаты', 'Дата обхода',
                'в.т.ч. Просрочено', 'Начислено сум', 'Оплачена , сум', 'Ошибка', 'Логин'
            ];

            const pairs = [...root.querySelectorAll('div, span, label')];
            for (let i = 0; i < pairs.length; i++) {
                const text = (pairs[i].innerText || '').trim();
                if (!text || text.length > 60 || !known.includes(text)) continue;
                const parent = pairs[i].parentElement;
                if (!parent) continue;
                const valueEl = parent.querySelector('input, .value, span:not(:first-child)');
                let value = valueEl ? (valueEl.value || valueEl.innerText || '').trim() : '';
                if (!value) {
                    const siblings = [...parent.children]
                        .map(c => (c.innerText || '').trim())
                        .filter(Boolean);
                    value = siblings.find(s => s !== text && !known.includes(s)) || '';
                }
                add(text, value);
            }
            return result;
        }"""
    )


def open_first_row(page: Page) -> None:
    row = page.locator(".ag-center-cols-container .ag-row").first
    row.wait_for(timeout=10_000)
    row.dblclick(force=True)
    page.wait_for_timeout(800)
