from __future__ import annotations

from typing import Any

from phishloom.db.models import EventType, OpenStatus

_PIXEL_EVENTS = {
    EventType.PIXEL_OPENED.value,
    EventType.CSS_OPENED.value,
    EventType.ASSET_LOADED.value,
}

_ACTION_EVENTS = {
    EventType.LINK_CLICKED.value,
    EventType.QR_SCANNED.value,
    EventType.CRED_SUBMITTED.value,
    EventType.ATTACHMENT_OPENED.value,
    EventType.SESSION_CAPTURED.value,
}


def compute_open_status(events: list[dict[str, Any]]) -> OpenStatus:
    """Derive open status from the combined event signals for a single target."""
    event_types = {e["event_type"] for e in events}

    pixel_fired = bool(event_types & _PIXEL_EVENTS)
    took_action = bool(event_types & _ACTION_EVENTS)

    if pixel_fired:
        return OpenStatus.CONFIRMED_OPEN
    if took_action:
        return OpenStatus.UNTRACKED_OPEN
    return OpenStatus.UNKNOWN


def first_event_time(
    events: list[dict[str, Any]], event_type: str
) -> str | None:
    for e in sorted(events, key=lambda x: x["timestamp"]):
        if e["event_type"] == event_type:
            return e["timestamp"]
    return None


def has_event(events: list[dict[str, Any]], event_type: str) -> bool:
    return any(e["event_type"] == event_type for e in events)
