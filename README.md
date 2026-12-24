# Calendar Tools

Home Assistant custom integration: change and delete calendar events from automations and scripts.

Home Assistant can update and delete events only in the calendar panel (WebSocket, by `uid`); automations get just `calendar.create_event` and `calendar.get_events`, and the latter does not return the `uid`. These actions call the same calendar methods as the panel:

| Action | What it does |
|---|---|
| `calendar_tools.get_events` | like `calendar.get_events` (same response layout), plus `uid`, `recurrence_id`, `rrule` |
| `calendar_tools.update_event` | changes one event by `uid`: time, title, description, location |
| `calendar_tools.delete_event` | deletes one event by `uid` |
| `calendar_tools.delete_events` | deletes all events overlapping a time window, no `uid` needed |

The calendar must support updating/deleting events (Local calendar does; many cloud calendars do not support updating).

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

Not included: changing the recurrence rule (`rrule`).
