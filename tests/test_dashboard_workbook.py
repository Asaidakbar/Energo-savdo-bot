"""Tests for dashboard workbook generation."""

from __future__ import annotations

from pathlib import Path

import openpyxl

from app.billing.aggregate_workbook import (
    SUMMARY_HEADERS,
    SUMMARY_SHEET_NAME,
    DistrictSummary,
    create_aggregate_workbook,
)
from app.billing.dashboard_workbook import (
    create_dashboard_from_summary,
    create_dashboard_workbook,
    load_operational_summaries,
)
from app.billing.districts import District
from app.billing.paths import BillingPeriods, DistrictExportResult


def _sample_summaries() -> list[DistrictSummary]:
    return [
        DistrictSummary(
            district_code="26269",
            district_name="MIRZO ULUGBEK TET",
            debtors_count=100,
            total_debt_sum=1_000_000_000,
            current_debt_sum=400_000_000,
            overdue_sum=300_000_000,
            with_overdue_count=60,
            without_overdue_count=40,
            avg_debt=10_000_000,
            overdue_share_pct=30.0,
            max_overdue=50_000_000,
            inspectors_count=5,
        ),
        DistrictSummary(
            district_code="26262",
            district_name="UCHTEPA TET",
            debtors_count=80,
            total_debt_sum=500_000_000,
            current_debt_sum=200_000_000,
            overdue_sum=100_000_000,
            with_overdue_count=30,
            without_overdue_count=50,
            avg_debt=6_250_000,
            overdue_share_pct=20.0,
            max_overdue=20_000_000,
            inspectors_count=3,
        ),
        DistrictSummary(
            district_code="ИТОГО",
            district_name="По городу Ташкент",
            debtors_count=180,
            total_debt_sum=1_500_000_000,
            current_debt_sum=600_000_000,
            overdue_sum=400_000_000,
            with_overdue_count=90,
            without_overdue_count=90,
            avg_debt=8_333_333,
            overdue_share_pct=26.67,
            max_overdue=50_000_000,
            inspectors_count=8,
        ),
    ]


def test_create_dashboard_workbook_has_chart_sheets(tmp_path: Path) -> None:
    output = tmp_path / "Дашборд.xlsx"
    create_dashboard_workbook(
        summaries=_sample_summaries(),
        export_date="2026-07-07",
        billing_periods=BillingPeriods(legal="Июнь 2026", household="Июль 2026"),
        output_path=output,
    )

    wb = openpyxl.load_workbook(output)
    expected = [
        "Обзор",
        "Просрочка",
        "Общий долг",
        "Текущий долг",
        "Структура долга",
        "Доля просрочки",
        "Должники",
        "Структура должников",
        "Просрочка по районам",
        "Средний долг",
        "Инспекторы",
    ]
    assert wb.sheetnames == expected
    assert len(wb["Просрочка"]._charts) == 1
    assert len(wb["Структура должников"]._charts) == 1
    assert wb["Обзор"]["A1"].value.startswith("ДАШБОРД")


def test_create_dashboard_from_summary_roundtrip(tmp_path: Path) -> None:
    export_path = tmp_path / "export.xlsx"
    _make_export_xlsx(export_path)

    district = District("26262", "UCHTEPA TET")
    summary_path = tmp_path / "Обобщение.xlsx"
    create_aggregate_workbook(
        output_path=summary_path,
        export_date="2026-07-07",
        billing_periods=BillingPeriods(legal="Июнь 2026", household="Июль 2026"),
        district_results=[
            DistrictExportResult(
                district=district,
                status="ok",
                archive_copy=str(export_path),
            )
        ],
    )

    dashboard_path = create_dashboard_from_summary(
        source_path=summary_path,
        output_path=tmp_path / "Дашборд.xlsx",
    )
    summaries, export_date, periods = load_operational_summaries(summary_path)

    assert dashboard_path.exists()
    assert export_date == "2026-07-07"
    assert periods.legal == "Июнь 2026"
    assert len([item for item in summaries if not item.is_total]) == 1


def _make_export_xlsx(path: Path) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A9"] = "№ п/п"
    ws["A12"] = "1"
    ws["B12"] = "101"
    ws["C12"] = "Consumer"
    ws["F12"] = 1_000_000
    ws["G12"] = 100_000
    ws["H12"] = 50_000
    ws["O12"] = "6201-Inspector"
    ws["T12"] = "Address"
    wb.save(path)
