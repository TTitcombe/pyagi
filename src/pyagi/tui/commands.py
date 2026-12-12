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
    run: Callable[["ChatScreen", str], None]


def open_settings(chat: "ChatScreen", args: str = "") -> None:
    chat.app.push_screen(SettingsScreen(chat.session), lambda _: chat.refresh_header())


def clear(chat: "ChatScreen", args: str = "") -> None:
    chat.session.clear()
    chat.clear_transcript()


def compact(chat: "ChatScreen", args: str = "") -> None:
    def job(cancel: threading.Event) -> None:
        compacted = chat.session.compact(cancel)
        chat.app.call_from_thread(chat.note, "Conversation compacted." if compacted else "Nothing to compact.")
    chat.start(job, "Compacting")

def rename(chat: "ChatScreen", name: str = "") -> None:
    if not name:
        chat.note("Usage: /rename <name>")
        return

    normalised_name = name.strip()[:128].strip()
    if normalised_name:
        chat.session.rename(name)
        chat.note(f"Session renamed to {normalised_name}")
        chat.refresh_header()
        chat.refresh_prompt_title()
        return
    else:
        chat.note("Invalid session name")

def show_help(chat: "ChatScreen", args: str = "") -> None:
    chat.note("\n".join(f"{c.name:<11}{c.description}" for c in COMMANDS.values()))


COMMANDS: dict[str, Command] = {c.name: c for c in [
    Command("/settings", "Open settings", open_settings),
    Command("/clear", "Clear the conversation", clear),
    Command("/compact", "Summarise the conversation to free up context", compact),
    Command("/rename", "Rename the session", rename),
    Command("/help", "List commands", show_help),
    Command("/exit", "Quit pyagi", lambda chat, _arg="": chat.app.exit()),
]}
