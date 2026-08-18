"""Tests for inspector disconnect task helpers."""

from __future__ import annotations

from pathlib import Path

import openpyxl
import pytest

from app.billing.aggregate_workbook import TEMPLATE_HEADERS
from app.billing.districts import District
from app.billing.inspector_tasks import (
    InspectorTaskError,
    build_inspector_task_xlsx,
    debtors_for_inspector,
    format_disconnect_task_message,
    list_inspectors,
)


def _make_summary_workbook(path: Path) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "UCHTEPA TET"
    for col, header in enumerate(TEMPLATE_HEADERS, start=1):
        ws.cell(1, col, header)

    samples = [
        (1, "UCHTEPA TET", "1001", "OOO ALPHA", 1000.0, 800.0, 500.0, "Addr 1", "6204-IVANOV"),
        (2, "UCHTEPA TET", "1002", "OOO BETA", 2000.0, 1500.0, 1200.0, "Addr 2", "6204-IVANOV"),
        (3, "UCHTEPA TET", "1003", "OOO GAMMA", 300.0, 200.0, 50.0, "Addr 3", "0038-PETROV"),
    ]
    for row_idx, values in enumerate(samples, start=2):
        for col_idx, value in enumerate(values, start=1):
            ws.cell(row_idx, col_idx, value)
    wb.save(path)


def test_list_inspectors_sorted_by_count(tmp_path: Path) -> None:
    path = tmp_path / "Обобщение.xlsx"
    _make_summary_workbook(path)
    district = District("26262", "UCHTEPA TET")

    inspectors = list_inspectors(district, workbook_path=path)
    assert [item.name for item in inspectors] == ["6204-IVANOV", "0038-PETROV"]
    assert inspectors[0].debtors_count == 2
    assert inspectors[1].debtors_count == 1


def test_debtors_for_inspector_filters(tmp_path: Path) -> None:
    path = tmp_path / "Обобщение.xlsx"
    _make_summary_workbook(path)
    district = District("26262", "UCHTEPA TET")

    rows = debtors_for_inspector(district, "6204-IVANOV", workbook_path=path)
    assert len(rows) == 2
    assert rows[0].consumer_name == "OOO BETA"  # higher overdue first
    assert all(row.inspector == "6204-IVANOV" for row in rows)


def test_build_inspector_task_xlsx(tmp_path: Path) -> None:
    source = tmp_path / "Обобщение.xlsx"
    _make_summary_workbook(source)
    district = District("26262", "UCHTEPA TET")
    out = tmp_path / "task.xlsx"

    path, count = build_inspector_task_xlsx(
        district,
        "6204-IVANOV",
        output_path=out,
        workbook_path=source,
    )
    assert path.exists()
    assert count == 2

    wb = openpyxl.load_workbook(path)
    ws = wb.active
    assert ws.cell(1, 3).value == "Наименование"
    assert ws.cell(2, 2).value == "1002"
    assert ws.cell(2, 3).value == "OOO BETA"
    wb.close()


def test_missing_workbook_raises(tmp_path: Path) -> None:
    district = District("26262", "UCHTEPA TET")
    with pytest.raises(InspectorTaskError, match="Обобщение.xlsx"):
        list_inspectors(district, workbook_path=tmp_path / "missing.xlsx")


def test_format_disconnect_task_message() -> None:
    district = District("26262", "UCHTEPA TET")
    text = format_disconnect_task_message(
        district=district,
        inspector="6204-IVANOV",
        debtors_count=12,
    )
    assert "SVET" in text.upper() or "o‘chiring" in text
    assert "6204-IVANOV" in text
    assert "12" in text
    assert "UCHTEPA" in text
