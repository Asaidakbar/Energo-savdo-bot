"""Export debtor lists for all Tashkent districts from HET billing."""

from __future__ import annotations

import logging
import os
import re
import shutil
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from app.billing.cancellation import (
    CancelledError,
    attach_playwright,
    check_cancelled,
    is_cancelled,
    register_session,
    unregister_session,
)
from app.billing.districts import TASHKENT_DISTRICTS, District
from app.billing.paths import (
    BillingPeriods,
    DEFAULT_EXPORT_ROOT,
    DistrictExportResult,
    ExportManifest,
    build_export_paths,
    update_latest_pointer,
    write_summary_csv,
)
from app.billing.aggregate_workbook import DEFAULT_OUTPUT_PATH, create_aggregate_workbook
from app.billing.dashboard_workbook import create_dashboard_from_summary
from app.browser.cdp import DEFAULT_CDP_PORT
from app.browser.het_auth import connect_browser, get_active_page

if TYPE_CHECKING:
    from playwright.sync_api import Download, Page

logger = logging.getLogger(__name__)

DEBTORS_URL = "https://het.xdevs.uz/accounting-settlement-lc/debtors"
MENU_PATH = (
    "Учет и расчет с юридическими потребителями",
    "Ввод и печать оперативной информации",
    "Список должников",
)
DOWNLOAD_WAIT_SEC = 90
DISTRICT_WAIT_SEC = 20
ACTION_TIMEOUT_MS = 15_000


def export_all_district_debtors(
    *,
    port: int = DEFAULT_CDP_PORT,
    export_root: Path | str = DEFAULT_EXPORT_ROOT,
    districts: tuple[District, ...] = TASHKENT_DISTRICTS,
    skip_existing: bool = False,
    cancel_event: threading.Event | None = None,
    session_id: int | None = None,
) -> ExportManifest:
    """Iterate districts, export Excel debtor lists, and store them in structured folders."""
    check_cancelled(cancel_event)
    browser, playwright, _launcher = connect_browser(port=port)
    register_session(session_id, cancel_event, playwright)
    attach_playwright(session_id, playwright)
    page = get_active_page(browser)
    page.set_default_timeout(ACTION_TIMEOUT_MS)
    started = datetime.now()

    download_staging = Path(os.environ.get("TEMP", ".")) / "het_exports" / "staging"
    download_staging.mkdir(parents=True, exist_ok=True)
    _setup_cdp_download(page, download_staging)

    manifest: ExportManifest | None = None
    try:
        _prepare_debtors_page(page)
        billing_periods = _read_billing_periods(page)
        paths = build_export_paths(
            export_root=export_root,
            run_at=started,
            billing_periods=billing_periods,
        )
        paths.run_dir.mkdir(parents=True, exist_ok=True)
        paths.run_files_dir.mkdir(parents=True, exist_ok=True)

        manifest = ExportManifest(
            started_at=started.isoformat(timespec="seconds"),
            finished_at=None,
            run_id=paths.run_id,
            debtors_url=DEBTORS_URL,
            billing_periods=billing_periods,
            districts_total=len(districts),
        )

        export_date = started.strftime("%Y-%m-%d")
        for index, district in enumerate(districts, start=1):
            check_cancelled(cancel_event)
            print(f"[{index}/{len(districts)}] {district.code} — {district.name}")
            result = _export_district(
                page=page,
                district=district,
                paths=paths,
                export_date=export_date,
                skip_existing=skip_existing,
                download_staging=download_staging,
            )
            if is_cancelled(cancel_event):
                raise CancelledError("Export cancelled")
            status = "OK" if result.status == "ok" else f"ОШИБКА: {result.error}"
            records = f", записей: {result.records_total}" if result.records_total else ""
            print(f"  -> {status}{records}")
            manifest.add_result(result)
            manifest.save(paths.manifest_path)

        write_summary_csv(paths.summary_csv_path, manifest.results)
        manifest.finished_at = datetime.now().isoformat(timespec="seconds")
        manifest.save(paths.manifest_path)
        update_latest_pointer(paths, manifest)

        export_date = datetime.now().strftime("%Y-%m-%d")
        try:
            aggregate_path = create_aggregate_workbook(
                output_path=DEFAULT_OUTPUT_PATH,
                export_date=export_date,
                billing_periods=billing_periods,
                district_results=manifest.results,
            )
            print(f"Обобщение (корень проекта): {aggregate_path}")
            try:
                dashboard_path = create_dashboard_from_summary(source_path=aggregate_path)
                print(f"Дашборд (корень проекта): {dashboard_path}")
            except Exception as exc:
                print(f"Не удалось создать Дашборд.xlsx: {exc}")
        except Exception as exc:
            print(f"Не удалось создать Обобщение.xlsx: {exc}")

        print(f"\nГотово. Файлы: {paths.run_dir}")
        return manifest
    except CancelledError:
        raise
    finally:
        unregister_session(session_id)
        try:
            playwright.stop()
        except Exception:
            pass


def _prepare_debtors_page(page: Page) -> None:
    print("Подготовка страницы «Список должников»...")
    _close_overlays(page)
    if DEBTORS_URL not in page.url:
        page.goto(DEBTORS_URL, wait_until="domcontentloaded", timeout=90_000)
    page.wait_for_timeout(800)
    _close_overlays(page)

    if "debtors" not in page.url:
        _navigate_via_menu(page)

    page.locator('button:has-text("Экспорт в Excel")').first.wait_for(timeout=60_000)
    _wait_for_table_ready(page)


def _navigate_via_menu(page: Page) -> None:
    _close_overlays(page)
    page.get_by_role("button", name="Меню").click(timeout=10_000)
    page.wait_for_timeout(400)

    for item in MENU_PATH:
        page.locator("fuse-vertical-navigation").get_by_text(item, exact=False).first.click(
            timeout=15_000
        )
        page.wait_for_timeout(500)

    page.wait_for_url("**/debtors**", timeout=60_000)


def _read_billing_periods(page: Page) -> BillingPeriods:
    text = page.locator("body").inner_text()
    legal = _extract_period(text, r"Период\s+Юр:\s*([^\n]+)")
    household = _extract_period(text, r"Период\s+Быт:\s*([^\n]+)")
    return BillingPeriods(legal=legal, household=household)


def _extract_period(text: str, pattern: str) -> str | None:
    match = re.search(pattern, text, flags=re.IGNORECASE)
    return match.group(1).strip() if match else None


def _export_district(
    *,
    page: Page,
    district: District,
    paths: object,
    export_date: str,
    skip_existing: bool,
    download_staging: Path,
) -> DistrictExportResult:
    from app.billing.paths import ExportPaths

    assert isinstance(paths, ExportPaths)
    started = time.monotonic()
    run_file, archive_file = paths.ensure_dirs(district, export_date)

    if skip_existing and archive_file.exists() and archive_file.stat().st_size > 0:
        shutil.copy2(archive_file, run_file)
        return DistrictExportResult(
            district=district,
            status="ok",
            source_file=str(archive_file),
            run_copy=str(run_file),
            archive_copy=str(archive_file),
            duration_sec=round(time.monotonic() - started, 2),
        )

    try:
        _select_district(page, district)
        records_total = _read_records_total(page)
        print("  -> скачиваю Excel...")
        source_file = _download_excel(page, download_staging)
        shutil.copy2(source_file, run_file)
        shutil.copy2(source_file, archive_file)

        return DistrictExportResult(
            district=district,
            status="ok",
            source_file=str(source_file),
            run_copy=str(run_file),
            archive_copy=str(archive_file),
            records_total=records_total,
            duration_sec=round(time.monotonic() - started, 2),
        )
    except Exception as exc:
        logger.exception("District export failed: %s", district.slug)
        return DistrictExportResult(
            district=district,
            status="error",
            error=str(exc),
            duration_sec=round(time.monotonic() - started, 2),
        )


def _close_overlays(page: Page) -> None:
    for _ in range(4):
        page.keyboard.press("Escape")
        page.wait_for_timeout(150)


def _get_current_district_code(page: Page) -> str:
    return page.locator('input[name="code"]').first.input_value().strip()


def _select_district(page: Page, district: District) -> None:
    current_code = _get_current_district_code(page)
    if current_code == district.code:
        print("  -> район уже выбран")
        _wait_for_table_ready(page)
        return

    print("  -> переключаю район...")
    _close_overlays(page)
    code_input = page.locator('input[name="code"]').first
    code_input.wait_for(timeout=30_000)
    code_input.dblclick(force=True)
    page.wait_for_timeout(800)

    if not _modal_with_districts_visible(page):
        msg = "Не удалось открыть окно выбора района (Область)"
        raise RuntimeError(msg)

    _pick_district_from_modal(page, district)
    _wait_for_district_change(page, district)


def _modal_with_districts_visible(page: Page) -> bool:
    return page.evaluate(
        """() => {
            const panes = [...document.querySelectorAll('.cdk-overlay-pane')];
            return panes.some((pane) => {
                const text = pane.innerText || '';
                return text.includes('Область') && text.includes('TET');
            });
        }"""
    )


def _pick_district_from_modal(page: Page, district: District) -> None:
    modal = page.locator(".cdk-overlay-pane").filter(has_text="Область")
    row = modal.locator(".ag-row").filter(has_text=district.code)
    if row.count() == 0:
        msg = f"Район {district.code} не найден в окне выбора"
        raise RuntimeError(msg)

    row.first.dblclick(force=True)
    page.wait_for_timeout(600)
    _close_overlays(page)


def _wait_for_district_change(page: Page, district: District) -> None:
    deadline = time.monotonic() + DISTRICT_WAIT_SEC
    while time.monotonic() < deadline:
        if _get_current_district_code(page) == district.code:
            _wait_for_table_ready(page)
            return
        time.sleep(0.25)

    msg = (
        f"Район не переключился на {district.code} "
        f"(текущий: {_get_current_district_code(page)})"
    )
    raise TimeoutError(msg)


def _wait_for_table_ready(page: Page) -> None:
    try:
        loader = page.locator(".ag-overlay-loading-center")
        if loader.count() > 0:
            loader.first.wait_for(state="hidden", timeout=30_000)
    except Exception:
        pass

    page.locator('button:has-text("Экспорт в Excel")').first.wait_for(timeout=30_000)
    page.wait_for_timeout(400)


def _read_records_total(page: Page) -> int | None:
    text = page.locator("body").inner_text()
    match = re.search(r"Всего:\s*([\d\s]+)", text, flags=re.IGNORECASE)
    if not match:
        return None
    digits = re.sub(r"\s+", "", match.group(1))
    return int(digits) if digits.isdigit() else None


def _setup_cdp_download(page: Page, download_dir: Path) -> None:
    download_dir.mkdir(parents=True, exist_ok=True)
    cdp = page.context.new_cdp_session(page)
    cdp.send(
        "Page.setDownloadBehavior",
        {"behavior": "allow", "downloadPath": str(download_dir.resolve())},
    )


def _download_excel(page: Page, download_dir: Path) -> Path:
    """Click export and wait for the file in the CDP download directory."""
    before = _snapshot_downloads(download_dir)
    page.locator('button:has-text("Экспорт в Excel")').first.click()

    ready_file = _wait_for_new_download(download_dir, before, DOWNLOAD_WAIT_SEC)
    if ready_file is not None:
        return ready_file

    # Fallback: some Chrome builds still emit a Playwright download event.
    try:
        return _download_via_playwright_event(page, download_dir, before)
    except Exception as exc:
        msg = f"Excel не скачался за {DOWNLOAD_WAIT_SEC}с ({exc})"
        raise TimeoutError(msg) from exc


def _download_via_playwright_event(
    page: Page,
    download_dir: Path,
    before: dict[Path, float],
) -> Path:
    _ = page  # event already triggered by click; poll once more
    ready = _wait_for_new_download(download_dir, before, 5)
    if ready is not None:
        return ready
    msg = "Playwright download fallback did not find a file"
    raise TimeoutError(msg)


def _snapshot_downloads(download_dir: Path) -> dict[Path, float]:
    snapshot: dict[Path, float] = {}
    for path in download_dir.glob("*.xlsx"):
        if path.is_file():
            snapshot[path] = path.stat().st_mtime
    return snapshot


def _wait_for_new_download(
    download_dir: Path,
    before: dict[Path, float],
    timeout_sec: float,
) -> Path | None:
    deadline = time.monotonic() + timeout_sec
    last_size: dict[Path, int] = {}

    while time.monotonic() < deadline:
        for path in download_dir.glob("*.xlsx"):
            if not path.is_file() or path.name.endswith(".crdownload"):
                continue

            size = path.stat().st_size
            if path not in before or before[path] != path.stat().st_mtime:
                previous_size = last_size.get(path)
                if size > 0 and previous_size == size:
                    return path
                last_size[path] = size

        time.sleep(0.4)

    return None
