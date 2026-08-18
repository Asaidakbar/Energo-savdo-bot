from __future__ import annotations

from pathlib import Path

import openpyxl

from app.billing.aggregate_workbook import (
    DebtorRow,
    create_aggregate_workbook,
    parse_debtors_export_xlsx,
)
from app.billing.districts import District
from app.billing.paths import BillingPeriods, DistrictExportResult


def _make_export_xlsx(path: Path, *, overdue_values: list[float]) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "report"

    ws["A9"] = "№ п/п"
    ws["B9"] = "Код"
    ws["C9"] = "Наименование потребителя"
    ws["F9"] = "ОБЩАЯ ЗАДОЛЖЕННОСТЬ с предоплатой"
    ws["G10"] = "Сальдо э/энергия"
    ws["H10"] = "Просрочено"
    ws["A11"] = 1

    for index, overdue in enumerate(overdue_values, start=1):
        row = 11 + index
        ws.cell(row, 1, str(index))
        ws.cell(row, 2, f"10{index}")
        ws.cell(row, 3, f"CONSUMER {index}")
        ws.cell(row, 6, 1000 + index)
        ws.cell(row, 7, 100 + index)
        ws.cell(row, 8, overdue)
        ws.cell(row, 20, f"Address {index}")
        ws.cell(row, 15, f"62{index:02d}-Inspector Name")

    wb.save(path)


def test_parse_debtors_export_xlsx(tmp_path: Path) -> None:
    export_path = tmp_path / "export.xlsx"
    _make_export_xlsx(export_path, overdue_values=[50.0, 200.0, 10.0])

    district = District("26262", "UCHTEPA TET")
    rows = parse_debtors_export_xlsx(export_path, district=district)

    assert len(rows) == 3
    assert rows[0].consumer_code == "101"
    assert rows[0].address == "Address 1"
    assert rows[0].inspector == "6201-Inspector Name"
    assert rows[0].overdue == 50.0


def test_money_format_and_width_helpers() -> None:
    from app.billing.aggregate_workbook import _format_money, _text_width

    assert _format_money(1234567.89) == "1 234 567,89"
    assert _text_width("АБВ") > 3


def test_create_aggregate_workbook_sorted_and_template_headers(
    tmp_path: Path,
) -> None:
    export_path = tmp_path / "district.xlsx"
    _make_export_xlsx(export_path, overdue_values=[100.0, 500.0, 300.0])

    district = District("26262", "UCHTEPA TET")
    results = [
        DistrictExportResult(
            district=district,
            status="ok",
            archive_copy=str(export_path),
        )
    ]

    output = tmp_path / "Обобщение.xlsx"

    create_aggregate_workbook(
        output_path=output,
        export_date="2026-07-07",
        billing_periods=BillingPeriods(legal="Июнь 2026", household="Июль 2026"),
        district_results=results,
    )

    wb = openpyxl.load_workbook(output)
    assert wb.sheetnames[0] == "Оперативная сводка"
    assert wb.sheetnames[1] == "Общий"
    assert wb["Оперативная сводка"]["A1"].value.startswith("ОПЕРАТИВНАЯ СВОДКА")

    overdue_values = [wb["Общий"].cell(r, 7).value for r in range(2, 5)]
    assert overdue_values == [500.0, 300.0, 100.0]
    assert wb["Общий"].cell(2, 5).number_format == "#,##0.00"
    assert (wb["Общий"].column_dimensions["E"].width or 0) >= 18


def test_build_operational_summaries() -> None:
    from app.billing.aggregate_workbook import build_operational_summaries
    from app.billing.districts import District

    district = District("26262", "UCHTEPA TET")
    rows = [
        DebtorRow(
            district_code="26262",
            district_name="UCHTEPA TET",
            consumer_code="1",
            consumer_name="A",
            total_debt=1000.0,
            current_debt=200.0,
            overdue=100.0,
            address="addr",
            inspector="6201-X",
        ),
        DebtorRow(
            district_code="26262",
            district_name="UCHTEPA TET",
            consumer_code="2",
            consumer_name="B",
            total_debt=500.0,
            current_debt=50.0,
            overdue=0.0,
            address="addr2",
            inspector="6202-Y",
        ),
    ]
    results = [
        DistrictExportResult(district=district, status="ok", archive_copy="x"),
    ]
    summaries = build_operational_summaries({district.slug: rows}, results)

    assert len(summaries) == 2
    assert summaries[0].debtors_count == 2
    assert summaries[0].total_debt_sum == 1500.0
    assert summaries[0].current_debt_sum == 250.0
    assert summaries[0].overdue_sum == 100.0
    assert summaries[0].with_overdue_count == 1
    assert summaries[0].without_overdue_count == 1
    assert summaries[1].is_total
    assert summaries[1].debtors_count == 2


def test_positive_balance_excludes_negative_current_debt() -> None:
    from app.billing.aggregate_workbook import _positive_balance, build_operational_summaries
    from app.billing.districts import District

    assert _positive_balance(100.0) == 100.0
    assert _positive_balance(-50.0) == 0.0
    assert _positive_balance(0.0) == 0.0
    assert _positive_balance(None) == 0.0

    district = District("26262", "UCHTEPA TET")
    rows = [
        DebtorRow(
            district_code="26262",
            district_name="UCHTEPA TET",
            consumer_code="1",
            consumer_name="A",
            total_debt=1000.0,
            current_debt=-500.0,
            overdue=100.0,
            address="addr",
            inspector="6201-X",
        ),
        DebtorRow(
            district_code="26262",
            district_name="UCHTEPA TET",
            consumer_code="2",
            consumer_name="B",
            total_debt=500.0,
            current_debt=300.0,
            overdue=0.0,
            address="addr2",
            inspector="6202-Y",
        ),
    ]
    summaries = build_operational_summaries(
        {district.slug: rows},
        [DistrictExportResult(district=district, status="ok", archive_copy="x")],
    )

    assert summaries[0].current_debt_sum == 300.0
