"""Excel dashboard with charts built from the operational summary."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.chart import BarChart, PieChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.chart.series import DataPoint
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from app.billing.aggregate_workbook import (
    SUMMARY_HEADERS,
    SUMMARY_SHEET_NAME,
    DistrictSummary,
    INTEGER_FORMAT,
    MONEY_FORMAT,
    PERCENT_FORMAT,
)
from app.billing.paths import BillingPeriods

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SOURCE_PATH = PROJECT_ROOT / "Обобщение.xlsx"
DEFAULT_DASHBOARD_PATH = PROJECT_ROOT / "Дашборд.xlsx"

TITLE_FONT = Font(name="Calibri", size=16, bold=True, color="1F4E79")
SUBTITLE_FONT = Font(name="Calibri", size=11, color="44546A")
KPI_LABEL_FONT = Font(name="Calibri", size=10, color="44546A")
KPI_VALUE_FONT = Font(name="Calibri", size=14, bold=True, color="1F4E79")
TABLE_HEADER_FONT = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
TABLE_FONT = Font(name="Calibri", size=10)
HEADER_FILL = PatternFill("solid", fgColor="1F4E79")
KPI_FILL = PatternFill("solid", fgColor="F5F9FC")
THIN_BORDER = Border(
    left=Side(style="thin", color="B4C6E7"),
    right=Side(style="thin", color="B4C6E7"),
    top=Side(style="thin", color="B4C6E7"),
    bottom=Side(style="thin", color="B4C6E7"),
)

CHART_COLORS = (
    "1F4E79",
    "2E75B6",
    "ED7D31",
    "70AD47",
    "5B9BD5",
    "A5A5A5",
    "FFC000",
    "C55A11",
    "264478",
    "9DC3E6",
    "548235",
    "7F7F7F",
)

SUMMARY_COL = {name: index + 1 for index, name in enumerate(SUMMARY_HEADERS)}


@dataclass(frozen=True, slots=True)
class DashboardContext:
    summaries: list[DistrictSummary]
    districts: list[DistrictSummary]
    total: DistrictSummary | None
    export_date: str
    billing_periods: BillingPeriods


def create_dashboard_workbook(
    *,
    summaries: list[DistrictSummary],
    export_date: str,
    billing_periods: BillingPeriods,
    output_path: Path = DEFAULT_DASHBOARD_PATH,
) -> Path:
    """Create a standalone dashboard workbook with one chart per sheet."""
    ctx = _build_context(summaries, export_date, billing_periods)
    if not ctx.districts:
        msg = "Нет данных по районам для построения дашборда"
        raise ValueError(msg)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    wb.remove(wb.active)

    _write_overview_sheet(wb.create_sheet("Обзор", 0), ctx)
    _write_overdue_bar_sheet(wb.create_sheet("Просрочка", 1), ctx)
    _write_total_debt_bar_sheet(wb.create_sheet("Общий долг", 2), ctx)
    _write_current_debt_bar_sheet(wb.create_sheet("Текущий долг", 3), ctx)
    _write_stacked_debt_sheet(wb.create_sheet("Структура долга", 4), ctx)
    _write_overdue_share_bar_sheet(wb.create_sheet("Доля просрочки", 5), ctx)
    _write_debtors_bar_sheet(wb.create_sheet("Должники", 6), ctx)
    _write_debtors_pie_sheet(wb.create_sheet("Структура должников", 7), ctx)
    _write_overdue_pie_sheet(wb.create_sheet("Просрочка по районам", 8), ctx)
    _write_avg_debt_bar_sheet(wb.create_sheet("Средний долг", 9), ctx)
    _write_inspectors_bar_sheet(wb.create_sheet("Инспекторы", 10), ctx)

    wb.save(output_path)
    return output_path


def create_dashboard_from_summary(
    *,
    source_path: Path = DEFAULT_SOURCE_PATH,
    output_path: Path = DEFAULT_DASHBOARD_PATH,
) -> Path:
    """Build dashboard by reading the operational summary from Обобщение.xlsx."""
    summaries, export_date, billing_periods = load_operational_summaries(source_path)
    return create_dashboard_workbook(
        summaries=summaries,
        export_date=export_date,
        billing_periods=billing_periods,
        output_path=output_path,
    )


def load_operational_summaries(
    source_path: Path,
) -> tuple[list[DistrictSummary], str, BillingPeriods]:
    """Parse district summaries from the summary sheet of Обобщение.xlsx."""
    wb = load_workbook(source_path, data_only=True)
    if SUMMARY_SHEET_NAME not in wb.sheetnames:
        msg = f"Лист «{SUMMARY_SHEET_NAME}» не найден в {source_path}"
        raise ValueError(msg)

    ws = wb[SUMMARY_SHEET_NAME]
    export_date, billing_periods = _read_summary_metadata(ws)

    summaries: list[DistrictSummary] = []
    for row_idx in range(5, ws.max_row + 1):
        district_code = _cell_str(ws, row_idx, SUMMARY_COL["Код района"])
        if not district_code:
            continue

        summaries.append(
            DistrictSummary(
                district_code=district_code,
                district_name=_cell_str(ws, row_idx, SUMMARY_COL["Район"]) or district_code,
                debtors_count=_cell_int(ws, row_idx, SUMMARY_COL["Кол-во должников"]),
                total_debt_sum=_cell_float(ws, row_idx, SUMMARY_COL["Общая задолженность"]),
                current_debt_sum=_cell_float(ws, row_idx, SUMMARY_COL["Текущая задолженность"]),
                overdue_sum=_cell_float(ws, row_idx, SUMMARY_COL["Просроченная задолженность"]),
                with_overdue_count=_cell_int(ws, row_idx, SUMMARY_COL["Кол-во с просрочкой"]),
                without_overdue_count=_cell_int(ws, row_idx, SUMMARY_COL["Кол-во без просрочки"]),
                avg_debt=_cell_float(ws, row_idx, SUMMARY_COL["Средний долг"]),
                overdue_share_pct=_cell_percent(ws, row_idx, SUMMARY_COL["Доля просрочки, %"]),
                max_overdue=_cell_float(ws, row_idx, SUMMARY_COL["Макс. просрочка"]),
                inspectors_count=_cell_int(ws, row_idx, SUMMARY_COL["Инспекторов"]),
            )
        )

    if not summaries:
        msg = f"На листе «{SUMMARY_SHEET_NAME}» нет строк с данными"
        raise ValueError(msg)

    return summaries, export_date, billing_periods


def _build_context(
    summaries: list[DistrictSummary],
    export_date: str,
    billing_periods: BillingPeriods,
) -> DashboardContext:
    districts = [item for item in summaries if not item.is_total]
    total = next((item for item in summaries if item.is_total), None)
    if total is None and districts:
        total = districts[-1]
    return DashboardContext(
        summaries=summaries,
        districts=districts,
        total=total if total and total.is_total else None,
        export_date=export_date,
        billing_periods=billing_periods,
    )


def _read_summary_metadata(ws: Worksheet) -> tuple[str, BillingPeriods]:
    subtitle = str(ws["A2"].value or "")
    export_date = "—"
    legal = None
    household = None

    if "Дата выгрузки:" in subtitle:
        part = subtitle.split("Дата выгрузки:", 1)[1].strip()
        export_date = part.split("|", 1)[0].strip()
    if "Период Юр:" in subtitle:
        legal = subtitle.split("Период Юр:", 1)[1].split("|", 1)[0].strip()
    if "Период Быт:" in subtitle:
        household = subtitle.split("Период Быт:", 1)[1].strip()

    return export_date, BillingPeriods(legal=legal, household=household)


def _write_overview_sheet(ws: Worksheet, ctx: DashboardContext) -> None:
    ws.sheet_view.showGridLines = False
    ws.column_dimensions["A"].width = 24
    ws.column_dimensions["B"].width = 22
    ws.column_dimensions["C"].width = 4
    ws.column_dimensions["D"].width = 24
    ws.column_dimensions["E"].width = 22

    ws["A1"] = "ДАШБОРД — ОПЕРАТИВНАЯ СВОДКА"
    ws["A1"].font = TITLE_FONT
    ws.merge_cells("A1:E1")

    subtitle = (
        f"Дата выгрузки: {ctx.export_date}  |  "
        f"Период Юр: {ctx.billing_periods.legal or '—'}  |  "
        f"Период Быт: {ctx.billing_periods.household or '—'}"
    )
    ws["A2"] = subtitle
    ws["A2"].font = SUBTITLE_FONT
    ws.merge_cells("A2:E2")

    total = ctx.total
    if total is None:
        return

    kpis = [
        ("Районов", len(ctx.districts)),
        ("Должников", total.debtors_count),
        ("Общая задолженность", total.total_debt_sum, MONEY_FORMAT),
        ("Текущая задолженность", total.current_debt_sum, MONEY_FORMAT),
        ("Просроченная задолженность", total.overdue_sum, MONEY_FORMAT),
        ("Доля просрочки", total.overdue_share_pct / 100, PERCENT_FORMAT),
        ("С просрочкой", total.with_overdue_count, INTEGER_FORMAT),
        ("Без просрочки", total.without_overdue_count, INTEGER_FORMAT),
        ("Средний долг", total.avg_debt, MONEY_FORMAT),
        ("Инспекторов", total.inspectors_count, INTEGER_FORMAT),
    ]

    row = 4
    for index, item in enumerate(kpis):
        label = item[0]
        value = item[1]
        fmt = item[2] if len(item) > 2 else INTEGER_FORMAT
        col_offset = 0 if index % 2 == 0 else 3
        current_row = row + (index // 2) * 3

        label_cell = ws.cell(current_row, 1 + col_offset, label)
        value_cell = ws.cell(current_row + 1, 1 + col_offset, value)
        for cell in (label_cell, value_cell):
            cell.fill = KPI_FILL
            cell.border = THIN_BORDER
        label_cell.font = KPI_LABEL_FONT
        value_cell.font = KPI_VALUE_FONT
        value_cell.number_format = fmt

    ws["A20"] = "Листы дашборда"
    ws["A20"].font = Font(name="Calibri", size=12, bold=True, color="1F4E79")
    sheets = [
        "Просрочка — столбчатая диаграмма просроченной задолженности",
        "Общий долг — общая задолженность по районам",
        "Текущий долг — плюсовое сальдо по районам",
        "Структура долга — текущая и просроченная задолженность",
        "Доля просрочки — процент просрочки по районам",
        "Должники — количество должников",
        "Структура должников — круговая диаграмма с просрочкой и без",
        "Просрочка по районам — вклад каждого района в просрочку",
        "Средний долг — средняя задолженность на одного должника",
        "Инспекторы — количество инспекторов по районам",
    ]
    for offset, text in enumerate(sheets, start=1):
        ws.cell(20 + offset, 1, f"• {text}").font = TABLE_FONT


def _write_overdue_bar_sheet(ws: Worksheet, ctx: DashboardContext) -> None:
    rows = _sorted_districts(ctx.districts, key=lambda item: item.overdue_sum)
    table_end = _write_single_series_table(
        ws,
        title="Просроченная задолженность по районам",
        subtitle="Сортировка по убыванию просрочки, млн сум",
        headers=("Район", "Просроченная задолженность"),
        rows=[(item.district_name, item.overdue_sum / 1_000_000) for item in rows],
        value_format='#,##0.00" млн"',
    )
    _add_column_chart(
        ws,
        title="Просроченная задолженность, млн сум",
        y_title="млн сум",
        data_col=2,
        cat_col=1,
        min_row=4,
        max_row=table_end,
        anchor="E3",
        color="ED7D31",
    )


def _write_total_debt_bar_sheet(ws: Worksheet, ctx: DashboardContext) -> None:
    rows = _sorted_districts(ctx.districts, key=lambda item: item.total_debt_sum)
    table_end = _write_single_series_table(
        ws,
        title="Общая задолженность по районам",
        subtitle="Сортировка по убыванию общего долга, млрд сум",
        headers=("Район", "Общая задолженность"),
        rows=[(item.district_name, item.total_debt_sum / 1_000_000_000) for item in rows],
        value_format='#,##0.00" млрд"',
    )
    _add_column_chart(
        ws,
        title="Общая задолженность, млрд сум",
        y_title="млрд сум",
        data_col=2,
        cat_col=1,
        min_row=4,
        max_row=table_end,
        anchor="E3",
        color="1F4E79",
    )


def _write_current_debt_bar_sheet(ws: Worksheet, ctx: DashboardContext) -> None:
    rows = _sorted_districts(ctx.districts, key=lambda item: item.current_debt_sum)
    table_end = _write_single_series_table(
        ws,
        title="Текущая задолженность по районам",
        subtitle="Плюсовое сальдо, млрд сум",
        headers=("Район", "Текущая задолженность"),
        rows=[(item.district_name, item.current_debt_sum / 1_000_000_000) for item in rows],
        value_format='#,##0.00" млрд"',
    )
    _add_column_chart(
        ws,
        title="Текущая задолженность, млрд сум",
        y_title="млрд сум",
        data_col=2,
        cat_col=1,
        min_row=4,
        max_row=table_end,
        anchor="E3",
        color="2E75B6",
    )


def _write_stacked_debt_sheet(ws: Worksheet, ctx: DashboardContext) -> None:
    rows = _sorted_districts(ctx.districts, key=lambda item: item.total_debt_sum)
    ws.sheet_view.showGridLines = False
    _write_sheet_title(ws, "Структура задолженности", "Текущая и просроченная части, млрд сум")

    headers = ("Район", "Текущая", "Просроченная")
    for col_idx, header in enumerate(headers, start=1):
        _style_header(ws.cell(4, col_idx, header))

    for index, item in enumerate(rows, start=5):
        ws.cell(index, 1, item.district_name).font = TABLE_FONT
        current_cell = ws.cell(index, 2, item.current_debt_sum / 1_000_000_000)
        overdue_cell = ws.cell(index, 3, item.overdue_sum / 1_000_000_000)
        for cell in (current_cell, overdue_cell):
            cell.font = TABLE_FONT
            cell.number_format = '#,##0.00" млрд"'
            cell.border = THIN_BORDER

    _autosize_columns(ws, max_col=3, min_row=4, max_row=4 + len(rows))
    table_end = 4 + len(rows)

    chart = BarChart()
    chart.type = "col"
    chart.grouping = "stacked"
    chart.overlap = 100
    chart.title = "Структура задолженности, млрд сум"
    chart.y_axis.title = "млрд сум"
    chart.x_axis.title = "Район"
    chart.style = 10
    chart.height = 12
    chart.width = 22
    chart.legend.position = "b"

    current_data = Reference(ws, min_col=2, min_row=4, max_row=table_end)
    overdue_data = Reference(ws, min_col=3, min_row=4, max_row=table_end)
    categories = Reference(ws, min_col=1, min_row=5, max_row=table_end)
    chart.add_data(current_data, titles_from_data=True)
    chart.add_data(overdue_data, titles_from_data=True)
    chart.set_categories(categories)
    _color_series(chart.series[0], "2E75B6")
    _color_series(chart.series[1], "ED7D31")
    ws.add_chart(chart, "E3")


def _write_overdue_share_bar_sheet(ws: Worksheet, ctx: DashboardContext) -> None:
    rows = _sorted_districts(ctx.districts, key=lambda item: item.overdue_share_pct)
    table_end = _write_single_series_table(
        ws,
        title="Доля просрочки по районам",
        subtitle="Процент просроченной задолженности от общего долга",
        headers=("Район", "Доля просрочки, %"),
        rows=[(item.district_name, item.overdue_share_pct / 100) for item in rows],
        value_format=PERCENT_FORMAT,
    )
    _add_column_chart(
        ws,
        title="Доля просрочки, %",
        y_title="%",
        data_col=2,
        cat_col=1,
        min_row=4,
        max_row=table_end,
        anchor="E3",
        color="C55A11",
        number_format=PERCENT_FORMAT,
    )


def _write_debtors_bar_sheet(ws: Worksheet, ctx: DashboardContext) -> None:
    rows = _sorted_districts(ctx.districts, key=lambda item: item.debtors_count)
    table_end = _write_single_series_table(
        ws,
        title="Количество должников по районам",
        subtitle="Сортировка по убыванию",
        headers=("Район", "Кол-во должников"),
        rows=[(item.district_name, item.debtors_count) for item in rows],
        value_format=INTEGER_FORMAT,
    )
    _add_column_chart(
        ws,
        title="Количество должников",
        y_title="чел.",
        data_col=2,
        cat_col=1,
        min_row=4,
        max_row=table_end,
        anchor="E3",
        color="70AD47",
        number_format=INTEGER_FORMAT,
    )


def _write_debtors_pie_sheet(ws: Worksheet, ctx: DashboardContext) -> None:
    total = ctx.total
    if total is None:
        return

    ws.sheet_view.showGridLines = False
    _write_sheet_title(ws, "Структура должников", "Доля должников с просрочкой и без просрочки (по городу)")

    headers = ("Категория", "Кол-во")
    for col_idx, header in enumerate(headers, start=1):
        _style_header(ws.cell(4, col_idx, header))

    rows = [
        ("С просрочкой", total.with_overdue_count),
        ("Без просрочки", total.without_overdue_count),
    ]
    for index, (label, value) in enumerate(rows, start=5):
        ws.cell(index, 1, label).font = TABLE_FONT
        cell = ws.cell(index, 2, value)
        cell.font = TABLE_FONT
        cell.number_format = INTEGER_FORMAT
        cell.border = THIN_BORDER

    chart = PieChart()
    chart.title = "Должники: с просрочкой / без"
    chart.style = 10
    chart.height = 11
    chart.width = 16
    data = Reference(ws, min_col=2, min_row=4, max_row=6)
    categories = Reference(ws, min_col=1, min_row=5, max_row=6)
    chart.add_data(data, titles_from_data=True)
    chart.set_categories(categories)
    chart.dataLabels = DataLabelList()
    chart.dataLabels.showPercent = True
    chart.dataLabels.showCatName = True
    chart.legend.position = "r"
    _color_pie_slices(chart, len(rows))
    ws.add_chart(chart, "D3")


def _write_overdue_pie_sheet(ws: Worksheet, ctx: DashboardContext) -> None:
    rows = [item for item in ctx.districts if item.overdue_sum > 0]
    rows = _sorted_districts(rows, key=lambda item: item.overdue_sum)

    ws.sheet_view.showGridLines = False
    _write_sheet_title(
        ws,
        "Распределение просрочки по районам",
        "Вклад каждого района в общую просроченную задолженность",
    )

    headers = ("Район", "Просрочка")
    for col_idx, header in enumerate(headers, start=1):
        _style_header(ws.cell(4, col_idx, header))

    for index, item in enumerate(rows, start=5):
        ws.cell(index, 1, item.district_name).font = TABLE_FONT
        cell = ws.cell(index, 2, item.overdue_sum)
        cell.font = TABLE_FONT
        cell.number_format = MONEY_FORMAT
        cell.border = THIN_BORDER

    table_end = 4 + len(rows)
    ws.column_dimensions["A"].width = max(ws.column_dimensions["A"].width or 0, 28)
    ws.column_dimensions["B"].width = max(ws.column_dimensions["B"].width or 0, 22)
    chart = PieChart()
    chart.title = "Доля просрочки по районам"
    chart.style = 10
    chart.height = 12
    chart.width = 18
    data = Reference(ws, min_col=2, min_row=4, max_row=table_end)
    categories = Reference(ws, min_col=1, min_row=5, max_row=table_end)
    chart.add_data(data, titles_from_data=True)
    chart.set_categories(categories)
    chart.dataLabels = DataLabelList()
    chart.dataLabels.showPercent = True
    # Avoid overlapping labels: keep chart clean, use legend for names.
    chart.dataLabels.showCatName = False
    chart.dataLabels.showLeaderLines = False
    chart.legend.position = "r"
    _color_pie_slices(chart, len(rows))
    ws.add_chart(chart, "D3")


def _write_avg_debt_bar_sheet(ws: Worksheet, ctx: DashboardContext) -> None:
    rows = _sorted_districts(ctx.districts, key=lambda item: item.avg_debt)
    table_end = _write_single_series_table(
        ws,
        title="Средний долг на одного должника",
        subtitle="млн сум",
        headers=("Район", "Средний долг"),
        rows=[(item.district_name, item.avg_debt / 1_000_000) for item in rows],
        value_format='#,##0.00" млн"',
    )
    chart = BarChart()
    chart.type = "bar"
    chart.title = "Средний долг, млн сум"
    chart.x_axis.title = "млн сум"
    chart.y_axis.title = "Район"
    chart.style = 10
    chart.height = max(12, len(rows) * 0.8)
    chart.width = 18
    data = Reference(ws, min_col=2, min_row=4, max_row=table_end)
    categories = Reference(ws, min_col=1, min_row=5, max_row=table_end)
    chart.add_data(data, titles_from_data=True)
    chart.set_categories(categories)
    _color_series(chart.series[0], "5B9BD5")
    _color_points(chart.series[0], points_count=len(rows))
    # Names are shown on the axis; avoid clutter inside bars.
    chart.legend = None
    ws.add_chart(chart, "E3")


def _write_inspectors_bar_sheet(ws: Worksheet, ctx: DashboardContext) -> None:
    rows = _sorted_districts(ctx.districts, key=lambda item: item.inspectors_count)
    table_end = _write_single_series_table(
        ws,
        title="Количество инспекторов по районам",
        subtitle="Уникальные инспекторы в списке должников",
        headers=("Район", "Инспекторов"),
        rows=[(item.district_name, item.inspectors_count) for item in rows],
        value_format=INTEGER_FORMAT,
    )
    _add_column_chart(
        ws,
        title="Инспекторов по районам",
        y_title="чел.",
        data_col=2,
        cat_col=1,
        min_row=4,
        max_row=table_end,
        anchor="E3",
        color="548235",
        number_format=INTEGER_FORMAT,
    )


def _write_single_series_table(
    ws: Worksheet,
    *,
    title: str,
    subtitle: str,
    headers: tuple[str, str],
    rows: list[tuple[str, float | int]],
    value_format: str,
) -> int:
    ws.sheet_view.showGridLines = False
    _write_sheet_title(ws, title, subtitle)

    for col_idx, header in enumerate(headers, start=1):
        _style_header(ws.cell(4, col_idx, header))

    for index, (label, value) in enumerate(rows, start=5):
        ws.cell(index, 1, label).font = TABLE_FONT
        value_cell = ws.cell(index, 2, value)
        value_cell.font = TABLE_FONT
        value_cell.number_format = value_format
        value_cell.border = THIN_BORDER

    table_end = 4 + len(rows)
    _autosize_columns(ws, max_col=2, min_row=4, max_row=table_end)
    return table_end


def _write_sheet_title(ws: Worksheet, title: str, subtitle: str) -> None:
    ws["A1"] = title
    ws["A1"].font = TITLE_FONT
    ws["A2"] = subtitle
    ws["A2"].font = SUBTITLE_FONT


def _add_column_chart(
    ws: Worksheet,
    *,
    title: str,
    y_title: str,
    data_col: int,
    cat_col: int,
    min_row: int,
    max_row: int,
    anchor: str,
    color: str,
    number_format: str | None = None,
) -> None:
    chart = BarChart()
    chart.type = "col"
    chart.title = title
    chart.y_axis.title = y_title
    chart.x_axis.title = "Район"
    chart.style = 10
    chart.height = 12
    chart.width = 22
    chart.x_axis.tickLblRotation = 90

    data = Reference(ws, min_col=data_col, min_row=min_row, max_row=max_row)
    categories = Reference(ws, min_col=cat_col, min_row=min_row + 1, max_row=max_row)
    chart.add_data(data, titles_from_data=True)
    chart.set_categories(categories)
    if number_format:
        chart.y_axis.numFmt = number_format
    _color_series(chart.series[0], color)
    _color_points(chart.series[0], points_count=max_row - min_row)
    # District names are shown vertically on the x-axis.
    chart.legend = None
    ws.add_chart(chart, anchor)


def _style_header(cell) -> None:
    cell.font = TABLE_HEADER_FONT
    cell.fill = HEADER_FILL
    cell.alignment = Alignment(horizontal="center", vertical="center")
    cell.border = THIN_BORDER


def _sorted_districts(
    districts: list[DistrictSummary],
    *,
    key,
) -> list[DistrictSummary]:
    return sorted(districts, key=key, reverse=True)


def _autosize_columns(ws: Worksheet, *, max_col: int, min_row: int, max_row: int) -> None:
    for col_idx in range(1, max_col + 1):
        letter = get_column_letter(col_idx)
        max_len = 0
        for row_idx in range(min_row, max_row + 1):
            value = ws.cell(row_idx, col_idx).value
            if value is None:
                continue
            max_len = max(max_len, len(str(value)))
        ws.column_dimensions[letter].width = min(max(max_len + 2, 12), 36)
    # Prevent Excel ####### for money columns in dashboard tables.
    if max_col >= 1:
        ws.column_dimensions["A"].width = max(ws.column_dimensions["A"].width or 0, 24)
    if max_col >= 2:
        ws.column_dimensions["B"].width = max(ws.column_dimensions["B"].width or 0, 18)


def _color_series(series, color: str) -> None:
    series.graphicalProperties.solidFill = color


def _color_points(series, *, points_count: int) -> None:
    """Assign a distinct color for each point (district) in a single series."""
    if points_count <= 0:
        return
    series.data_points = []
    for index in range(points_count):
        point = DataPoint(idx=index)
        point.graphicalProperties.solidFill = CHART_COLORS[index % len(CHART_COLORS)]
        series.data_points.append(point)


def _apply_category_labels(series, *, position: str) -> None:
    """Show district name inside each bar/column."""
    series.dLbls = DataLabelList()
    series.dLbls.showCatName = True
    series.dLbls.showVal = False
    series.dLbls.showLegendKey = False
    series.dLbls.dLblPos = position


def _color_pie_slices(chart: PieChart, count: int) -> None:
    series = chart.series[0]
    for index in range(count):
        point = DataPoint(idx=index)
        point.graphicalProperties.solidFill = CHART_COLORS[index % len(CHART_COLORS)]
        series.data_points.append(point)




def _cell_str(ws: Worksheet, row: int, col: int) -> str | None:
    value = ws.cell(row, col).value
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _cell_float(ws: Worksheet, row: int, col: int) -> float:
    value = ws.cell(row, col).value
    if value is None:
        return 0.0
    return float(value)


def _cell_int(ws: Worksheet, row: int, col: int) -> int:
    return int(round(_cell_float(ws, row, col)))


def _cell_percent(ws: Worksheet, row: int, col: int) -> float:
    value = ws.cell(row, col).value
    if value is None:
        return 0.0
    number = float(value)
    if 0 <= number <= 1:
        return number * 100
    return number
