# Changelog

## 2026.12.24.2
- README: why the integration exists, which action to use, comparison with Spook, note on calendar triggers reading events ahead.
- Manifest: category *Calendars & to-dos* for the Marketplace. No changes in the actions.

## 2026.12.24.1
- New actions `update_event`, `delete_event` (by `uid`, same calendar methods as the calendar panel) and `get_events` (like `calendar.get_events`, plus `uid`).
- Setup in the GUI (one entry, nothing to configure). The `calendar_tools:` line in `configuration.yaml` is imported; a repair issue reminds to remove it. The actions work only while the integration is enabled.
- `delete_events`: the response also has `uid`, `location` and the lists `skipped` and `failed`; one failed deletion no longer hides what was already deleted; a window whose end is not later than its start is now an error. Existing calls work unchanged.
- Names, descriptions and errors in English and Polish; English ones also in `services.yaml`, so API clients such as MCP servers see them.
- README: buttons to install and to add the integration.
- Tests against the real Local calendar in CI.

## 2026.12.03.2
- `exclude_summary_contains`: skip events whose summary contains the text (e.g. delete the original but not the newly created pieces).

## 2026.12.03.1
- First release: `calendar_tools.delete_events` (delete events overlapping a time window, optional summary filter, returns the deleted events).
