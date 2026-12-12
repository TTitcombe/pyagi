import datetime
from typing import Protocol, Sequence

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Input, OptionList, Static
from textual.widgets.option_list import Option

NAME_WIDTH = 50


class SavedSession(Protocol):
    @property
    def id(self) -> str: ...
    @property
    def name(self) -> str | None: ...
    @property
    def updated(self) -> str: ...  # ISO 8601


class SessionPicker(ModalScreen[str | None]):
    """Saved sessions with a search box that filters by name. Dismisses with the chosen session's id, or None on Esc."""
    BINDINGS = [
        Binding("escape", "cancel", show=False),
        # The search box keeps focus, so the arrows move the list from here.
        Binding("down", "move(1)", show=False),
        Binding("up", "move(-1)", show=False),
    ]

    DEFAULT_CSS = """
    SessionPicker { align: center middle; }
    #sessions { width: 76; height: auto; max-height: 80%; border: round $accent; background: $surface; padding: 0 1; }
    #sessions Input { margin-bottom: 1; }
    #sessions OptionList { height: auto; max-height: 20; }
    #sessions #empty { color: $text-muted; }
    """

    def __init__(self, sessions: Sequence[SavedSession]):
        super().__init__()
        self.sessions = sessions

    def compose(self) -> ComposeResult:
        with Vertical(id="sessions"):
            yield Static(Text("Resume a session", style="bold"))
            yield Input(placeholder="Search by name…", compact=True)
            yield OptionList(compact=True)
            yield Static(id="empty")

    def on_mount(self) -> None:
        self.filter("")
        self.query_one(Input).focus()

    def filter(self, query: str) -> None:
        query = query.strip().lower()
        shown = [s for s in self.sessions if query in (s.name or "").lower()] if query else list(self.sessions)
        option_list = self.query_one(OptionList)
        option_list.clear_options()
        option_list.add_options([Option(row(s), id=s.id) for s in shown])
        option_list.display = bool(shown)
        if shown:
            option_list.highlighted = 0
        empty = "" if shown else ("No sessions match." if query else "No saved sessions.")
        self.query_one("#empty", Static).update(empty)

    def on_input_changed(self, event: Input.Changed) -> None:
        self.filter(event.value)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        option_list = self.query_one(OptionList)
        if option_list.highlighted is not None:
            self.dismiss(option_list.get_option_at_index(option_list.highlighted).id)

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        self.dismiss(event.option.id)

    def action_move(self, step: int) -> None:
        option_list = self.query_one(OptionList)
        option_list.action_cursor_down() if step > 0 else option_list.action_cursor_up()

    def action_cancel(self) -> None:
        self.dismiss(None)


def row(session: SavedSession) -> Text:
    name = session.name or "None"
    if len(name) > NAME_WIDTH:
        name = name[:NAME_WIDTH - 1] + "…"
    return Text.assemble(
        (f"{name:<{NAME_WIDTH}}", "" if session.name else "dim"),
        "  ",
        (format_time(session.updated), "dim"),
    )


def format_time(iso: str) -> str:
    try:
        return datetime.datetime.fromisoformat(iso).strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return iso
