"""Print the packages of the core integrations used in tests, in the versions pinned by the installed HA."""
import json
from pathlib import Path

import homeassistant.components as components

for name in ("frontend", "local_calendar", "bluetooth"):  # bluetooth: fixtures of the test package
    manifest = json.loads((Path(components.__path__[0]) / name / "manifest.json").read_text())
    print("\n".join(manifest.get("requirements", [])))
