from pathlib import Path

# Global state: settings now; memories and files later.
PYAGI_HOME = Path.home() / ".pyagi"


def ensure_home() -> Path:
    PYAGI_HOME.mkdir(exist_ok=True)
    return PYAGI_HOME
