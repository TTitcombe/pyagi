"""
Setting definitions: the single source of truth for what a UI shows in its settings view.

UIs render each setting by `kind` and never need to know about specific keys. To add a setting,
append to SETTINGS and read its value in `pyagi.session.build_agent`.
"""
from dataclasses import dataclass
from typing import Any, Callable, ClassVar, Literal

DEFAULT_MODEL = "deepseek-r1:14b"


@dataclass(frozen=True)
class SettingView:
    """A setting as a UI sees it: definition, current value and resolved options."""
    key: str
    label: str
    kind: Literal["toggle", "select"]
    group: str | None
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
    description: str = ""

    def validate(self, value: Any) -> None:
        if not isinstance(value, bool):
            raise ValueError(f"{self.key} must be true or false, got {value!r}")

    def view(self, value: Any) -> SettingView:
        return SettingView(self.key, self.label, self.kind, self.group, self.description, value, None)


@dataclass(frozen=True)
class Select:
    kind: ClassVar[Literal["select"]] = "select"
    key: str
    label: str
    default: str
    options: Callable[[], list[str]]  # called each time the settings view opens, so it can be dynamic
    group: str | None = None
    description: str = ""

    def validate(self, value: Any) -> None:
        if value not in self.options():
            raise ValueError(f"{value!r} is not an option for {self.key}")

    def view(self, value: Any) -> SettingView:
        options = self.options()
        # A saved value can disappear from the options (e.g. a model was removed); still show it.
        if value not in options:
            options = [value, *options]
        return SettingView(self.key, self.label, self.kind, self.group, self.description, value, options)


Setting = Toggle | Select


def ollama_models() -> list[str]:
    # TODO: list installed models via Ollama `GET /api/tags`.
    return [DEFAULT_MODEL]


SETTINGS: list[Setting] = [
    Select("model", "Model", default=DEFAULT_MODEL, options=ollama_models),
    Toggle("thinking", "Thinking mode", default=False),
    # TODO: one Toggle per toolset, e.g.
    # Toggle("tools.websearch", "Web search", group="Tools", default=False, description="Needs TAVILY_API_KEY"),
]
