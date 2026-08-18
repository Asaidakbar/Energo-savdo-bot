"""Tests for export path layout."""

from datetime import datetime
from pathlib import Path

from app.billing.districts import TASHKENT_DISTRICTS
from app.billing.paths import BillingPeriods, ExportManifest, build_export_paths, write_summary_csv


def test_build_export_paths_structure(tmp_path: Path) -> None:
    periods = BillingPeriods(legal="Июнь 2026", household="Июль 2026")
    paths = build_export_paths(
        export_root=tmp_path,
        run_at=datetime(2026, 7, 7, 11, 30, 0),
        billing_periods=periods,
    )

    district = TASHKENT_DISTRICTS[0]
    run_file, archive_file = paths.ensure_dirs(district, "2026-07-07")

    assert paths.run_dir.name == "2026-07-07_113000"
    assert "yur_" in paths.run_dir.parent.name
    assert run_file.name == "spisok_dolzhnikov.xlsx"
    assert archive_file == tmp_path / "by-district" / district.slug / "2026-07-07" / "spisok_dolzhnikov.xlsx"


def test_manifest_and_summary(tmp_path: Path) -> None:
    from app.billing.paths import DistrictExportResult

    paths = build_export_paths(export_root=tmp_path, run_at=datetime(2026, 7, 7, 12, 0, 0))
    manifest = ExportManifest(
        started_at="2026-07-07T12:00:00",
        finished_at=None,
        run_id=paths.run_id,
        debtors_url="https://het.xdevs.uz/accounting-settlement-lc/debtors",
        billing_periods=BillingPeriods(legal="Июнь 2026", household="Июль 2026"),
        districts_total=1,
    )
    manifest.add_result(
        DistrictExportResult(
            district=TASHKENT_DISTRICTS[0],
            status="ok",
            records_total=2374,
            run_copy="run.xlsx",
            archive_copy="archive.xlsx",
        )
    )
    manifest.save(paths.manifest_path)
    write_summary_csv(paths.summary_csv_path, manifest.results)

    assert paths.manifest_path.exists()
    assert paths.summary_csv_path.exists()
    assert "26262" in paths.summary_csv_path.read_text(encoding="utf-8")
