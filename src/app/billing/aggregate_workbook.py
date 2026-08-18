"""Create a single styled Excel workbook aggregating all district exports."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from app.billing.districts import District
from app.billing.paths import BillingPeriods, DistrictExportResult

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_OUTPUT_PATH = PROJECT_ROOT / "Обобщение.xlsx"

# Standard Excel thousands grouping — in Russian locale displays as: 1 234 567,89
MONEY_FORMAT = "#,##0.00"
INTEGER_FORMAT = "#,##0"

TEMPLATE_HEADERS = [
    "№",
    "Район",
    "Код потребителя",
    "Наименование",
    "Общий долг",
    "Текущий долг",
    "Просрочка",
    "Адрес",
    "Код и Ф.И.О инспектора",
]

SUMMARY_SHEET_NAME = "Оперативная сводка"
SUMMARY_HEADERS = [
    "№",
    "Код района",
    "Район",
    "Кол-во должников",
    "Общая задолженность",
    "Текущая задолженность",
    "Просроченная задолженность",
    "Кол-во с просрочкой",
    "Кол-во без просрочки",
    "Средний долг",
    "Доля просрочки, %",
    "Макс. просрочка",
    "Инспекторов",
]

HEADER_FILL = PatternFill("solid", fgColor="1F4E79")
HEADER_FONT = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
TITLE_FONT = Font(name="Calibri", size=14, bold=True, color="1F4E79")
SUBTITLE_FONT = Font(name="Calibri", size=11, color="44546A")
DATA_FONT = Font(name="Calibri", size=11)
TOTAL_FONT = Font(name="Calibri", size=11, bold=True)
ALT_ROW_FILL = PatternFill("solid", fgColor="F5F9FC")
OVERDUE_FILL = PatternFill("solid", fgColor="FFF2CC")
WHITE_FILL = PatternFill("solid", fgColor="FFFFFF")
TOTAL_ROW_FILL = PatternFill("solid", fgColor="D9E2F3")
PERCENT_FORMAT = "0.00%"
THIN_BORDER = Border(
    left=Side(style="thin", color="B4C6E7"),
    right=Side(style="thin", color="B4C6E7"),
    top=Side(style="thin", color="B4C6E7"),
    bottom=Side(style="thin", color="B4C6E7"),
)

MIN_COLUMN_WIDTHS = {
    1: 6,
    2: 14,
    3: 18,
    4: 28,
    5: 18,
    6: 18,
    7: 18,
    8: 32,
    9: 22,
}
MAX_COLUMN_WIDTH = 60


@dataclass(frozen=True, slots=True)
class DebtorRow:
    district_code: str
    district_name: str
    consumer_code: str | None
    consumer_name: str | None
    total_debt: float | None
    current_debt: float | None
    overdue: float | None
    address: str | None
    inspector: str | None


@dataclass(frozen=True, slots=True)
class DistrictSummary:
    district_code: str
    district_name: str
    debtors_count: int
    total_debt_sum: float
    current_debt_sum: float
    overdue_sum: float
    with_overdue_count: int
    without_overdue_count: int
    avg_debt: float
    overdue_share_pct: float
    max_overdue: float
    inspectors_count: int

    @property
    def is_total(self) -> bool:
        return self.district_code == "ИТОГО"


def create_aggregate_workbook(
    *,
    output_path: Path = DEFAULT_OUTPUT_PATH,
    export_date: str,
    billing_periods: BillingPeriods,
    district_results: Iterable[DistrictExportResult],
) -> Path:
    """Create workbook in project root with styled sheets."""
    output_path.parent.mkdir(parents=True, exist_ok=True)

    wb = Workbook()
    wb.remove(wb.active)

    all_rows: list[DebtorRow] = []
    district_rows: dict[str, list[DebtorRow]] = {}

    for result in district_results:
        district = result.district
        if result.status != "ok" or not result.archive_copy:
            district_rows[district.slug] = []
            continue

        rows = parse_debtors_export_xlsx(Path(result.archive_copy), district=district)
        rows = _sort_by_overdue(rows)
        district_rows[district.slug] = rows
        all_rows.extend(rows)

    all_rows = _sort_by_overdue(all_rows)
    summaries = build_operational_summaries(district_rows, district_results)

    ws_summary = wb.create_sheet(SUMMARY_SHEET_NAME, 0)
    _write_summary_sheet(
        ws_summary,
        summaries=summaries,
        export_date=export_date,
        billing_periods=billing_periods,
    )

    ws_common = wb.create_sheet("Общий", 1)
    _write_sheet(ws_common, all_rows)

    for result in district_results:
        district = result.district
        sheet_name = _safe_sheet_name(district.name)
        ws = wb.create_sheet(sheet_name)
        rows = district_rows.get(district.slug, [])

        if not rows and result.status != "ok":
            _write_headers(ws)
            ws["A2"].value = f"Ошибка экспорта: {result.error or 'неизвестная ошибка'}"
            continue

        _write_sheet(ws, rows)

    wb.save(output_path)
    return output_path


def parse_debtors_export_xlsx(path: Path, *, district: District) -> list[DebtorRow]:
    """Parse rows from one exported 'Список должников' file."""
    wb = load_workbook(path, data_only=True)
    ws = wb.worksheets[0]

    header_row = _find_header_row(ws)
    if header_row is None:
        msg = f"Не найдена строка заголовков в файле: {path}"
        raise RuntimeError(msg)

    start_row = header_row + 3
    rows: list[DebtorRow] = []

    for row_idx in range(start_row, ws.max_row + 1):
        consumer_code = _to_str(ws.cell(row_idx, 2).value)
        if not consumer_code:
            continue

        rows.append(
            DebtorRow(
                district_code=district.code,
                district_name=district.name,
                consumer_code=consumer_code,
                consumer_name=_to_str(ws.cell(row_idx, 3).value),
                total_debt=_to_float(ws.cell(row_idx, 6).value),
                current_debt=_to_float(ws.cell(row_idx, 7).value),
                overdue=_to_float(ws.cell(row_idx, 8).value),
                address=_to_str(ws.cell(row_idx, 20).value),
                inspector=_to_str(ws.cell(row_idx, 15).value),
            )
        )

    return rows


def build_operational_summaries(
    district_rows: dict[str, list[DebtorRow]],
    district_results: Iterable[DistrictExportResult],
) -> list[DistrictSummary]:
    """Build per-district summaries plus a final total row."""
    summaries: list[DistrictSummary] = []

    for result in district_results:
        district = result.district
        rows = district_rows.get(district.slug, [])
        if not rows:
            continue
        summaries.append(_summarize_district(district, rows))

    # Fallback: include districts present only in parsed rows.
    known_slugs = {item.district.slug for item in district_results}
    for slug, rows in district_rows.items():
        if rows and slug not in known_slugs:
            district = District(rows[0].district_code, rows[0].district_name)
            summaries.append(_summarize_district(district, rows))

    summaries.sort(key=lambda item: item.overdue_sum, reverse=True)

    if summaries:
        summaries.append(_summarize_total(summaries))

    return summaries


def _summarize_district(district: District, rows: list[DebtorRow]) -> DistrictSummary:
    total_debt_sum = sum(row.total_debt or 0 for row in rows)
    current_debt_sum = sum(_positive_balance(row.current_debt) for row in rows)
    overdue_sum = sum(row.overdue or 0 for row in rows)
    with_overdue_count = sum(1 for row in rows if (row.overdue or 0) > 0)
    debtors_count = len(rows)
    without_overdue_count = debtors_count - with_overdue_count
    avg_debt = total_debt_sum / debtors_count if debtors_count else 0.0
    overdue_share_pct = (overdue_sum / total_debt_sum * 100) if total_debt_sum else 0.0
    max_overdue = max((row.overdue or 0 for row in rows), default=0.0)
    inspectors = {row.inspector for row in rows if row.inspector}

    return DistrictSummary(
        district_code=district.code,
        district_name=district.name,
        debtors_count=debtors_count,
        total_debt_sum=total_debt_sum,
        current_debt_sum=current_debt_sum,
        overdue_sum=overdue_sum,
        with_overdue_count=with_overdue_count,
        without_overdue_count=without_overdue_count,
        avg_debt=avg_debt,
        overdue_share_pct=overdue_share_pct,
        max_overdue=max_overdue,
        inspectors_count=len(inspectors),
    )


def _summarize_total(summaries: list[DistrictSummary]) -> DistrictSummary:
    debtors_count = sum(item.debtors_count for item in summaries)
    total_debt_sum = sum(item.total_debt_sum for item in summaries)
    current_debt_sum = sum(item.current_debt_sum for item in summaries)
    overdue_sum = sum(item.overdue_sum for item in summaries)
    with_overdue_count = sum(item.with_overdue_count for item in summaries)
    without_overdue_count = sum(item.without_overdue_count for item in summaries)
    avg_debt = total_debt_sum / debtors_count if debtors_count else 0.0
    overdue_share_pct = (overdue_sum / total_debt_sum * 100) if total_debt_sum else 0.0
    max_overdue = max((item.max_overdue for item in summaries), default=0.0)
    inspectors_count = sum(item.inspectors_count for item in summaries)

    return DistrictSummary(
        district_code="ИТОГО",
        district_name="По городу Ташкент",
        debtors_count=debtors_count,
        total_debt_sum=total_debt_sum,
        current_debt_sum=current_debt_sum,
        overdue_sum=overdue_sum,
        with_overdue_count=with_overdue_count,
        without_overdue_count=without_overdue_count,
        avg_debt=avg_debt,
        overdue_share_pct=overdue_share_pct,
        max_overdue=max_overdue,
        inspectors_count=inspectors_count,
    )


def _write_summary_sheet(
    ws: Worksheet,
    *,
    summaries: list[DistrictSummary],
    export_date: str,
    billing_periods: BillingPeriods,
) -> None:
    last_col = get_column_letter(len(SUMMARY_HEADERS))
    ws.merge_cells(f"A1:{last_col}1")
    ws["A1"].value = "ОПЕРАТИВНАЯ СВОДКА — СПИСОК ДОЛЖНИКОВ"
    ws["A1"].font = TITLE_FONT
    ws["A1"].alignment = Alignment(horizontal="left", vertical="center")

    ws.merge_cells(f"A2:{last_col}2")
    ws["A2"].value = (
        f"Дата выгрузки: {export_date}  |  "
        f"Период Юр: {billing_periods.legal or '—'}  |  "
        f"Период Быт: {billing_periods.household or '—'}"
    )
    ws["A2"].font = SUBTITLE_FONT
    ws["A2"].alignment = Alignment(horizontal="left", vertical="center")

    header_row = 4
    ws.row_dimensions[header_row].height = 34
    align = Alignment(horizontal="center", vertical="center", wrap_text=True)

    for col_idx, header in enumerate(SUMMARY_HEADERS, start=1):
        cell = ws.cell(header_row, col_idx, value=header)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = align
        cell.border = THIN_BORDER

    start_row = header_row + 1
    for index, summary in enumerate(summaries, start=1):
        row_idx = start_row + index - 1
        is_total = summary.is_total
        values: list[object] = [
            "" if is_total else index,
            summary.district_code,
            summary.district_name,
            summary.debtors_count,
            summary.total_debt_sum,
            summary.current_debt_sum,
            summary.overdue_sum,
            summary.with_overdue_count,
            summary.without_overdue_count,
            summary.avg_debt,
            summary.overdue_share_pct / 100,
            summary.max_overdue,
            summary.inspectors_count,
        ]

        row_fill = TOTAL_ROW_FILL if is_total else (ALT_ROW_FILL if index % 2 == 0 else WHITE_FILL)
        row_font = TOTAL_FONT if is_total else DATA_FONT

        for col_idx, value in enumerate(values, start=1):
            cell = ws.cell(row_idx, col_idx, value=value)
            cell.font = row_font
            cell.fill = row_fill
            cell.border = THIN_BORDER

            if col_idx in (1, 2, 4, 8, 9, 13):
                cell.alignment = Alignment(horizontal="center", vertical="center")
                if col_idx in (4, 8, 9, 13):
                    cell.number_format = INTEGER_FORMAT
            elif col_idx == 11:
                cell.alignment = Alignment(horizontal="center", vertical="center")
                cell.number_format = PERCENT_FORMAT
            elif col_idx in (5, 6, 7, 10, 12):
                cell.alignment = Alignment(horizontal="right", vertical="center")
                cell.number_format = MONEY_FORMAT
            else:
                cell.alignment = Alignment(horizontal="left", vertical="center")

    _apply_summary_column_widths(ws)
    ws.freeze_panes = f"A{start_row}"
    ws.auto_filter.ref = f"A{header_row}:{last_col}{header_row}"
    ws.sheet_view.showGridLines = False


def _apply_summary_column_widths(ws: Worksheet) -> None:
    widths = {
        1: 5,
        2: 11,
        3: 18,
        4: 14,
        5: 20,
        6: 20,
        7: 22,
        8: 16,
        9: 16,
        10: 16,
        11: 14,
        12: 16,
        13: 12,
    }
    for col_idx, width in widths.items():
        ws.column_dimensions[get_column_letter(col_idx)].width = width


def _sort_by_overdue(rows: list[DebtorRow]) -> list[DebtorRow]:
    return sorted(
        rows,
        key=lambda item: item.overdue if item.overdue is not None else float("-inf"),
        reverse=True,
    )


def _find_header_row(ws: Worksheet) -> int | None:
    for row_idx in range(1, min(ws.max_row, 80) + 1):
        value = ws.cell(row_idx, 1).value
        if isinstance(value, str) and "№" in value and "п/п" in value:
            return row_idx
    return None


def _write_sheet(ws: Worksheet, rows: list[DebtorRow]) -> None:
    _write_headers(ws)
    _write_data_rows(ws, rows)
    _apply_column_widths(ws, rows)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(TEMPLATE_HEADERS))}1"
    ws.sheet_view.showGridLines = False


def _write_headers(ws: Worksheet) -> None:
    align = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[1].height = 32

    for col_idx, header in enumerate(TEMPLATE_HEADERS, start=1):
        cell = ws.cell(1, col_idx, value=header)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = align
        cell.border = THIN_BORDER


def _write_data_rows(ws: Worksheet, rows: list[DebtorRow]) -> None:
    for index, item in enumerate(rows, start=1):
        row_idx = index + 1
        values: list[object] = [
            index,
            item.district_name,
            item.consumer_code,
            item.consumer_name,
            item.total_debt,
            item.current_debt,
            item.overdue,
            item.address,
            item.inspector,
        ]

        is_alt = index % 2 == 0
        row_fill = ALT_ROW_FILL if is_alt else WHITE_FILL

        for col_idx, value in enumerate(values, start=1):
            cell = ws.cell(row_idx, col_idx, value=value)
            cell.font = DATA_FONT
            cell.border = THIN_BORDER

            if col_idx == 7 and isinstance(value, (int, float)) and value > 0:
                cell.fill = OVERDUE_FILL
            else:
                cell.fill = row_fill

            if col_idx == 1:
                cell.alignment = Alignment(horizontal="center", vertical="center")
                cell.number_format = INTEGER_FORMAT
            elif col_idx in (5, 6, 7):
                cell.alignment = Alignment(horizontal="right", vertical="center")
                cell.number_format = MONEY_FORMAT
            elif col_idx == 3:
                cell.alignment = Alignment(horizontal="center", vertical="center")
            else:
                cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=False)


def _apply_column_widths(ws: Worksheet, rows: list[DebtorRow]) -> None:
    widths = dict(MIN_COLUMN_WIDTHS)

    for col_idx, header in enumerate(TEMPLATE_HEADERS, start=1):
        widths[col_idx] = max(widths[col_idx], _text_width(header))

    for index, item in enumerate(rows, start=1):
        display_values = [
            str(index),
            item.district_name or "",
            item.consumer_code or "",
            item.consumer_name or "",
            _format_money(item.total_debt),
            _format_money(item.current_debt),
            _format_money(item.overdue),
            item.address or "",
            item.inspector or "",
        ]
        for col_idx, text in enumerate(display_values, start=1):
            widths[col_idx] = max(widths[col_idx], _text_width(text))

    for col_idx, width in widths.items():
        col_letter = get_column_letter(col_idx)
        ws.column_dimensions[col_letter].width = min(width + 2, MAX_COLUMN_WIDTH)


def _positive_balance(value: float | None) -> float:
    """Plus balance only: negative saldo (overpayment) is excluded from totals."""
    if value is None or value <= 0:
        return 0.0
    return value


def _format_money(value: float | None) -> str:
    if value is None:
        return ""
    formatted = f"{value:,.2f}"
    integer_part, decimal_part = formatted.split(".")
    integer_part = integer_part.replace(",", " ")
    return f"{integer_part},{decimal_part}"


def _text_width(text: str) -> float:
    if not text:
        return 0
    # Approximate Excel column width: latin chars ~1, cyrillic ~1.1
    width = 0.0
    for char in text:
        width += 1.15 if ord(char) > 127 else 1.0
    return width


def _safe_sheet_name(name: str) -> str:
    for char in (":", "\\", "/", "?", "*", "[", "]"):
        name = name.replace(char, " ")
    name = " ".join(name.split()).strip().strip('"')
    return name[:31] if len(name) > 31 else name


def _to_str(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text if text else None


def _to_float(value: object) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        try:
            return float(str(value).replace(" ", "").replace(",", "."))
        except (TypeError, ValueError):
            return None
