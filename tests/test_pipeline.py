"""Tests for the HET pipeline (no live browser)."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from app.billing.districts import District
from app.pipeline import rebuild_summary, run_pipeline


def test_run_pipeline_summary_only(tmp_path: Path, monkeypatch) -> None:
    run_dir = tmp_path / "run"
    districts_dir = run_dir / "districts" / "26262_UCHTEPA_TET"
    districts_dir.mkdir(parents=True)

    export_path = tmp_path / "export.xlsx"
    _make_minimal_export(export_path)

    manifest = {
        "run_id": "2026-07-07_120000",
        "billing_periods": {"legal": "Июнь 2026", "household": "Июль 2026"},
        "results": [
            {
                "district": {"code": "26262", "name": "UCHTEPA TET"},
                "status": "ok",
                "archive_copy": str(export_path),
            }
        ],
    }
    (run_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False),
        encoding="utf-8",
    )

    latest = {"run_dir": str(run_dir.relative_to(tmp_path))}
    latest_path = tmp_path / "data" / "exports" / "debtors" / "latest.json"
    latest_path.parent.mkdir(parents=True)
    latest_path.write_text(json.dumps(latest), encoding="utf-8")

    output_path = tmp_path / "Обобщение.xlsx"
    monkeypatch.setattr("app.pipeline.PROJECT_ROOT", tmp_path)
    monkeypatch.setattr("app.pipeline.LATEST_POINTER", latest_path)

    code = run_pipeline(
        port=9222,
        export_root=tmp_path / "exports",
        skip_existing=False,
        only_code=None,
        summary_only=True,
    )

    assert code == 0
    assert output_path.exists()


def test_rebuild_summary_missing_latest_raises(tmp_path: Path, monkeypatch) -> None:
    missing = tmp_path / "missing.json"
    monkeypatch.setattr("app.pipeline.LATEST_POINTER", missing)
    with pytest.raises(FileNotFoundError, match="latest.json"):
        rebuild_summary()


def _make_minimal_export(path: Path) -> None:
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A9"] = "№ п/п"
    ws["A12"] = "1"
    ws["B12"] = "101"
    ws["C12"] = "Consumer"
    ws["F12"] = 1000
    ws["G12"] = 100
    ws["H12"] = 50
    ws["O12"] = "6201-Inspector"
    ws["T12"] = "Address"
    wb.save(path)
