# Calendar Tools

Home Assistant custom integration. HA has no service to delete a calendar event (only the UI/WebSocket does, by `uid`), and `calendar.get_events` does not return the `uid`. This adds `calendar_tools.delete_events`: deletes every event of a calendar that overlaps a time window (optionally only those whose summary contains a text, or skipping those whose summary contains another text) and returns the deleted events, so an automation can cut/shift an event (delete + `calendar.create_event`).

`configuration.yaml` (then restart HA):
```yaml
calendar_tools:
```

Example:
```yaml
- action: calendar_tools.delete_events
  data:
    entity_id: calendar.rozladowanie_magazynu
    start_date_time: "{{ now().strftime('%Y-%m-%d %H:%M:%S') }}"
    end_date_time: "{{ (now() + timedelta(minutes=1)).strftime('%Y-%m-%d %H:%M:%S') }}"
  response_variable: usuniete   # usuniete.deleted = [{summary, description, start, end}]
```

Not yet: recurring events (skipped with a warning), update service, tests.
