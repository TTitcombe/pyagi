from typing import Any

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, VerticalScroll
from textual.events import Click, DescendantFocus
from textual.message import Message
from textual.reactive import reactive
from textual.screen import Screen
from textual.widget import Widget
from textual.widgets import Label, Select, Static

from pyagi.session import Session
from pyagi.settings.schema import SettingView


class SettingSelect(Select, inherit_bindings=False):
    # Select opens its menu on up/down too; drop those so arrows move between settings.
    BINDINGS = [Binding("enter,space", "show_overlay", "Show menu", show=False)]


class ToggleSwitch(Widget, can_focus=True):
    """One-line on/off control. Textual's Switch needs three lines to be legible."""
    BINDINGS = [Binding("enter,space", "toggle", "Toggle", show=False)]
    value = reactive(False)

    class Changed(Message):
        def __init__(self, toggle: "ToggleSwitch", value: bool):
            super().__init__()
            self.toggle = toggle
            self.value = value

    def __init__(self, value: bool, id: str):
        super().__init__(id=id)
        self.value = value

    def render(self) -> Text:
        return Text("● on", style="green") if self.value else Text("○ off", style="dim")

    def action_toggle(self) -> None:
        self.value = not self.value
        self.post_message(self.Changed(self, self.value))

    def on_click(self, event: Click) -> None:
        self.action_toggle()


class SettingsScreen(Screen):
    """Renders whatever Session.settings() lists, by kind. Changes save immediately."""

    BINDINGS = [
        Binding("escape", "back", "Back"),
        Binding("up", "app.focus_previous", show=False),
        Binding("down", "app.focus_next", show=False),
        Binding("left", "cycle(-1)", show=False),
        Binding("right", "cycle(1)", show=False),
    ]

    DEFAULT_CSS = """
    #title { padding: 0 1; margin-bottom: 1; }
    .group { color: $text-muted; padding: 0 1; margin-top: 1; }
    .row { height: 1; padding: 0 1; }
    .row:focus-within { background: $boost; }
    .row Label { width: 1fr; }
    .row ToggleSwitch { width: 8; }
    .row Select { width: 32; }
    #description { color: $text-muted; padding: 0 1; margin-top: 1; height: 1; }
    #footer { color: $text-muted; padding: 0 1; }
    """

    def __init__(self, session: Session):
        super().__init__()
        self.session = session
        self._settings: dict[str, SettingView] = {}  # widget id -> setting (widget ids can't contain the "." in keys)

    def compose(self) -> ComposeResult:
        yield Static(Text.assemble(("Settings", "bold"), "  ", (str(self.session.store.path), "dim")), id="title")
        with VerticalScroll():
            group = None
            for i, setting in enumerate(self.session.settings()):
                if setting.group != group:
                    group = setting.group
                    if group:
                        yield Static(group, classes="group")
                widget_id = f"setting-{i}"
                self._settings[widget_id] = setting
                with Horizontal(classes="row"):
                    yield Label(setting.label)
                    if setting.kind == "toggle":
                        yield ToggleSwitch(setting.value, id=widget_id)
                    else:
                        options = [(option, option) for option in setting.options or []]
                        yield SettingSelect(options, value=setting.value, allow_blank=False, compact=True, id=widget_id)
        yield Static(id="description")
        yield Static("↑↓ move · space/enter change · ←→ cycle option · click to change · esc back", id="footer")

    def on_mount(self) -> None:
        if self._settings:
            self.query_one(f"#{next(iter(self._settings))}").focus()

    def on_descendant_focus(self, event: DescendantFocus) -> None:
        setting = self._settings.get(event.widget.id or "")
        if setting:
            self.query_one("#description", Static).update(setting.description)

    def on_toggle_switch_changed(self, event: ToggleSwitch.Changed) -> None:
        self.save(event.toggle.id, event.value)

    def on_select_changed(self, event: Select.Changed) -> None:
        self.save(event.select.id, event.value)

    def save(self, widget_id: str | None, value: Any) -> None:
        setting = self._settings.get(widget_id or "")
        # Select also posts Changed when its initial value is set, so ignore non-changes.
        if setting is None or value == setting.value:
            return
        try:
            views = self.session.set_setting(setting.key, value)
        except (KeyError, ValueError) as e:
            self.notify(str(e), severity="error")
            return
        self._settings[widget_id] = next(v for v in views if v.key == setting.key)

    def action_cycle(self, step: int) -> None:
        widget = self.focused
        setting = self._settings.get(widget.id or "") if widget else None
        if isinstance(widget, ToggleSwitch):
            widget.action_toggle()
        elif isinstance(widget, SettingSelect) and setting and setting.options:
            options = setting.options
            widget.value = options[(options.index(setting.value) + step) % len(options)]

    def action_back(self) -> None:
        self.dismiss()
