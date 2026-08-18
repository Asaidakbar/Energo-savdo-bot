"""Inspector disconnect tasks from Обобщение.xlsx district sheets."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from app.billing.aggregate_workbook import DEFAULT_OUTPUT_PATH, TEMPLATE_HEADERS
from app.billing.districts import District

HEADER_FILL = PatternFill("solid", fgColor="1F4E79")
HEADER_FONT = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
DATA_FONT = Font(name="Calibri", size=11)
ALT_ROW_FILL = PatternFill("solid", fgColor="F5F9FC")
WHITE_FILL = PatternFill("solid", fgColor="FFFFFF")
OVERDUE_FILL = PatternFill("solid", fgColor="FFF2CC")
MONEY_FORMAT = "#,##0.00"
THIN_BORDER = Border(
    left=Side(style="thin", color="B4C6E7"),
    right=Side(style="thin", color="B4C6E7"),
    top=Side(style="thin", color="B4C6E7"),
    bottom=Side(style="thin", color="B4C6E7"),
)

TASK_HEADERS = (
    "№",
    "Код потребителя",
    "Наименование",
    "Общий долг",
    "Текущий долг",
    "Просрочка",
    "Адрес",
)


@dataclass(frozen=True, slots=True)
class InspectorInfo:
    name: str
    debtors_count: int


@dataclass(frozen=True, slots=True)
class InspectorDebtor:
    consumer_code: str
    consumer_name: str
    total_debt: float | None
    current_debt: float | None
    overdue: float | None
    address: str
    inspector: str


class InspectorTaskError(RuntimeError):
    """Raised when Обобщение.xlsx cannot provide inspector task data."""


def summary_workbook_path(path: Path | None = None) -> Path:
    return path or DEFAULT_OUTPUT_PATH


def list_inspectors(
    district: District,
    *,
    workbook_path: Path | None = None,
) -> list[InspectorInfo]:
    """Unique inspectors for a district sheet, sorted by debtors count desc."""
    rows = _load_district_rows(district, workbook_path=workbook_path)
    counts: dict[str, int] = {}
    for row in rows:
        if not row.inspector:
            continue
        counts[row.inspector] = counts.get(row.inspector, 0) + 1
    inspectors = [
        InspectorInfo(name=name, debtors_count=count)
        for name, count in counts.items()
    ]
    inspectors.sort(key=lambda item: (-item.debtors_count, item.name.casefold()))
    return inspectors


def debtors_for_inspector(
    district: District,
    inspector: str,
    *,
    workbook_path: Path | None = None,
) -> list[InspectorDebtor]:
    """Debtors assigned to one inspector in a district sheet."""
    target = inspector.strip()
    rows = _load_district_rows(district, workbook_path=workbook_path)
    matched = [row for row in rows if row.inspector == target]
    matched.sort(
        key=lambda item: item.overdue if item.overdue is not None else float("-inf"),
        reverse=True,
    )
    return matched


def build_inspector_task_xlsx(
    district: District,
    inspector: str,
    *,
    output_path: Path,
    workbook_path: Path | None = None,
) -> tuple[Path, int]:
    """Write Excel task list for one inspector. Returns (path, debtor_count)."""
    debtors = debtors_for_inspector(
        district,
        inspector,
        workbook_path=workbook_path,
    )
    if not debtors:
        msg = (
            f"{district.name} tumanda «{inspector}» uchun qarzdor topilmadi. "
            "Обобщение.xlsx ni yangilang."
        )
        raise InspectorTaskError(msg)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = _safe_sheet_name(district.name)

    align = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[1].height = 32
    for col_idx, header in enumerate(TASK_HEADERS, start=1):
        cell = ws.cell(1, col_idx, value=header)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = align
        cell.border = THIN_BORDER

    for index, item in enumerate(debtors, start=1):
        row_idx = index + 1
        values: list[object] = [
            index,
            item.consumer_code,
            item.consumer_name,
            item.total_debt,
            item.current_debt,
            item.overdue,
            item.address,
        ]
        row_fill = ALT_ROW_FILL if index % 2 == 0 else WHITE_FILL
        for col_idx, value in enumerate(values, start=1):
            cell = ws.cell(row_idx, col_idx, value=value)
            cell.font = DATA_FONT
            cell.border = THIN_BORDER
            if col_idx == 6 and isinstance(value, (int, float)) and value > 0:
                cell.fill = OVERDUE_FILL
            else:
                cell.fill = row_fill
            if col_idx == 1:
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif col_idx in (4, 5, 6):
                cell.alignment = Alignment(horizontal="right", vertical="center")
                cell.number_format = MONEY_FORMAT
            elif col_idx == 2:
                cell.alignment = Alignment(horizontal="center", vertical="center")
            else:
                cell.alignment = Alignment(horizontal="left", vertical="center")

    widths = {1: 6, 2: 16, 3: 36, 4: 16, 5: 16, 6: 16, 7: 36}
    for col_idx, width in widths.items():
        ws.column_dimensions[get_column_letter(col_idx)].width = width
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(TASK_HEADERS))}1"
    wb.save(output_path)
    return output_path, len(debtors)


def format_disconnect_task_message(
    *,
    district: District,
    inspector: str,
    debtors_count: int,
) -> str:
    return (
        "⚡ <b>TOPSHIRIQ — SVET O‘CHIRISH</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"🏙 <b>{district.name}</b>\n"
        f"👷 <b>{inspector}</b>\n"
        f"📦 <b>{debtors_count}</b> ta qarzdor\n\n"
        "Shu abonentlar oldiga boring va <b>svetni o‘chiring</b>.\n"
        "Quyida Excel ro‘yxat."
    )


def _load_district_rows(
    district: District,
    *,
    workbook_path: Path | None = None,
) -> list[InspectorDebtor]:
    path = summary_workbook_path(workbook_path)
    if not path.exists():
        msg = (
            "Обобщение.xlsx topilmadi. Avval Billingdan yangilang "
            "yoki python het.py ni ishga tushiring."
        )
        raise InspectorTaskError(msg)

    wb = load_workbook(path, data_only=True, read_only=True)
    try:
        sheet_name = _find_district_sheet(wb.sheetnames, district)
        if sheet_name is None:
            msg = f"Обобщение.xlsx da «{district.name}» sheet topilmadi."
            raise InspectorTaskError(msg)

        ws = wb[sheet_name]
        rows_iter = ws.iter_rows(min_row=1, values_only=True)
        try:
            header = next(rows_iter)
        except StopIteration:
            return []

        if not _is_template_header(header):
            msg = (
                f"«{sheet_name}» sheet formati noto‘g‘ri "
                "(kutildi: Обобщение shablon ustunlari)."
            )
            raise InspectorTaskError(msg)

        result: list[InspectorDebtor] = []
        for row in rows_iter:
            if not row or len(row) < 9:
                continue
            consumer_code = _to_str(row[2])
            if not consumer_code:
                continue
            result.append(
                InspectorDebtor(
                    consumer_code=consumer_code,
                    consumer_name=_to_str(row[3]) or "—",
                    total_debt=_to_float(row[4]),
                    current_debt=_to_float(row[5]),
                    overdue=_to_float(row[6]),
                    address=_to_str(row[7]) or "—",
                    inspector=_to_str(row[8]),
                )
            )
        return result
    finally:
        wb.close()


def _find_district_sheet(sheetnames: list[str], district: District) -> str | None:
    exact = district.name
    if exact in sheetnames:
        return exact
    short = district.name.replace(" TET", "").strip()
    for name in sheetnames:
        if name.replace(" TET", "").strip().casefold() == short.casefold():
            return name
    safe = _safe_sheet_name(district.name)
    if safe in sheetnames:
        return safe
    return None


def _is_template_header(header: tuple[object, ...] | list[object]) -> bool:
    if not header or len(header) < len(TEMPLATE_HEADERS):
        return False
    for expected, actual in zip(TEMPLATE_HEADERS, header, strict=False):
        if str(actual or "").strip() != expected:
            return False
    return True


def _safe_sheet_name(name: str) -> str:
    cleaned = name.strip()[:31]
    for ch in (":", "\\", "/", "?", "*", "[", "]"):
        cleaned = cleaned.replace(ch, "_")
    return cleaned or "Sheet"


def _to_str(value: object) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _to_float(value: object) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(" ", "").replace(",", ".")
    try:
        return float(text)
    except ValueError:
        return None
