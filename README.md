# Calendar Tools

Home Assistant custom integration: change and delete calendar events from automations and scripts.

## Why it exists

A calendar is a good schedule for automations: a calendar trigger starts and stops a device, and the plan is visible and editable in the calendar panel. Automations often have to correct that plan – delay a start, extend a running event, change a value kept in the description, remove what is no longer needed. Out of the box this can be done by hand in the calendar panel, but not by an automation or a script.

State of Home Assistant 2026.12:

| Needed in an automation or script | What Home Assistant offers |
|---|---|
| change an event | only the WebSocket command `calendar/event/update`, used by the calendar panel; there is no `calendar.update_event` action |
| delete an event | only the WebSocket command `calendar/event/delete`; there is no `calendar.delete_event` action |
| find the `uid`, which both commands require | `calendar.get_events` leaves the `uid` out; only a calendar trigger has it (`trigger.calendar_event.uid`), and only for the event that triggered |

Automations and scripts can call actions, but have no action for sending a WebSocket command. So even an automation that knows the `uid` has nothing to pass it to. What remains are workarounds:

- **Creating a new event** next to the old one leaves a duplicate, and both events trigger automations.
- **Editing the `.ics` file** of a Local calendar bypasses the running integration, which keeps its own copy of the events.
- **An external program** using the WebSocket API needs an access token and one more service to maintain.

This integration adds the missing actions. Changing an event in place, instead of deleting and recreating it, keeps its `uid`, creates no duplicate, and does not lose the event if something fails halfway.

The same gap is described in the Home Assistant feature request [#3773](https://github.com/orgs/home-assistant/discussions/3773). If Home Assistant adds such actions itself, use those.

## Actions

These actions call the same calendar methods as the panel:

| Action | What it does |
|---|---|
| `calendar_tools.get_events` | like `calendar.get_events` (same response layout), plus `uid`, `recurrence_id`, `rrule` |
| `calendar_tools.update_event` | changes one event by `uid`: time, title, description, location |
| `calendar_tools.delete_event` | deletes one event by `uid` |
| `calendar_tools.delete_events` | deletes all events overlapping a time window, no `uid` needed |

The calendar must support updating/deleting events (Local calendar does; many cloud calendars do not support updating). If it does not, the action ends with a clear error. User permissions are checked as in the panel.

### Which action to use

| Situation | Action |
|---|---|
| Automation started by a calendar trigger | `update_event` / `delete_event` with `trigger.calendar_event.uid` |
| Any other trigger or a script | `get_events` first, then `update_event` / `delete_event` with the `uid` found |
| Clear a time window, `uid` not needed | `delete_events` |

### Alternative: Spook

[Spook](https://github.com/frenck/spook) 6.1, a large toolbox of extra actions, also has `calendar.find_events`, `calendar.update_event` and `calendar.delete_event`. If you already use it, it may be all you need. Differences:

| | Calendar Tools | Spook 6.1 |
|---|---|---|
| Scope | calendars only | many areas of Home Assistant |
| Update/delete | by `uid`, no time window | by exact title and/or `uid`, always within a time window |
| Fields left out of an update | title and times are required | kept from the existing event |
| Update of a recurring event | one occurrence, this and later ones, or the whole series | single occurrences |
| Delete everything in a window | yes, optionally by part of the title or except a part of the title | only events with the given title or `uid` |

## Setup

1. Install, then restart Home Assistant:

   [![Open in the Marketplace (HACS)](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=kriskomp&repository=ha_calendar_tools&category=integration)

2. Add the integration (nothing to configure):

   [![Add integration](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=calendar_tools)

By hand: add `kriskomp/ha_calendar_tools` as a custom repository (type *Integration*), then Settings → Devices & services → Add integration → *Calendar Tools*.

The old `calendar_tools:` line in `configuration.yaml` is imported automatically; remove it afterwards (a repair issue reminds you). Disabling or removing the integration stops the actions.

## Examples

Calendar trigger – the `uid` is already in the trigger (move the start by 15 minutes):
```yaml
- action: calendar_tools.update_event
  target:
    entity_id: calendar.work
  data:
    uid: "{{ trigger.calendar_event.uid }}"
    summary: "{{ trigger.calendar_event.summary }}"
    description: "{{ trigger.calendar_event.description or '' }}"
    start_date_time: "{{ as_datetime(trigger.calendar_event.start) + timedelta(minutes=15) }}"
    end_date_time: "{{ trigger.calendar_event.end }}"
```

Any other trigger – read the event first:
```yaml
- action: calendar_tools.get_events
  target:
    entity_id: calendar.work
  data:
    duration: "00:01:00"      # from now; or start_date_time / end_date_time
  response_variable: found    # found['calendar.work'].events[0].uid
```

Then delete it, if it was found:
```yaml
- if: "{{ found['calendar.work'].events | count > 0 }}"
  then:
    - action: calendar_tools.delete_event
      target:
        entity_id: calendar.work
      data:
        uid: "{{ found['calendar.work'].events[0].uid }}"
```

Delete by time window:
```yaml
- action: calendar_tools.delete_events
  data:
    entity_id: calendar.work
    start_date_time: "2026-12-24 10:00:00"
    end_date_time: "2026-12-24 10:01:00"
    exclude_summary_contains: private   # optional, also summary_contains
  response_variable: result   # result.deleted / result.skipped / result.failed
```

## Notes

- `update_event`: `summary`, start and end are always required, as in the panel. All-day events use `start_date`/`end_date`. If `description` or `location` is left out, the result depends on the calendar integration (Local calendar keeps the old value), so pass them.
- `delete_events` deletes whole events, also all-day ones and those that started before the window. Recurring events are skipped. If some deletions fail, the rest is still done and they are listed in `failed`; without `response_variable` the action ends with an error.
- Recurring events: `update_event`/`delete_event` accept `recurrence_id` and `recurrence_range`; without them the whole series is affected.

- Calendar triggers read events about 15 minutes ahead. After an event is moved shortly before its start, the trigger may still fire at the old time with the old data. If that matters, check in the automation with `get_events` that the event with this `uid` is really in progress, and use its current description.

Not included: changing the recurrence rule (`rrule`); creating events (use `calendar.create_event`, which does not return the new `uid`).

Tested in CI with the real Local calendar, and on Home Assistant 2026.10 and 2026.12.

[Changelog](CHANGELOG.md) · [Report a problem](https://github.com/kriskomp/ha_calendar_tools/issues) · [MIT license](LICENSE)
