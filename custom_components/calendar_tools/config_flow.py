"""Config flow: one entry, nothing to configure."""
from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult

from .const import DOMAIN

TITLE = "Calendar Tools"


class CalendarToolsConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is None:
            return self.async_show_form(step_id="user")
        return self.async_create_entry(title=TITLE, data={})

    async def async_step_import(self, import_data: dict[str, Any] | None = None) -> ConfigFlowResult:
        """`calendar_tools:` line in configuration.yaml."""
        return self.async_create_entry(title=TITLE, data={})
