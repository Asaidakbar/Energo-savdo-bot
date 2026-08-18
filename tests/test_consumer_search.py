"""Tests for consumer search helpers."""

from __future__ import annotations

from app.billing.consumer_search import (
    ConsumerHit,
    ConsumerKind,
    SearchField,
    detect_search_field,
    format_meter_message,
)
from app.billing.districts import District


def test_detect_personal_account() -> None:
    assert detect_search_field("0143001", ConsumerKind.HOUSEHOLD) == SearchField.PERSONAL_ACCOUNT


def test_detect_consumer_code() -> None:
    assert detect_search_field("100010", ConsumerKind.LEGAL) == SearchField.CONSUMER_CODE


def test_detect_meter_serial() -> None:
    assert detect_search_field("12345678901") == SearchField.METER


def test_consumer_hit_format_message() -> None:
    hit = ConsumerHit(
        kind=ConsumerKind.LEGAL,
        district=District("26264", "BEKTEMIR TET"),
        query="100010",
        field=SearchField.CONSUMER_CODE,
        row={"consumerCode": "100010", "consumerName": "TEST LLC", "contractNumber": "D-1"},
    )
    text = hit.format_message()
    assert "100010" in text
    assert "TEST LLC" in text
    assert "BEKTEMIR" in text


def test_filter_modal_labels_defined() -> None:
    from app.billing.consumer_search import FILTER_MODAL_LABELS

    assert FILTER_MODAL_LABELS[(ConsumerKind.LEGAL, SearchField.CONSUMER_CODE)] == "Код потребителя"
    assert FILTER_MODAL_LABELS[(ConsumerKind.LEGAL, SearchField.METER)] == "Серийный № счетчика"
    assert FILTER_MODAL_LABELS[(ConsumerKind.HOUSEHOLD, SearchField.METER)] == "Серийный № счетчика"
    assert FILTER_MODAL_LABELS[(ConsumerKind.HOUSEHOLD, SearchField.PERSONAL_ACCOUNT)] == "Лицевой счет"


def test_pick_matching_row_trusts_meter_filter_result() -> None:
    from app.billing.consumer_search import _pick_matching_row

    rows = [{"personalAccount": "1955299", "consumerName": "TEST USER"}]
    match = _pick_matching_row(rows, "999888777666", SearchField.METER)
    assert match == rows[0]


def test_values_match_ignores_spaces() -> None:
    from app.billing.consumer_search import _values_match

    assert _values_match("123 456 78901", "12345678901")
    assert _values_match("1955299", "1955299")


def test_page_for_search_meter_stays_on_revolving_card() -> None:
    from app.billing.consumer_search import _page_for_search

    legal = _page_for_search(ConsumerKind.LEGAL, SearchField.METER)
    household = _page_for_search(ConsumerKind.HOUSEHOLD, SearchField.METER)
    assert "legal-consumer-invoices" in legal[1]
    assert "settlements-negotiable-card" in household[1]
    assert "household-meter" not in household[0]


def test_meter_message_includes_footer_panel() -> None:
    hit = ConsumerHit(
        kind=ConsumerKind.HOUSEHOLD,
        district=District("26262", "UCHTEPA TET"),
        query="12345678901",
        field=SearchField.METER,
        row={
            "personalAccount": "1955299",
            "consumerName": "KARIMBERDIYEVA SHAHNOZA",
            "address": "KUKCHA DARVOZA UL д.487E кв.30",
            "footer_Сальдо на начало": "-13 566.89",
            "footer_Сальдо на конец": "-13 566.89",
            "footer_Дата оплаты": "15.06.2026",
            "footer_Сумма платежа": "10 000.00",
            "footer_Дата обхода": "09.07.2026",
            "footer_Показание обхода": "1 210.930",
            "footer_Дата расчета": "09.07.2026",
        },
    )
    text = format_meter_message(hit)
    assert "Pastki panel" in text
    assert "Saldo boshi" in text
    assert "-13 566.89" in text
    assert "1 210.930" in text
    assert "KARIMBERDIYEVA" in text


def test_meter_message_includes_grid_fields() -> None:
    hit = ConsumerHit(
        kind=ConsumerKind.LEGAL,
        district=District("26262", "UCHTEPA TET"),
        query="12345678901",
        field=SearchField.METER,
        row={
            "consumerPersonalAccount": "020098",
            "consumerBusinessName": 'OOO "SUPER SKLAD SERVIS"',
            "addressNote": "ИЗЗА.12 (90) 947-36-24",
            "bookCode": "005",
            "accountingStatusId": "Рассчитан",
            "meterSerialNumber": "12345678901",
        },
    )
    text = format_meter_message(hit)
    assert "HISOBLAGICH" in text
    assert "020098" in text
    assert "SUPER SKLAD" in text
    assert "Рассчитан" in text
