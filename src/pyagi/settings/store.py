import json
from pathlib import Path
from typing import Any

from pyagi.settings.schema import Setting


class SettingsStore:
    """Setting values backed by a JSON file. Missing keys use schema defaults; unknown keys are kept."""
    def __init__(self, path: Path, settings: list[Setting]):
        self.path = path
        self.settings = {s.key: s for s in settings}
        saved = json.loads(path.read_text()) if path.exists() else {}
        self.values: dict[str, Any] = {key: s.default for key, s in self.settings.items()} | saved

    def set(self, key: str, value: Any) -> None:
        setting = self.settings.get(key)
        if setting is None:
            raise KeyError(f"Unknown setting: {key}")
        setting.validate(value)
        self.values[key] = value
        # Write then rename so a crash mid-write can't leave a truncated settings file.
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.values, indent=2) + "\n")
        tmp.replace(self.path)
