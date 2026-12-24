from datetime import datetime, timedelta
import json
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml
from homeassistant.config_entries import ConfigEntryDisabler, ConfigEntryState
from homeassistant.core import Context
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError, Unauthorized
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.service import async_get_all_descriptions
from homeassistant.setup import async_setup_component
import homeassistant.util.dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed, async_mock_service

CAL = "calendar.test"
DOMAIN = "calendar_tools"
DAY = "2027-01-05 "
ROOT = Path(__file__).parents[1] / "custom_components" / DOMAIN


async def create(hass, summary, start, end, **extra):
    kind = "date" if len(start) == 10 else "date_time"
    await hass.services.async_call(
        "calendar",
        "create_event",
        {"entity_id": CAL, "summary": summary, f"start_{kind}": start, f"end_{kind}": end, **extra},
        blocking=True,
    )


async def create_recurring(calendar):
    start = dt_util.as_local(datetime(2027, 1, 4, 10))
    await calendar.async_create_event(
        summary="R", dtstart=start, dtend=start + timedelta(hours=1), rrule="FREQ=DAILY;COUNT=5"
    )


async def call(hass, action, response=False, context=None, **data):
    return await hass.services.async_call(
        DOMAIN, action, {"entity_id": CAL, **data}, blocking=True, return_response=response, context=context
    )


async def events(hass, start="2027-01-01 00:00:00", end="2027-02-01 00:00:00"):
    out = await call(hass, "get_events", True, start_date_time=start, end_date_time=end)
    return out[CAL]["events"]


async def test_get_events_like_native_plus_uid(hass, tools):
    await create(hass, "A", DAY + "10:00:00", DAY + "11:00:00", description="d", location="l")
    window = {"start_date_time": DAY + "00:00:00", "duration": {"days": 1}}
    ours = await call(hass, "get_events", True, **window)
    native = await hass.services.async_call(
        "calendar", "get_events", {"entity_id": CAL, **window}, blocking=True, return_response=True
    )
    event = ours[CAL]["events"][0]
    assert event["uid"]
    assert native[CAL]["events"][0].items() <= event.items()


async def test_update_event_same_uid(hass, tools):
    await create(hass, "A", DAY + "10:00:00", DAY + "11:00:00", description="d", location="l")
    before = (await events(hass))[0]
    await call(
        hass, "update_event", uid=before["uid"], summary="B", description="d2",
        start_date_time=DAY + "10:15:00", end_date_time=DAY + "11:30:00",
    )
    after = await events(hass)
    assert len(after) == 1
    assert after[0]["uid"] == before["uid"]
    assert (after[0]["summary"], after[0]["description"]) == ("B", "d2")
    assert after[0]["start"] == "2027-01-05T10:15:00+01:00"
    assert after[0]["end"] == "2027-01-05T11:30:00+01:00"
    assert after[0]["location"] == "l"  # Local calendar keeps fields that are left out


async def test_update_same_result_as_websocket(hass, tools, hass_ws_client):
    for name in ("ws", "action"):
        await create(hass, name, DAY + "10:00:00", DAY + "11:00:00", description="d", location="l")
    uid = {e["summary"]: e["uid"] for e in await events(hass)}
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": "calendar/event/update", "entity_id": CAL, "uid": uid["ws"],
            "event": {"summary": "X", "dtstart": "2027-01-05T12:00:00", "dtend": "2027-01-05T13:00:00"},
        }
    )
    assert (await client.receive_json())["success"]
    await call(
        hass, "update_event", uid=uid["action"], summary="X",
        start_date_time=DAY + "12:00:00", end_date_time=DAY + "13:00:00",
    )
    first, second = ({k: v for k, v in e.items() if k != "uid"} for e in await events(hass))
    assert first == second


async def test_update_all_day(hass, tools):
    await create(hass, "A", "2027-01-05", "2027-01-06")
    uid = (await events(hass))[0]["uid"]
    await call(hass, "update_event", uid=uid, summary="A", start_date="2027-01-07", end_date="2027-01-08")
    assert (await events(hass))[0]["start"] == "2027-01-07"


async def test_update_across_dst_change(hass, tools):
    await create(hass, "A", "2027-03-27 20:00:00", "2027-03-28 08:00:00")
    window = ("2027-03-27 00:00:00", "2027-03-29 00:00:00")
    before = (await events(hass, *window))[0]
    await call(
        hass, "update_event", uid=before["uid"], summary="A",
        start_date_time="2027-03-27T21:00:00+01:00", end_date_time=before["end"],
    )
    after = (await events(hass, *window))[0]
    assert (after["start"], after["end"]) == ("2027-03-27T21:00:00+01:00", "2027-03-28T08:00:00+02:00")


@pytest.mark.parametrize(
    "bad",
    [
        {"start_date_time": DAY + "11:00:00", "end_date_time": DAY + "10:00:00"},
        {"start_date_time": DAY + "11:00:00", "end_date_time": DAY + "11:00:00"},
        {},
        {
            "start_date_time": DAY + "10:00:00", "end_date_time": DAY + "11:00:00",
            "start_date": "2027-01-05", "end_date": "2027-01-06",
        },
    ],
)
async def test_update_invalid_changes_nothing(hass, tools, bad):
    await create(hass, "A", DAY + "10:00:00", DAY + "11:00:00")
    before = await events(hass)
    with pytest.raises(ServiceValidationError):
        await call(hass, "update_event", uid=before[0]["uid"], summary="B", **bad)
    assert await events(hass) == before


async def test_unknown_uid(hass, tools):
    with pytest.raises(HomeAssistantError):
        await call(
            hass, "update_event", uid="nope", summary="B",
            start_date_time=DAY + "10:00:00", end_date_time=DAY + "11:00:00",
        )
    with pytest.raises(HomeAssistantError):
        await call(hass, "delete_event", uid="nope")


async def test_uid_from_calendar_trigger(hass, tools, freezer):
    """trigger.calendar_event.uid can be passed straight to update_event."""
    freezer.move_to("2027-01-05T09:58:00+01:00")
    calls = async_mock_service(hass, "test", "automation")
    await create(hass, "A", DAY + "10:00:00", DAY + "11:00:00")
    assert await async_setup_component(
        hass, "automation",
        {
            "automation": {
                "triggers": {"trigger": "calendar", "entity_id": CAL, "event": "start", "offset": "-00:01:00"},
                "actions": {"action": "test.automation", "data": {"uid": "{{ trigger.calendar_event.uid }}"}},
            }
        },
    )
    await hass.async_block_till_done()
    freezer.move_to("2027-01-05T09:59:01+01:00")
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert [c.data["uid"] for c in calls] == [(await events(hass))[0]["uid"]]
    await hass.services.async_call("automation", "turn_off", {"entity_id": "all"}, blocking=True)


async def test_delete_event(hass, tools):
    for name in "AB":
        await create(hass, name, DAY + "10:00:00", DAY + "11:00:00")
    uid = next(e["uid"] for e in await events(hass) if e["summary"] == "A")
    await call(hass, "delete_event", uid=uid)
    assert [e["summary"] for e in await events(hass)] == ["B"]


async def test_one_occurrence(hass, calendar, tools):
    await create_recurring(calendar)
    second = (await events(hass))[1]
    await call(hass, "delete_event", uid=second["uid"], recurrence_id=second["recurrence_id"])
    left = await events(hass)
    assert len(left) == 4 and second["start"] not in [e["start"] for e in left]


async def test_delete_events(hass, calendar, tools):
    await create(hass, "A", DAY + "10:00:00", DAY + "11:00:00", description="d", location="l")
    await create(hass, "Keep me", DAY + "10:00:00", DAY + "11:00:00")
    await create(hass, "Next", DAY + "11:00:00", DAY + "12:00:00")
    await create_recurring(calendar)
    out = await call(
        hass, "delete_events", True,
        start_date_time=DAY + "10:30:00", end_date_time=DAY + "11:00:00", exclude_summary_contains="KEEP",
    )
    assert [(e["summary"], e["description"], e["location"]) for e in out["deleted"]] == [("A", "d", "l")]
    assert [e["summary"] for e in out["skipped"]] == ["R"]
    assert out["failed"] == []
    assert {e["summary"] for e in await events(hass)} == {"Keep me", "Next", "R"}


async def test_delete_events_reversed_window(hass, tools):
    with pytest.raises(ServiceValidationError):
        await call(hass, "delete_events", start_date_time=DAY + "12:00:00", end_date_time=DAY + "10:00:00")


async def test_delete_events_partial_failure(hass, calendar, tools):
    for name in "ABC":
        await create(hass, name, DAY + "10:00:00", DAY + "11:00:00")
    window = {"start_date_time": DAY + "10:00:00", "end_date_time": DAY + "10:01:00"}
    original = type(calendar).async_delete_event
    broken = next(e["uid"] for e in await events(hass) if e["summary"] == "B")

    async def flaky(self, uid, *args, **kwargs):
        if uid == broken:
            raise HomeAssistantError("disk")
        await original(self, uid, *args, **kwargs)

    with patch.object(type(calendar), "async_delete_event", flaky):
        out = await call(hass, "delete_events", True, **window)
        assert {e["summary"] for e in out["deleted"]} == {"A", "C"}
        assert [(e["summary"], e["error"]) for e in out["failed"]] == [("B", "disk")]
        with pytest.raises(HomeAssistantError):
            await call(hass, "delete_events", **window)


async def test_user_without_permission(hass, tools, hass_read_only_user):
    await create(hass, "A", DAY + "10:00:00", DAY + "11:00:00")
    uid = (await events(hass))[0]["uid"]
    with pytest.raises(Unauthorized):
        await call(hass, "delete_event", uid=uid, context=Context(user_id=hass_read_only_user.id))
    assert len(await events(hass)) == 1


async def test_gui_setup_once(hass, calendar):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] == "form" and not result["errors"]
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    assert await events(hass) == []
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert (result["type"], result["reason"]) == ("abort", "single_instance_allowed")
    assert not ir.async_get(hass).async_get_issue(DOMAIN, "yaml_line")


async def test_yaml_line_imported(hass, calendar):
    assert await async_setup_component(hass, DOMAIN, {DOMAIN: None})
    await hass.async_block_till_done()
    assert [e.state for e in hass.config_entries.async_entries(DOMAIN)] == [ConfigEntryState.LOADED]
    assert ir.async_get(hass).async_get_issue(DOMAIN, "yaml_line")
    assert await events(hass) == []


async def test_disabled_or_removed_stops_actions(hass, tools):
    await hass.config_entries.async_set_disabled_by(tools.entry_id, ConfigEntryDisabler.USER)
    with pytest.raises(ServiceValidationError):
        await events(hass)
    await hass.config_entries.async_set_disabled_by(tools.entry_id, None)
    assert await events(hass) == []
    await hass.config_entries.async_remove(tools.entry_id)
    with pytest.raises(ServiceValidationError):
        await events(hass)


async def test_descriptions(hass, tools):
    """The API returns names/descriptions of every action and field; translations match services.yaml."""
    described = (await async_get_all_descriptions(hass))[DOMAIN]
    raw = yaml.safe_load((ROOT / "services.yaml").read_text("utf-8"))
    en, pl = (json.loads((ROOT / f"translations/{x}.json").read_text("utf-8")) for x in ("en", "pl"))
    assert set(described) == set(raw) == {"get_events", "update_event", "delete_event", "delete_events"}
    for action, desc in described.items():
        assert desc["description"] == en["services"][action]["description"]
        for field, info in raw[action]["fields"].items():
            assert {k: info[k] for k in ("name", "description")} == en["services"][action]["fields"][field]

    def keys(tree):
        return {k: keys(v) for k, v in tree.items()} if isinstance(tree, dict) else None

    assert keys(en) == keys(pl)
