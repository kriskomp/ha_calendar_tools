from pathlib import Path

import custom_components
import pytest
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

CAL = "calendar.test"


@pytest.fixture(autouse=True)
def _custom(enable_custom_integrations, monkeypatch):
    """Load custom_components from this repository."""
    ours = Path(__file__).parents[1] / "custom_components"
    monkeypatch.setattr(custom_components, "__path__", [str(ours)])


@pytest.fixture
async def calendar(hass: HomeAssistant, tmp_path):
    """A real Local calendar, stored in tmp_path."""
    await hass.config.async_set_time_zone("Europe/Warsaw")
    hass.config.config_dir = str(tmp_path)
    (tmp_path / ".storage").mkdir()
    assert await async_setup_component(hass, "calendar", {})
    entry = MockConfigEntry(
        domain="local_calendar", data={"calendar_name": "test", "storage_key": "test"}
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return hass.data["calendar"].get_entity(CAL)


@pytest.fixture
async def tools(hass: HomeAssistant, calendar):
    entry = MockConfigEntry(domain="calendar_tools", title="Calendar Tools")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry
