"""Cooperative cancellation for long-running billing browser work."""

from __future__ import annotations

import threading
from dataclasses import dataclass


class CancelledError(Exception):
    """Raised when a billing operation is cancelled by the user."""


@dataclass(slots=True)
class _Session:
    cancel_event: threading.Event
    playwright: object | None = None


_registry_lock = threading.Lock()
_sessions: dict[int, _Session] = {}


def check_cancelled(cancel_event: threading.Event | None) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise CancelledError("Operation cancelled")


def register_session(
    session_id: int | None,
    cancel_event: threading.Event | None,
    playwright: object | None = None,
) -> None:
    if session_id is None or cancel_event is None:
        return
    with _registry_lock:
        _sessions[session_id] = _Session(cancel_event, playwright)


def attach_playwright(session_id: int | None, playwright: object) -> None:
    if session_id is None:
        return
    with _registry_lock:
        session = _sessions.get(session_id)
        if session is not None:
            session.playwright = playwright


def unregister_session(session_id: int | None) -> None:
    if session_id is None:
        return
    with _registry_lock:
        _sessions.pop(session_id, None)


def abort_session(session_id: int | None) -> None:
    if session_id is None:
        return
    with _registry_lock:
        session = _sessions.get(session_id)
    if session is None:
        return
    session.cancel_event.set()
    playwright = session.playwright
    if playwright is not None:
        try:
            playwright.stop()
        except Exception:
            pass


def is_cancelled(cancel_event: threading.Event | None) -> bool:
    return cancel_event is not None and cancel_event.is_set()
