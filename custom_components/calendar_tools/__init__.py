"""Calendar Tools: read (with uid), update and delete calendar events from automations.

Home Assistant can update and delete events only over WebSocket (calendar panel), by uid.
These actions call the same calendar entity methods."""
from __future__ import annotations

from datetime import date, datetime
import logging
from typing import Any

import voluptuous as vol

from homeassistant.auth.permissions.const import POLICY_CONTROL, POLICY_READ
from homeassistant.components import calendar as cal
from homeassistant.components.calendar import CalendarEntity, CalendarEntityFeature, CalendarEvent
from homeassistant.config_entries import SOURCE_IMPORT, ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import (
    HomeAssistantError,
    ServiceValidationError,
    Unauthorized,
    UnknownUser,
)
from homeassistant.helpers import config_validation as cv, issue_registry as ir
from homeassistant.helpers.typing import ConfigType
import homeassistant.util.dt as dt_util

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.empty_config_schema(DOMAIN)

RECURRENCE = {
    vol.Optional("recurrence_id"): cv.string,
    vol.Optional("recurrence_range"): vol.In(["", "THISANDFUTURE"]),
}
GET_EVENTS_SCHEMA = vol.Schema(
    {
        vol.Required("entity_id"): cv.entity_ids,
        vol.Optional("start_date_time"): cv.datetime,
        vol.Exclusive("end_date_time", "end"): cv.datetime,
        vol.Exclusive("duration", "end"): vol.All(cv.time_period, cv.positive_timedelta),
    }
)
UPDATE_EVENT_SCHEMA = vol.Schema(
    {
        vol.Required("entity_id"): cv.entity_ids,
        vol.Required("uid"): vol.All(cv.string, vol.Length(min=1)),
        vol.Required("summary"): cv.string,
        vol.Optional("description"): cv.string,
        vol.Optional("location"): cv.string,
        vol.Inclusive("start_date_time", "datetimes"): cv.datetime,
        vol.Inclusive("end_date_time", "datetimes"): cv.datetime,
        vol.Inclusive("start_date", "dates"): cv.date,
        vol.Inclusive("end_date", "dates"): cv.date,
        **RECURRENCE,
    }
)
DELETE_EVENT_SCHEMA = vol.Schema(
    {
        vol.Required("entity_id"): cv.entity_ids,
        vol.Required("uid"): vol.All(cv.string, vol.Length(min=1)),
        **RECURRENCE,
    }
)
DELETE_EVENTS_SCHEMA = vol.Schema(
    {
        vol.Required("entity_id"): cv.entity_ids,
        vol.Required("start_date_time"): cv.datetime,
        vol.Required("end_date_time"): cv.datetime,
        vol.Optional("summary_contains"): cv.string,
        vol.Optional("exclude_summary_contains"): cv.string,
    }
)


def _error(key: str, **placeholders: Any) -> ServiceValidationError:
    return ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key=key,
        translation_placeholders={k: str(v) for k, v in placeholders.items()},
    )


async def _entity(
    call: ServiceCall, entity_id: str, feature: CalendarEntityFeature | None = None
) -> CalendarEntity:
    """Calendar entity, with the same checks as Home Assistant's WebSocket commands."""
    hass = call.hass
    if not hass.config_entries.async_loaded_entries(DOMAIN):
        raise _error("not_loaded")
    if call.context.user_id:
        user = await hass.auth.async_get_user(call.context.user_id)
        if user is None:
            raise UnknownUser(context=call.context, entity_id=entity_id)
        policy = POLICY_CONTROL if feature else POLICY_READ
        if not user.permissions.check_entity(entity_id, policy):
            raise Unauthorized(context=call.context, entity_id=entity_id, permission=policy)
    component = hass.data.get(getattr(cal, "DATA_COMPONENT", "calendar"))
    entity = component.get_entity(entity_id) if component else None
    if entity is None:
        raise _error("not_found", entity_id=entity_id)
    if feature and not (entity.supported_features or 0) & feature:
        raise _error("not_supported", entity_id=entity_id)
    return entity


def _single(call: ServiceCall) -> str:
    if len(call.data["entity_id"]) != 1:
        raise _error("one_calendar")
    return call.data["entity_id"][0]


def _window(start: datetime, end: datetime) -> tuple[datetime, datetime]:
    start, end = dt_util.as_local(start), dt_util.as_local(end)
    if end <= start:
        raise _error("bad_window", start=start.isoformat(), end=end.isoformat())
    return start, end


def _iso(value: date | datetime) -> str:
    return (dt_util.as_local(value) if isinstance(value, datetime) else value).isoformat()


def _event(ev: CalendarEvent) -> dict[str, Any]:
    out: dict[str, Any] = {
        "uid": ev.uid,
        "summary": ev.summary,
        "description": ev.description or "",
        "location": ev.location or "",
        "start": _iso(ev.start),
        "end": _iso(ev.end),
    }
    for key in ("recurrence_id", "rrule"):
        if value := getattr(ev, key):
            out[key] = str(value)
    return out


def _recurrence(call: ServiceCall) -> dict[str, str | None]:
    return {k: call.data.get(k) or None for k in ("recurrence_id", "recurrence_range")}


async def _get_events(call: ServiceCall) -> dict[str, Any]:
    """Like calendar.get_events (same response layout), but every event has its uid."""
    data = call.data
    begin = dt_util.as_local(data["start_date_time"]) if "start_date_time" in data else dt_util.now()
    if "duration" in data:
        finish = begin + data["duration"]
    elif "end_date_time" in data:
        finish = data["end_date_time"]
    else:
        raise _error("no_end")
    start, end = _window(begin, finish)
    out: dict[str, Any] = {}
    for entity_id in data["entity_id"]:
        entity = await _entity(call, entity_id)
        events = await entity.async_get_events(call.hass, start, end)
        out[entity_id] = {"events": [_event(ev) for ev in events]}
    return out


async def _update_event(call: ServiceCall) -> None:
    """The same as the WebSocket command calendar/event/update."""
    data = call.data
    entity = await _entity(call, _single(call), CalendarEntityFeature.UPDATE_EVENT)
    if ("start_date_time" in data) == ("start_date" in data):
        raise _error("dates_or_datetimes")
    suffix = "date_time" if "start_date_time" in data else "date"
    event = {
        "dtstart": data[f"start_{suffix}"],
        "dtend": data[f"end_{suffix}"],
        **{k: data[k] for k in ("summary", "description", "location") if k in data},
    }
    if suffix == "date_time":  # e.g. +01:00 and +02:00 when the event spans a DST change
        event |= {k: dt_util.as_local(event[k]) for k in ("dtstart", "dtend")}
    try:
        event = cal.WEBSOCKET_EVENT_SCHEMA(event)
    except vol.Invalid as err:
        raise _error("invalid_event", error=err) from err
    try:
        await entity.async_update_event(data["uid"], event, **_recurrence(call))
    except ValueError as err:
        raise HomeAssistantError(str(err)) from err


async def _delete_event(call: ServiceCall) -> None:
    """The same as the WebSocket command calendar/event/delete."""
    entity = await _entity(call, _single(call), CalendarEntityFeature.DELETE_EVENT)
    try:
        await entity.async_delete_event(call.data["uid"], **_recurrence(call))
    except ValueError as err:
        raise HomeAssistantError(str(err)) from err


async def _delete_events(call: ServiceCall) -> dict[str, Any]:
    """Delete every non-recurring event overlapping the window."""
    entity = await _entity(call, _single(call), CalendarEntityFeature.DELETE_EVENT)
    start, end = _window(call.data["start_date_time"], call.data["end_date_time"])
    needle = (call.data.get("summary_contains") or "").lower()
    exclude = (call.data.get("exclude_summary_contains") or "").lower()
    out: dict[str, Any] = {"deleted": [], "skipped": [], "failed": []}
    for ev in await entity.async_get_events(call.hass, start, end):
        summary = (ev.summary or "").lower()
        if (needle and needle not in summary) or (exclude and exclude in summary):
            continue
        if not ev.uid or ev.rrule or ev.recurrence_id:
            _LOGGER.warning("Skipping %s (no uid or recurring)", ev.summary)
            out["skipped"].append(_event(ev))
            continue
        try:
            await entity.async_delete_event(ev.uid)
        except (HomeAssistantError, ValueError) as err:
            # keep going, so the caller still learns what has already been deleted
            _LOGGER.error("Cannot delete %s: %s", ev.summary, err)
            out["failed"].append({**_event(ev), "error": str(err)})
        else:
            out["deleted"].append(_event(ev))
    if out["failed"] and not call.return_response:
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="delete_failed",
            translation_placeholders={"count": str(len(out["failed"]))},
        )
    return out


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the actions; a `calendar_tools:` line in configuration.yaml is imported."""
    for name, handler, schema, response in (
        ("get_events", _get_events, GET_EVENTS_SCHEMA, SupportsResponse.ONLY),
        ("update_event", _update_event, UPDATE_EVENT_SCHEMA, SupportsResponse.NONE),
        ("delete_event", _delete_event, DELETE_EVENT_SCHEMA, SupportsResponse.NONE),
        ("delete_events", _delete_events, DELETE_EVENTS_SCHEMA, SupportsResponse.OPTIONAL),
    ):
        hass.services.async_register(
            DOMAIN, name, handler, schema=schema, supports_response=response
        )
    if DOMAIN in config:
        ir.async_create_issue(
            hass,
            DOMAIN,
            "yaml_line",
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="yaml_line",
        )
        if not hass.config_entries.async_entries(DOMAIN):
            hass.async_create_task(
                hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_IMPORT})
            )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """The actions work while the entry is loaded."""
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return True
