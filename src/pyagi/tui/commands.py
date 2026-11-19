"""Slash commands. These belong to the interface: the agent only ever receives messages for the model."""
import threading
from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable

from pyagi.tui.settings import SettingsScreen

if TYPE_CHECKING:
    from pyagi.tui.chat import ChatScreen


@dataclass(frozen=True)
class Command:
    name: str
    description: str
    run: Callable[["ChatScreen"], None]


def open_settings(chat: "ChatScreen") -> None:
    chat.app.push_screen(SettingsScreen(chat.session), lambda _: chat.refresh_header())


def clear(chat: "ChatScreen") -> None:
    chat.session.clear()
    chat.clear_transcript()


def compact(chat: "ChatScreen") -> None:
    def job(cancel: threading.Event) -> None:
        compacted = chat.session.compact(cancel)
        chat.app.call_from_thread(chat.note, "Conversation compacted." if compacted else "Nothing to compact.")
    chat.start(job, "Compacting")


def show_help(chat: "ChatScreen") -> None:
    chat.note("\n".join(f"{c.name:<11}{c.description}" for c in COMMANDS.values()))


COMMANDS: dict[str, Command] = {c.name: c for c in [
    Command("/settings", "Open settings", open_settings),
    Command("/clear", "Clear the conversation", clear),
    Command("/compact", "Summarise the conversation to free up context", compact),
    Command("/help", "List commands", show_help),
    Command("/exit", "Quit pyagi", lambda chat: chat.app.exit()),
]}
