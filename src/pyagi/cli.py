import logging

from dotenv import load_dotenv

from pyagi.home import ensure_home
from pyagi.session import Session
from pyagi.settings.schema import SETTINGS
from pyagi.settings.store import SettingsStore
from pyagi.tui.app import PyagiApp


def main() -> None:
    home = ensure_home()
    # The TUI owns the terminal, so logs go to a file.
    logging.basicConfig(filename=home / "pyagi.log", level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    load_dotenv(home / ".env")
    store = SettingsStore(home / "settings.json", SETTINGS)
    PyagiApp(Session(store, home / "sessions")).run()


if __name__ == "__main__":
    main()
