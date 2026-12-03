"""Calendar Tools: delete calendar events by time window, without knowing the uid."""
from __future__ import annotations

import logging

import voluptuous as vol

from homeassistant.components import calendar as cal
from homeassistant.components.calendar import CalendarEntityFeature
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType
import homeassistant.util.dt as dt_util

_LOGGER = logging.getLogger(__name__)

DOMAIN = "calendar_tools"
CONFIG_SCHEMA = cv.empty_config_schema(DOMAIN)
SERVICE_SCHEMA = vol.Schema(
    {
        vol.Required("entity_id"): cv.entity_id,
        vol.Required("start_date_time"): cv.datetime,
        vol.Required("end_date_time"): cv.datetime,
        vol.Optional("summary_contains"): cv.string,
        vol.Optional("exclude_summary_contains"): cv.string,
    }
)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register calendar_tools.delete_events (returns the deleted events)."""

    async def delete_events(call: ServiceCall) -> dict:
        component = hass.data.get(getattr(cal, "DATA_COMPONENT", "calendar"))
        entity = component.get_entity(call.data["entity_id"]) if component else None
        if entity is None:
            raise ServiceValidationError(f"Calendar {call.data['entity_id']} not found")
        if not entity.supported_features & CalendarEntityFeature.DELETE_EVENT:
            raise ServiceValidationError(f"{entity.entity_id} does not support deleting events")
        start = dt_util.as_local(call.data["start_date_time"])
        end = dt_util.as_local(call.data["end_date_time"])
        needle = (call.data.get("summary_contains") or "").lower()
        exclude = (call.data.get("exclude_summary_contains") or "").lower()
        deleted = []
        for ev in await entity.async_get_events(hass, start, end):
            if needle and needle not in (ev.summary or "").lower():
                continue
            if exclude and exclude in (ev.summary or "").lower():
                continue
            if not ev.uid or ev.rrule or ev.recurrence_id:
                _LOGGER.warning("Skipping %s (no uid or recurring)", ev.summary)
                continue
            await entity.async_delete_event(ev.uid)
            deleted.append(
                {
                    "summary": ev.summary,
                    "description": ev.description or "",
                    "start": ev.start.isoformat(),
                    "end": ev.end.isoformat(),
                }
            )
        return {"deleted": deleted}

    hass.services.async_register(
        DOMAIN,
        "delete_events",
        delete_events,
        schema=SERVICE_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    return True
