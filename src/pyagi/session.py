"""The interface a UI uses. Nothing here knows about terminals; the TUI is one client, a GUI could be another."""
import threading
from typing import Any, Iterator

from pyagi.agent.basic import BasicLoopAgent
from pyagi.events import Event
from pyagi.models.ollama import OllamaDirect
from pyagi.settings.schema import SettingView
from pyagi.settings.store import SettingsStore
from pyagi.tools.manager import create_tools


def build_agent(settings: dict[str, Any]) -> BasicLoopAgent:
    model = OllamaDirect(settings["model"], thinking=settings["thinking"])
    # TODO: choose toolsets from the "tools.*" settings.
    tools = create_tools(file_io=True)
    return BasicLoopAgent(model, tools)


class Session:
    def __init__(self, store: SettingsStore):
        self.store = store
        self.agent = build_agent(store.values)

    def send(self, text: str, cancel: threading.Event | None = None) -> Iterator[Event]:
        """Blocking: makes model calls as it's iterated. UIs should consume it off their main thread.

        Set `cancel` to stop: the next check raises pyagi.models.base.Cancelled.
        """
        return self.agent.send(text, cancel)

    def clear(self) -> None:
        self.agent.clear()

    def compact(self, cancel: threading.Event | None = None) -> bool:
        """Returns False when there is nothing to compact. Raises Cancelled once `cancel` is set."""
        return self.agent.compact(cancel)

    def settings(self) -> list[SettingView]:
        return [s.view(self.store.values[s.key]) for s in self.store.settings.values()]

    def set_setting(self, key: str, value: Any) -> list[SettingView]:
        """Validate and save, then rebuild the agent so the change applies to the next message."""
        self.store.set(key, value)
        context = self.agent.context_manager
        self.agent = build_agent(self.store.values)
        self.agent.context_manager = context  # keep the conversation across setting changes
        return self.settings()
