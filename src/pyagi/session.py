"""The interface a UI uses. Nothing here knows about terminals; the TUI is one client, a GUI could be another."""
from pyagi.tools.people import PeopleKnowledgeBase
import threading
from pathlib import Path
from typing import Any, Callable, Iterator

from pyagi.agent.basic import BasicLoopAgent
from pyagi.events import Event
from pyagi.models.ollama import OllamaDirect
from pyagi.settings.schema import SettingView
from pyagi.settings.store import SettingsStore
from pyagi.tools.base import Toolset
from pyagi.tools.calendar import MockCalendar
from pyagi.tools.email import MockEmail
from pyagi.tools.file_io import FileToolset
from pyagi.tools.manager import ToolManager
from pyagi.tools.web_search import Websearch
from pyagi.transcript import SessionMeta, Transcript

# Toolset name -> builder from settings. Enabled by the "tools.<name>" toggle, configured by "tools.<name>.*".
# Each key must equal the built toolset's `name`, since that's what it's registered and removed under.
TOOLSETS: dict[str, Callable[[dict[str, Any]], Toolset]] = {
    "files": lambda s: FileToolset(),
    "email": lambda s: MockEmail(Path(s["tools.email.path"]).expanduser(), s["tools.email.address"]),
    "calendar": lambda s: MockCalendar(Path(s["tools.calendar.path"]).expanduser(), s["tools.calendar.address"], True),
    "websearch": lambda s: Websearch(),
    "people": lambda s: PeopleKnowledgeBase(Path(s["tools.people.path"]).expanduser())
}


def build_model(settings: dict[str, Any]) -> OllamaDirect:
    return OllamaDirect(settings["model"], thinking=settings["thinking"])


def build_agent(settings: dict[str, Any]) -> BasicLoopAgent:
    tools = ToolManager()
    for name, build in TOOLSETS.items():
        if settings.get(f"tools.{name}"):
            tools.register(build(settings))
    return BasicLoopAgent(build_model(settings), tools)


class Session:
    def __init__(self, store: SettingsStore, sessions_dir: Path | None = None):
        """With `sessions_dir`, the conversation is saved there as it happens and can be resumed. Without it, nothing is saved."""
        self.store = store
        self.sessions_dir = sessions_dir
        self.agent = build_agent(store.values)
        self.transcript: Transcript | None = None
        self.new_session()

    def new_session(self) -> None:
        """Start an empty conversation. It's only written to disk once the first message is sent."""
        if self.sessions_dir is None:
            self.agent.context_manager.load([], None)
            return
        self.transcript = Transcript.new(self.sessions_dir, model=self.store.values["model"])
        self.agent.context_manager.load([], self.transcript)

    @property
    def name(self) -> str | None:
        return self.transcript.meta.name if self.transcript else None

    def rename(self, name: str):
        if self.transcript:
            self.transcript.update(name=name)

    def resume(self, id: str) -> SessionMeta:
        if self.sessions_dir is None:
            raise RuntimeError("Sessions aren't being saved")
        transcript = Transcript.open(self.sessions_dir, id)
        self.agent.context_manager.load(transcript.entries(), transcript)
        self.transcript = transcript
        return transcript.meta

    def saved_sessions(self) -> list[SessionMeta]:
        return Transcript.list(self.sessions_dir) if self.sessions_dir else []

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
        """Validate, save and apply to the agent, so the change takes effect from the next message.

        Raises ValueError, leaving the old value saved, if the change can't be applied (e.g. a bad path).
        """
        previous = self.store.values[key]
        self.store.set(key, value)
        try:
            self._apply(key)
        except Exception as e:
            self.store.set(key, previous)
            raise ValueError(f"Couldn't apply {key}: {e}") from e
        return self.settings()

    def _apply(self, key: str) -> None:
        if not key.startswith("tools."):
            self.agent.model = build_model(self.store.values)
            if key == "model" and self.transcript is not None:
                self.transcript.update(model=self.store.values["model"])
            return
        name = key.split(".")[1]
        if name not in TOOLSETS:
            return
        if self.store.values[f"tools.{name}"]:
            self.agent.add_toolset(TOOLSETS[name](self.store.values))  # built first, so a failure changes nothing
        else:
            self.agent.remove_toolset(name)
