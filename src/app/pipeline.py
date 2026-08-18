"""Full HET billing pipeline: Chrome → login → export → Обобщение.xlsx."""

from __future__ import annotations

import argparse
import json
import logging
import os
import threading
from pathlib import Path

from app.billing.aggregate_workbook import create_aggregate_workbook
from app.billing.cancellation import CancelledError, check_cancelled
from app.billing.dashboard_workbook import create_dashboard_from_summary
from app.billing.debtors_export import export_all_district_debtors
from app.billing.districts import TASHKENT_DISTRICTS, get_district
from app.billing.paths import DEFAULT_EXPORT_ROOT, BillingPeriods, DistrictExportResult
from app.browser.cdp import DEFAULT_CDP_PORT, ChromeCDP, find_chrome_executable
from app.browser.het_auth import ensure_authenticated

PROJECT_ROOT = Path(__file__).resolve().parents[2]
LATEST_POINTER = PROJECT_ROOT / "data" / "exports" / "debtors" / "latest.json"

STEP_BANNER = "═" * 56


def _banner(step: int, total: int, title: str) -> None:
    print()
    print(STEP_BANNER)
    print(f"  Шаг {step}/{total}: {title}")
    print(STEP_BANNER)


def ensure_chrome(*, port: int) -> None:
    """Start Chrome with CDP if it is not already listening."""
    launcher = ChromeCDP(port=port)
    try:
        launcher.wait_until_ready(timeout=3)
        print(f"Chrome CDP уже запущен: {launcher.cdp_url}")
        return
    except TimeoutError:
        pass

    print(f"Chrome: {find_chrome_executable()}")
    print(f"Профиль: {launcher.profile_dir}")
    version = launcher.start()
    browser = version.get("Browser", "n/a") if version else "n/a"
    print(f"Chrome готов ({browser}): {launcher.cdp_url}")


def rebuild_summary(*, output_path: Path | None = None) -> Path:
    """Rebuild Обобщение.xlsx from the latest export manifest."""
    target = output_path or (PROJECT_ROOT / "Обобщение.xlsx")
    if not LATEST_POINTER.exists():
        msg = "Нет latest.json — сначала выполните полный конвейер"
        raise FileNotFoundError(msg)

    pointer = json.loads(LATEST_POINTER.read_text(encoding="utf-8"))
    run_dir = PROJECT_ROOT / pointer["run_dir"]
    manifest_path = run_dir / "manifest.json"
    if not manifest_path.exists():
        msg = f"Не найден manifest.json: {manifest_path}"
        raise FileNotFoundError(msg)

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    periods = manifest.get("billing_periods", {})
    billing_periods = BillingPeriods(
        legal=periods.get("legal"),
        household=periods.get("household"),
    )

    results: list[DistrictExportResult] = []
    for item in manifest.get("results", []):
        district = get_district(str(item["district"]["code"]))
        if district is None:
            continue
        results.append(
            DistrictExportResult(
                district=district,
                status=item.get("status", "error"),
                archive_copy=item.get("archive_copy"),
                error=item.get("error"),
            )
        )

    export_date = manifest["run_id"].split("_", 1)[0]
    summary_path = create_aggregate_workbook(
        output_path=target,
        export_date=export_date,
        billing_periods=billing_periods,
        district_results=results,
    )
    create_dashboard_from_summary(source_path=summary_path)
    return summary_path


def run_pipeline(
    *,
    port: int,
    export_root: Path,
    skip_existing: bool,
    only_code: str | None,
    summary_only: bool,
    cancel_event: threading.Event | None = None,
    session_id: int | None = None,
) -> int:
    """Execute the full pipeline or rebuild summary only."""
    if summary_only:
        check_cancelled(cancel_event)
        _banner(1, 1, "Пересборка Обобщение.xlsx и Дашборд.xlsx")
        output = rebuild_summary()
        print(f"Готово: {output}")
        print(f"Дашборд: {PROJECT_ROOT / 'Дашборд.xlsx'}")
        return 0

    total_steps = 4
    check_cancelled(cancel_event)
    _banner(1, total_steps, "Запуск Chrome (CDP)")
    ensure_chrome(port=port)

    check_cancelled(cancel_event)
    _banner(2, total_steps, "Авторизация в HET")
    ensure_authenticated(port=port)

    districts = TASHKENT_DISTRICTS
    if only_code:
        district = get_district(only_code.strip())
        if district is None:
            print(f"Неизвестный код района: {only_code}")
            return 1
        districts = (district,)

    check_cancelled(cancel_event)
    _banner(3, total_steps, "Экспорт списков должников")
    try:
        manifest = export_all_district_debtors(
            port=port,
            export_root=export_root,
            districts=districts,
            skip_existing=skip_existing,
            cancel_event=cancel_event,
            session_id=session_id,
        )
    except CancelledError:
        print("Экспорт отменён пользователем.")
        return 3
    except Exception as exc:
        print(f"Ошибка экспорта: {exc}")
        return 1

    check_cancelled(cancel_event)

    _banner(4, total_steps, "Итог")
    print(
        f"Районов успешно: {manifest.districts_ok}/{manifest.districts_total}, "
        f"ошибок: {manifest.districts_failed}"
    )
    print(f"Обобщение: {PROJECT_ROOT / 'Обобщение.xlsx'}")
    print(f"Дашборд: {PROJECT_ROOT / 'Дашборд.xlsx'}")
    print(f"Архив экспорта: {PROJECT_ROOT / 'data/exports/debtors'}")

    if manifest.districts_failed:
        return 2
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="HET billing pipeline: Chrome → login → export → Обобщение.xlsx",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("CDP_PORT", DEFAULT_CDP_PORT)),
        help="Chrome CDP port",
    )
    parser.add_argument(
        "--export-root",
        type=Path,
        default=Path(os.environ.get("HET_EXPORT_ROOT", DEFAULT_EXPORT_ROOT)),
        help="Root folder for export archives",
    )
    parser.add_argument(
        "--skip-existing",
        action="store_true",
        help="Reuse today's archive if the district file already exists",
    )
    parser.add_argument(
        "--only",
        type=str,
        default="",
        help="Export a single district code, e.g. --only 26264",
    )
    parser.add_argument(
        "--summary-only",
        action="store_true",
        help="Rebuild Обобщение.xlsx from the latest export without browser steps",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    args = _build_parser().parse_args(argv)

    try:
        return run_pipeline(
            port=args.port,
            export_root=args.export_root,
            skip_existing=args.skip_existing,
            only_code=args.only or None,
            summary_only=args.summary_only,
        )
    except ValueError as exc:
        print(f"Ошибка конфигурации: {exc}")
        print("Заполните HET_LOGIN, HET_PASSWORD, HET_DKEY_PASSWORD в файле .env")
        return 1
    except FileNotFoundError as exc:
        print(exc)
        return 1
    except KeyboardInterrupt:
        print("\nПрервано пользователем.")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
