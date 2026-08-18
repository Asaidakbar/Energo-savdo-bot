"""Export directory layout for billing downloads."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from app.billing.districts import District

DEFAULT_EXPORT_ROOT = Path("data/exports/debtors")


@dataclass
class BillingPeriods:
    """Billing periods shown in the HET header."""

    legal: str | None = None
    household: str | None = None

    @property
    def folder_key(self) -> str:
        legal = _slug_period(self.legal or "unknown_legal")
        household = _slug_period(self.household or "unknown_household")
        return f"yur_{legal}__byt_{household}"


@dataclass
class DistrictExportResult:
    district: District
    status: str
    source_file: str | None = None
    run_copy: str | None = None
    archive_copy: str | None = None
    records_total: int | None = None
    error: str | None = None
    duration_sec: float | None = None


@dataclass
class ExportManifest:
    started_at: str
    finished_at: str | None
    run_id: str
    debtors_url: str
    billing_periods: BillingPeriods
    districts_total: int
    districts_ok: int = 0
    districts_failed: int = 0
    results: list[DistrictExportResult] = field(default_factory=list)

    def add_result(self, result: DistrictExportResult) -> None:
        self.results.append(result)
        if result.status == "ok":
            self.districts_ok += 1
        else:
            self.districts_failed += 1

    def save(self, path: Path) -> None:
        payload: dict[str, Any] = {
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "run_id": self.run_id,
            "debtors_url": self.debtors_url,
            "billing_periods": asdict(self.billing_periods),
            "districts_total": self.districts_total,
            "districts_ok": self.districts_ok,
            "districts_failed": self.districts_failed,
            "results": [asdict(item) for item in self.results],
        }
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


@dataclass
class ExportPaths:
    """Resolved paths for one export run."""

    root: Path
    run_id: str
    run_dir: Path
    manifest_path: Path
    summary_csv_path: Path
    run_files_dir: Path
    archive_root: Path
    latest_pointer: Path

    def district_run_dir(self, district: District) -> Path:
        return self.run_files_dir / district.slug

    def district_run_file(self, district: District) -> Path:
        return self.district_run_dir(district) / "spisok_dolzhnikov.xlsx"

    def district_archive_file(self, district: District, export_date: str) -> Path:
        return self.archive_root / district.slug / export_date / "spisok_dolzhnikov.xlsx"

    def ensure_dirs(self, district: District, export_date: str) -> tuple[Path, Path]:
        run_file = self.district_run_file(district)
        archive_file = self.district_archive_file(district, export_date)
        run_file.parent.mkdir(parents=True, exist_ok=True)
        archive_file.parent.mkdir(parents=True, exist_ok=True)
        return run_file, archive_file


def build_export_paths(
    *,
    export_root: Path | str = DEFAULT_EXPORT_ROOT,
    run_at: datetime | None = None,
    billing_periods: BillingPeriods | None = None,
) -> ExportPaths:
    """Create a new export run directory tree."""
    now = run_at or datetime.now()
    run_date = now.strftime("%Y-%m-%d")
    run_id = now.strftime("%Y-%m-%d_%H%M%S")
    periods = billing_periods or BillingPeriods()

    root = Path(export_root)
    run_dir = root / "runs" / periods.folder_key / run_id
    run_files_dir = run_dir / "districts"
    archive_root = root / "by-district"
    latest_pointer = root / "latest.json"

    return ExportPaths(
        root=root,
        run_id=run_id,
        run_dir=run_dir,
        manifest_path=run_dir / "manifest.json",
        summary_csv_path=run_dir / "summary.csv",
        run_files_dir=run_files_dir,
        archive_root=archive_root,
        latest_pointer=latest_pointer,
    )


def update_latest_pointer(paths: ExportPaths, manifest: ExportManifest) -> None:
    pointer = {
        "run_id": manifest.run_id,
        "run_dir": str(paths.run_dir),
        "finished_at": manifest.finished_at,
        "billing_periods": asdict(manifest.billing_periods),
        "districts_ok": manifest.districts_ok,
        "districts_failed": manifest.districts_failed,
    }
    paths.latest_pointer.parent.mkdir(parents=True, exist_ok=True)
    paths.latest_pointer.write_text(
        json.dumps(pointer, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def write_summary_csv(path: Path, results: list[DistrictExportResult]) -> None:
    lines = ["code,name,status,records_total,duration_sec,run_copy,archive_copy,error"]
    for item in results:
        row = [
            item.district.code,
            _csv(item.district.name),
            item.status,
            str(item.records_total or ""),
            str(item.duration_sec or ""),
            _csv(item.run_copy or ""),
            _csv(item.archive_copy or ""),
            _csv(item.error or ""),
        ]
        lines.append(",".join(row))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def _slug_period(value: str) -> str:
    normalized = value.strip().lower()
    normalized = normalized.replace("ё", "е")
    normalized = re.sub(r"[^a-z0-9а-я]+", "_", normalized, flags=re.IGNORECASE)
    return normalized.strip("_") or "unknown"


def _csv(value: str) -> str:
    if any(char in value for char in [",", '"', "\n"]):
        return '"' + value.replace('"', '""') + '"'
    return value
