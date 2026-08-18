"""Search legal and household consumers in HET billing via Playwright/CDP."""

from __future__ import annotations

import logging
import re
import threading
from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING

from app.billing.cancellation import (
    CancelledError,
    attach_playwright,
    check_cancelled,
    is_cancelled,
    register_session,
    unregister_session,
)
from app.billing.districts import TASHKENT_DISTRICTS, District, get_district
from app.billing.navigation import (
    HOUSEHOLD_MENU_PATH,
    HOUSEHOLD_REVOLVING_URL,
    LEGAL_MENU_PATH,
    LEGAL_REVOLVING_URL,
    close_filter_modal,
    close_overlays,
    filter_grid_modal,
    get_current_district_code,
    goto_billing_page,
    read_detail_footer,
    read_visible_grid_rows,
    select_district,
    select_first_grid_row,
    wait_for_ag_grid,
)
from app.browser.cdp import DEFAULT_CDP_PORT
from app.browser.het_auth import connect_browser, ensure_authenticated, get_active_page

if TYPE_CHECKING:
    from playwright.sync_api import Page

logger = logging.getLogger(__name__)

ACTION_TIMEOUT_MS = 20_000


class ConsumerKind(str, Enum):
    LEGAL = "legal"
    HOUSEHOLD = "household"


class SearchField(str, Enum):
    CONTRACT = "contract"  # legal: номер договора
    CONSUMER_CODE = "consumer_code"  # legal: код потребителя
    PERSONAL_ACCOUNT = "personal_account"  # household: лицевой счет
    METER = "meter"  # serial meter number


@dataclass(frozen=True, slots=True)
class ConsumerHit:
    kind: ConsumerKind
    district: District
    query: str
    field: SearchField
    row: dict[str, str] = field(default_factory=dict)

    @property
    def title(self) -> str:
        if self.kind == ConsumerKind.LEGAL:
            return (
                self.row.get("consumerName")
                or self.row.get("name")
                or self.row.get("consumerCode")
                or "Юридическое лицо"
            )
        return (
            self.row.get("fio")
            or self.row.get("consumerName")
            or self.row.get("personalAccount")
            or "Бытовой потребитель"
        )

    def format_message(self) -> str:
        return format_consumer_message(self)

    def format_meter_message(self) -> str:
        return format_meter_message(self)


# Human-readable labels for AG Grid col-ids and common keys
FIELD_LABELS: dict[str, str] = {
    "consumerPersonalAccount": "Kod potrebitelya",
    "consumerCode": "Kod potrebitelya",
    "consumerBusinessName": "Naimenovanie",
    "consumerName": "F.I.O. / Naimenovanie",
    "name": "Naimenovanie",
    "contractNumber": "№ dogovora",
    "contractNo": "№ dogovora",
    "personalAccount": "Litsevoy schet",
    "account": "Litsevoy schet",
    "fio": "F.I.O.",
    "address": "Manzil",
    "addressNote": "Manzil",
    "meterSerialNumber": "Seriya № schetchika",
    "serialNumber": "Seriya №",
    "serialMeter": "Seriya № schetchika",
    "saldo": "Saldo",
    "balance": "Saldo",
    "phone": "Telefon",
    "inspector": "Inspektor",
    "tariff": "Tarif",
    "power": "Moshchnost",
    "status": "Holat",
    "lastPaymentDate": "Oxirgi to‘lov sanasi",
    "lastPaymentAmount": "Oxirgi to‘lov summasi",
    "reading": "Pokazanie",
    "meterType": "Tip schetchika",
    "transformer": "TP",
    "accountingStatusId": "Holat rascheta",
    "calculationCategoryId": "Tip rascheta",
    "reportStatusId": "Holat otchyota",
    "consumerStatusId": "Holat potrebitelya",
}

# Filter modal labels — «Фильтр» dialog on calculation card (filter_list button)
FILTER_MODAL_LABELS: dict[tuple[ConsumerKind, SearchField], str] = {
    (ConsumerKind.LEGAL, SearchField.CONSUMER_CODE): "Код потребителя",
    (ConsumerKind.LEGAL, SearchField.METER): "Серийный № счетчика",
    (ConsumerKind.LEGAL, SearchField.CONTRACT): "Наименование потребителя",
    (ConsumerKind.HOUSEHOLD, SearchField.PERSONAL_ACCOUNT): "Лицевой счет",
    (ConsumerKind.HOUSEHOLD, SearchField.METER): "Серийный № счетчика",
    (ConsumerKind.HOUSEHOLD, SearchField.CONTRACT): "ФИО потребителя",
}

ROW_MATCH_KEYS: dict[SearchField, tuple[str, ...]] = {
    SearchField.CONSUMER_CODE: ("consumerPersonalAccount", "consumerCode", "code"),
    SearchField.CONTRACT: ("consumerBusinessName", "consumerName", "name", "contractNumber"),
    SearchField.PERSONAL_ACCOUNT: ("personalAccount", "account"),
    SearchField.METER: ("meterSerialNumber", "serialNumber", "serialMeter"),
}

# Grid columns to show for meter search (search result row only — no extra navigation)
METER_ROW_ORDER: tuple[str, ...] = (
    "consumerPersonalAccount",
    "consumerCode",
    "consumerBusinessName",
    "consumerName",
    "fio",
    "personalAccount",
    "addressNote",
    "address",
    "meterSerialNumber",
    "serialNumber",
    "serialMeter",
    "bookCode",
    "accountingStatusId",
    "calculationCategoryId",
    "calculationStatusId",
    "calculationTypeId",
    "reportStatusId",
    "consumerStatusId",
    "contractNumber",
    "phone",
    "tariff",
    "transformer",
)

METER_ROW_SKIP: frozenset[str] = frozenset({"0", "1", "id", "consumerId", "ag-Grid-AutoColumn"})

# Bottom panel labels after row click (household + legal revolving card)
FOOTER_FIELD_ORDER: tuple[str, ...] = (
    "Сальдо на начало",
    "Сальдо на конец",
    "Оборотная сальдо на конец",
    "Сальдо входящее",
    "Сальдо исходящее",
    "Начислено сум",
    "Оплачена , сум",
    "в.т.ч. Просрочено",
    "Дата оплаты",
    "Дата последный оплаты",
    "Сумма платежа",
    "Дата обхода",
    "Показание обхода",
    "Дата расчета",
    "Ошибка",
    "Логин",
)

FOOTER_LABELS_UZ: dict[str, str] = {
    "Сальдо на начало": "Saldo boshi",
    "Сальдо на конец": "Saldo oxiri",
    "Оборотная сальдо на конец": "Aylanma saldo oxiri",
    "Сальдо входящее": "Saldo kiruvchi",
    "Сальдо исходящее": "Saldo chiquvchi",
    "Начислено сум": "Hisoblangan summa",
    "Оплачена , сум": "To‘langan summa",
    "в.т.ч. Просрочено": "Shu jumladan muddati o‘tgan",
    "Дата оплаты": "To‘lov sanasi",
    "Дата последный оплаты": "Oxirgi to‘lov sanasi",
    "Сумма платежа": "To‘lov summasi",
    "Дата обхода": "Obxod sanasi",
    "Показание обхода": "Obxod ko‘rsatkichi",
    "Дата расчета": "Hisob sanasi",
    "Ошибка": "Xato",
    "Логин": "Login",
}


def format_consumer_message(hit: ConsumerHit) -> str:
    kind_label = "Yuridik shaxs" if hit.kind == ConsumerKind.LEGAL else "Jismoniy shaxs"
    lines = [
        f"👤 <b>{kind_label}</b>",
        "╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌",
        f"🏙 Tuman: <b>{hit.district.name}</b>",
        f"🔢 Kod: <code>{hit.district.code}</code>",
        f"🔍 Qidiruv: <code>{hit.query}</code>",
        "",
    ]
    for key, value in hit.row.items():
        if not value or key.startswith("ag-"):
            continue
        if key.startswith("footer_"):
            label = key.removeprefix("footer_")
        else:
            label = FIELD_LABELS.get(key, key)
        lines.append(f"• {label}: <b>{value}</b>")
    return "\n".join(lines)


def format_meter_message(hit: ConsumerHit) -> str:
    kind_label = "⚡ Yuridik" if hit.kind == ConsumerKind.LEGAL else "🏠 Jismoniy"
    lines = [
        "📟 <b>HISOBLAGICH — ABONENT</b>",
        "━━━━━━━━━━━━━━━━━━━━",
        f"{kind_label} potrebitel",
        f"🏙 <b>{hit.district.name}</b>  ·  <code>{hit.district.code}</code>",
        f"🔢 Seriya №: <code>{hit.query}</code>",
        "",
        "📋 <b>Abonent (jadval):</b>",
    ]
    shown: set[str] = set()
    for key in METER_ROW_ORDER:
        value = hit.row.get(key, "").strip()
        if not value:
            continue
        shown.add(key)
        label = FIELD_LABELS.get(key, key.replace("_", " ").title())
        lines.append(f"  ▸ {label}: <b>{value}</b>")

    for key, value in hit.row.items():
        if key in shown or key in METER_ROW_SKIP or not value or key.startswith("ag-"):
            continue
        if key.startswith("footer_"):
            continue
        label = FIELD_LABELS.get(key, key.replace("_", " ").title())
        lines.append(f"  ▸ {label}: <b>{value}</b>")

    footer_lines = _format_footer_lines(hit.row)
    if footer_lines:
        lines.append("")
        lines.append("💰 <b>Pastki panel (hisob-kitob):</b>")
        lines.extend(footer_lines)
    elif len(lines) == 8:
        lines.append("  Ma’lumot topilmadi.")

    return "\n".join(lines)


def _format_footer_lines(row: dict[str, str]) -> list[str]:
    lines: list[str] = []
    shown: set[str] = set()
    for label in FOOTER_FIELD_ORDER:
        value = row.get(f"footer_{label}", "").strip()
        if not value:
            continue
        shown.add(label)
        uz = FOOTER_LABELS_UZ.get(label, label)
        lines.append(f"  ▸ {uz}: <b>{value}</b>")

    for key, value in row.items():
        if not key.startswith("footer_") or not value:
            continue
        label = key.removeprefix("footer_")
        if label in shown:
            continue
        uz = FOOTER_LABELS_UZ.get(label, label)
        lines.append(f"  ▸ {uz}: <b>{value}</b>")
    return lines


def detect_search_field(query: str, kind: ConsumerKind | None = None) -> SearchField:
    text = query.strip()
    if re.fullmatch(r"\d{6,12}", text):
        # Long numeric — likely meter serial
        if kind == ConsumerKind.HOUSEHOLD and len(text) <= 7:
            return SearchField.PERSONAL_ACCOUNT
        if len(text) >= 8:
            return SearchField.METER
    if re.fullmatch(r"0\d{6}", text):
        return SearchField.PERSONAL_ACCOUNT
    if re.fullmatch(r"\d{5,6}", text):
        return SearchField.CONSUMER_CODE
    if "/" in text or re.search(r"[A-Za-zА-Яа-я]", text):
        return SearchField.CONTRACT
    return SearchField.PERSONAL_ACCOUNT if kind == ConsumerKind.HOUSEHOLD else SearchField.CONTRACT


def search_meter(
    meter_serial: str,
    *,
    district_code: str | None = None,
    port: int = DEFAULT_CDP_PORT,
    cancel_event: threading.Event | None = None,
    session_id: int | None = None,
) -> list[ConsumerHit]:
    """Search only by meter serial number across legal and household pages."""
    return search_consumer(
        meter_serial.strip(),
        kind=None,
        field=SearchField.METER,
        district_code=district_code,
        port=port,
        cancel_event=cancel_event,
        session_id=session_id,
    )


def search_consumer(
    query: str,
    *,
    kind: ConsumerKind | None = None,
    field: SearchField | None = None,
    district_code: str | None = None,
    port: int = DEFAULT_CDP_PORT,
    cancel_event: threading.Event | None = None,
    session_id: int | None = None,
) -> list[ConsumerHit]:
    """Search consumer in billing; scans districts until matches found."""
    query = query.strip()
    if not query:
        return []

    check_cancelled(cancel_event)
    ensure_authenticated(port=port)
    check_cancelled(cancel_event)
    browser, playwright, _launcher = connect_browser(port=port)
    register_session(session_id, cancel_event, playwright)
    attach_playwright(session_id, playwright)
    page = get_active_page(browser)
    page.set_default_timeout(ACTION_TIMEOUT_MS)

    kinds = (
        [kind]
        if kind
        else (
            [ConsumerKind.HOUSEHOLD, ConsumerKind.LEGAL]
            if field == SearchField.METER
            else [ConsumerKind.LEGAL, ConsumerKind.HOUSEHOLD]
        )
    )
    districts = TASHKENT_DISTRICTS
    if district_code:
        district = get_district(district_code)
        districts = (district,) if district else TASHKENT_DISTRICTS

    hits: list[ConsumerHit] = []
    try:
        for consumer_kind in kinds:
            check_cancelled(cancel_event)
            search_field = field or detect_search_field(query, consumer_kind)
            for district in districts:
                check_cancelled(cancel_event)
                try:
                    hit = _search_in_district(
                        page,
                        query=query,
                        kind=consumer_kind,
                        field=search_field,
                        district=district,
                        cancel_event=cancel_event,
                    )
                    if hit:
                        hits.append(hit)
                        if district_code:
                            return hits
                except CancelledError:
                    raise
                except Exception:
                    if is_cancelled(cancel_event):
                        return hits
                    logger.exception(
                        "Search failed: kind=%s district=%s query=%s",
                        consumer_kind,
                        district.code,
                        query,
                    )
        return hits
    except CancelledError:
        return hits
    finally:
        unregister_session(session_id)
        try:
            playwright.stop()
        except Exception:
            pass


def probe_grid_columns(
    *,
    kind: ConsumerKind,
    district_code: str = "26264",
    port: int = DEFAULT_CDP_PORT,
) -> dict[str, object]:
    """CDP probe: return AG Grid column ids and sample rows for analysis."""
    ensure_authenticated(port=port)
    browser, playwright, _launcher = connect_browser(port=port)
    page = get_active_page(browser)
    page.set_default_timeout(ACTION_TIMEOUT_MS)
    try:
        district = get_district(district_code) or TASHKENT_DISTRICTS[0]
        if kind == ConsumerKind.LEGAL:
            goto_billing_page(
                page,
                LEGAL_REVOLVING_URL,
                url_fragment="legal-consumer-invoices",
                menu_path=LEGAL_MENU_PATH,
            )
        else:
            goto_billing_page(
                page,
                HOUSEHOLD_REVOLVING_URL,
                url_fragment="settlements-negotiable-card",
                menu_path=HOUSEHOLD_MENU_PATH,
            )
        select_district(page, district.code)
        headers = page.evaluate(
            """() => [...document.querySelectorAll('.ag-header-cell[col-id]')].map(h => ({
                colId: h.getAttribute('col-id'),
                text: (h.innerText || '').trim().split('\\n')[0]
            }))"""
        )
        rows = read_visible_grid_rows(page, max_rows=3)
        return {
            "url": page.url,
            "district": district.code,
            "kind": kind.value,
            "headers": headers,
            "sample_rows": rows,
        }
    finally:
        playwright.stop()


def _search_in_district(
    page: Page,
    *,
    query: str,
    kind: ConsumerKind,
    field: SearchField,
    district: District,
    cancel_event: threading.Event | None = None,
) -> ConsumerHit | None:
    check_cancelled(cancel_event)
    url, fragment, menu = _page_for_search(kind, field)
    goto_billing_page(page, url, url_fragment=fragment, menu_path=menu)
    check_cancelled(cancel_event)
    if get_current_district_code(page) != district.code:
        select_district(page, district.code)

    filter_label = FILTER_MODAL_LABELS.get((kind, field))
    if not filter_label:
        logger.warning("No filter label for kind=%s field=%s", kind, field)
        return None

    try:
        filter_grid_modal(page, filter_label, query)
        rows = read_visible_grid_rows(page, max_rows=10)
        match = _pick_matching_row(rows, query, field)

        if match:
            merged = dict(match)
            try:
                select_first_grid_row(page)
                page.wait_for_timeout(400)
                footer = read_detail_footer(page)
                merged = {**match, **{f"footer_{k}": v for k, v in footer.items()}}
            except Exception:
                logger.exception("Failed to read footer panel after row select")
            return ConsumerHit(
                kind=kind,
                district=district,
                query=query,
                field=field,
                row=merged,
            )
    except Exception:
        logger.exception(
            "Filter modal search failed: kind=%s district=%s field=%s",
            kind,
            district.code,
            field,
        )
    finally:
        close_filter_modal(page)

    return None


def _normalize_digits(value: str) -> str:
    return re.sub(r"\D+", "", value.strip())


def _values_match(cell_value: str, query: str) -> bool:
    if not cell_value or not query:
        return False
    cell = cell_value.strip().lower()
    q = query.strip().lower()
    if q in cell or cell in q:
        return True
    return _normalize_digits(cell) == _normalize_digits(query)


def _is_meaningful_row(row: dict[str, str]) -> bool:
    return any(
        value.strip()
        for key, value in row.items()
        if key not in METER_ROW_SKIP and value and not key.startswith("ag-")
    )


def _first_meaningful_row(rows: list[dict[str, str]]) -> dict[str, str] | None:
    for row in rows:
        if _is_meaningful_row(row):
            return row
    return None


def _pick_matching_row(
    rows: list[dict[str, str]],
    query: str,
    field: SearchField,
) -> dict[str, str] | None:
    if not rows:
        return None

    preferred = ROW_MATCH_KEYS.get(field, ())
    for row in rows:
        for key in preferred:
            if key in row and _values_match(row[key], query):
                return row
        for value in row.values():
            if value and _values_match(value, query):
                return row

    # Billing filter already applied — trust the first result row.
    if field in (SearchField.METER, SearchField.PERSONAL_ACCOUNT, SearchField.CONSUMER_CODE):
        return _first_meaningful_row(rows)
    return None


def _page_for_search(kind: ConsumerKind, field: SearchField) -> tuple[str, str, tuple[str, ...]]:
    """Return URL, fragment, menu for the calculation card grid."""
    if kind == ConsumerKind.LEGAL:
        return LEGAL_REVOLVING_URL, "legal-consumer-invoices", LEGAL_MENU_PATH
    return HOUSEHOLD_REVOLVING_URL, "settlements-negotiable-card", HOUSEHOLD_MENU_PATH
