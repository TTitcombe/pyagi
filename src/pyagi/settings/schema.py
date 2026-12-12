"""
Setting definitions: the single source of truth for what a UI shows in its settings view.

UIs render each setting by `kind` and never need to know about specific keys. To add a setting,
append to SETTINGS and read its value in `pyagi.session`.

Layout: a setting appears on its `tab` (None means the General tab). A setting with a `group` is also
listed on the General tab under that group's heading, e.g. each toolset's on/off toggle under "Tools".

Toolsets: "tools.<name>" enables the toolset built by `pyagi.session.TOOLSETS[<name>]`, and
"tools.<name>.<option>" settings configure it.
"""
from dataclasses import dataclass
from typing import Any, Callable, ClassVar, Literal

from pyagi.models.ollama import list_models

DEFAULT_MODEL = "qwen:8b"

@dataclass(frozen=True)
class SettingView:
    """A setting as a UI sees it: definition, current value and resolved options."""
    key: str
    label: str
    kind: Literal["toggle", "select", "text"]
    group: str | None
    tab: str | None
    description: str
    value: Any
    options: list[str] | None


@dataclass(frozen=True)
class Toggle:
    kind: ClassVar[Literal["toggle"]] = "toggle"
    key: str
    label: str
    default: bool
    group: str | None = None
    tab: str | None = None
    description: str = ""

    def validate(self, value: Any) -> None:
        if not isinstance(value, bool):
            raise ValueError(f"{self.key} must be true or false, got {value!r}")

    def view(self, value: Any) -> SettingView:
        return SettingView(self.key, self.label, self.kind, self.group, self.tab, self.description, value, None)


@dataclass(frozen=True)
class Select:
    kind: ClassVar[Literal["select"]] = "select"
    key: str
    label: str
    default: str
    options: Callable[[], list[str]]  # called each time the settings view opens, so it can be dynamic
    group: str | None = None
    tab: str | None = None
    description: str = ""

    def validate(self, value: Any) -> None:
        if value not in self.options():
            raise ValueError(f"{value!r} is not an option for {self.key}")

    def view(self, value: Any) -> SettingView:
        options = self.options()
        # A saved value can disappear from the options (e.g. a model was removed); still show it.
        if value not in options:
            options = [value, *options]
        return SettingView(self.key, self.label, self.kind, self.group, self.tab, self.description, value, options)


@dataclass(frozen=True)
class Text:
    kind: ClassVar[Literal["text"]] = "text"
    key: str
    label: str
    default: str
    group: str | None = None
    tab: str | None = None
    description: str = ""

    def validate(self, value: Any) -> None:
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{self.key} can't be empty")

    def view(self, value: Any) -> SettingView:
        return SettingView(self.key, self.label, self.kind, self.group, self.tab, self.description, value, None)


Setting = Toggle | Select | Text


SETTINGS: list[Setting] = [
    Select("model", "Model", default=DEFAULT_MODEL, options=list_models),
    Toggle("thinking", "Thinking mode", default=False),
    Toggle("tools.files", "Files", group="Tools", tab="Files", default=True,
           description="Read, edit and list files in the directory pyagi was started from"),
    Toggle("tools.email", "Email", group="Tools", tab="Email", default=False, description="A local mock mailbox"),
    Text("tools.email.path", "Mailbox file", tab="Email", default="~/.pyagi/email.json",
         description="JSON list of emails; created if missing"),
    Text("tools.email.address", "Your address", tab="Email", default="me@example.com",
         description="Sends from this address"),
    Toggle("tools.calendar", "Calendar", group="Tools", tab="Calendar", default=False, description="A local mock calendar"),
    Text("tools.calendar.path", "Calendar file", tab="Calendar", default="~/.pyagi/calendar.json",
         description="JSON list of events; created if missing"),
    Text("tools.calendar.address", "Your address", tab="Calendar", default="me@example.com",
         description="Added as an attendee to events you create"),
    Toggle("tools.websearch", "Web search", group="Tools", tab="Web search", default=False,
           description="Tavily search. Needs TAVILY_API_KEY"),
    Toggle("tools.people", "People knowledge base", group="Tools", tab="People", default=True, description="People / contacts knowledge base"),
    Text("tools.people.path", "People knowledge base folder", tab="People", default="~/.pyagi/people", description="Folder to store people/contacts")
]
