"""Tests for billing cancellation helpers."""

from __future__ import annotations

import threading

import pytest

from app.billing.cancellation import (
    CancelledError,
    abort_session,
    check_cancelled,
    register_session,
    unregister_session,
)


def test_check_cancelled_raises_when_set() -> None:
    event = threading.Event()
    event.set()
    with pytest.raises(CancelledError):
        check_cancelled(event)


def test_abort_session_sets_event() -> None:
    event = threading.Event()

    class FakePlaywright:
        stopped = False

        def stop(self) -> None:
            self.stopped = True

    pw = FakePlaywright()
    register_session(42, event, pw)
    abort_session(42)
    assert event.is_set()
    assert pw.stopped
    unregister_session(42)
