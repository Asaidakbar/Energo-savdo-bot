"""Tests for HET auth helpers (no live browser)."""

import os
from unittest.mock import patch

import pytest

from app.browser.het_auth import HetCredentials, _last_eds_option_index, is_on_home_page


def test_credentials_from_env() -> None:
    env = {
        "HET_LOGIN": "user",
        "HET_PASSWORD": "pass",
        "HET_DKEY_PASSWORD": "dkey",
    }
    with patch.dict(os.environ, env, clear=True):
        creds = HetCredentials.from_env()
    assert creds.login == "user"
    assert creds.password == "pass"
    assert creds.dkey_password == "dkey"


def test_credentials_missing_raises() -> None:
    with patch.dict(os.environ, {}, clear=True), pytest.raises(ValueError, match="HET_LOGIN"):
        HetCredentials.from_env()


def test_is_on_home_page() -> None:
    class FakePage:
        url = "https://het.xdevs.uz/home"

    assert is_on_home_page(FakePage())  # type: ignore[arg-type]


def test_last_eds_option_index_skips_trailing_empty_rows() -> None:
    class FakeOption:
        def __init__(self, text: str) -> None:
            self._text = text

        def inner_text(self) -> str:
            return self._text

    class FakeOptions:
        def __init__(self, texts: list[str]) -> None:
            self._texts = texts

        def nth(self, index: int) -> FakeOption:
            return FakeOption(self._texts[index])

    options = FakeOptions(
        [
            "ASHRAFXANOV AXROR AFZALXONOVICH",
            "ZAKIROV BAXODIR BAXTIYAROVICH",
            "",
            "ASHRAFXANOVA MUNIRA SABITOVNA",
            "ASHRAFXANOV AXROR AFZALXONOVICH",
        ]
    )
    assert _last_eds_option_index(options, len(options._texts)) == 4
