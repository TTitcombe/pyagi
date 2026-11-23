from typing import Any

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.events import Click, DescendantFocus
from textual.message import Message
from textual.reactive import reactive
from textual.screen import ModalScreen, Screen
from textual.widget import Widget
from textual.widgets import Input, Label, OptionList, Static, TabbedContent, TabPane

from pyagi.session import Session
from pyagi.settings.schema import SettingView


class OptionPicker(ModalScreen[str | None]):
    """A list with a search box above it. Dismisses with the chosen option, or None on Esc."""
    BINDINGS = [
        Binding("escape", "cancel", show=False),
        # The search box keeps focus, so the arrows move the list from here.
        Binding("down", "move(1)", show=False),
        Binding("up", "move(-1)", show=False),
    ]

    DEFAULT_CSS = """
    OptionPicker { align: center middle; }
    #picker { width: 60; height: auto; max-height: 80%; border: round $accent; background: $surface; padding: 0 1; }
    #picker Input { margin-bottom: 1; }
    #picker OptionList { height: auto; max-height: 15; }
    """

    def __init__(self, title: str, options: list[str], value: str):
        super().__init__()
        self.title_text = title
        self.options = options
        self.value = value
        self._shown: list[str] = []

    def compose(self) -> ComposeResult:
        with Vertical(id="picker"):
            yield Static(Text(self.title_text, style="bold"))
            yield Input(placeholder="Search…", compact=True)
            yield OptionList(compact=True)

    def on_mount(self) -> None:
        self.filter("")
        self.query_one(Input).focus()

    def filter(self, query: str) -> None:
        self._shown = [o for o in self.options if query.lower() in o.lower()]
        option_list = self.query_one(OptionList)
        option_list.clear_options()
        option_list.add_options([Text(o) for o in self._shown])
        if self._shown:
            option_list.highlighted = self._shown.index(self.value) if self.value in self._shown else 0

    def on_input_changed(self, event: Input.Changed) -> None:
        self.filter(event.value)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        highlighted = self.query_one(OptionList).highlighted
        if highlighted is not None:
            self.dismiss(self._shown[highlighted])

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        self.dismiss(self._shown[event.option_index])

    def action_move(self, step: int) -> None:
        option_list = self.query_one(OptionList)
        option_list.action_cursor_down() if step > 0 else option_list.action_cursor_up()

    def action_cancel(self) -> None:
        self.dismiss(None)


class SearchSelect(Widget, can_focus=True):
    """One-line select. Enter, space or a click opens an OptionPicker."""
    BINDINGS = [Binding("enter,space", "open", "Open", show=False)]
    value = reactive("")

    class Changed(Message):
        def __init__(self, select: "SearchSelect", value: str):
            super().__init__()
            self.select = select
            self.value = value

    def __init__(self, label: str, value: str, options: list[str], id: str):
        super().__init__(id=id)
        self.label = label
        self.value = value
        self.options = options

    def render(self) -> Text:
        return Text.assemble((self.value, "bold"), " ▾")

    def action_open(self) -> None:
        self.app.push_screen(OptionPicker(self.label, self.options, self.value), self.choose)

    def on_click(self, event: Click) -> None:
        self.action_open()

    def choose(self, value: str | None) -> None:
        if value is not None and value != self.value:
            self.value = value
            self.post_message(self.Changed(self, value))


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
    """Renders whatever Session.settings() lists, by kind, one tab per `tab`. Changes save immediately."""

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
    .row SearchSelect { width: auto; }
    .row Input { width: 50; }
    #description { color: $text-muted; padding: 0 1; margin-top: 1; height: 1; }
    #footer { color: $text-muted; padding: 0 1; }
    """

    def __init__(self, session: Session):
        super().__init__()
        self.session = session
        self._views: dict[str, SettingView] = {}
        # widget id -> setting key. Ids can't contain the "." in keys, and a setting can have a widget on two tabs.
        self._keys: dict[str, str] = {}

    def compose(self) -> ComposeResult:
        yield Static(Text.assemble(("Settings", "bold"), "  ", (str(self.session.store.path), "dim")), id="title")
        views = self.session.settings()
        self._views = {v.key: v for v in views}
        tabs: dict[str, list[SettingView]] = {"General": [v for v in views if v.tab is None or v.group]}
        for view in views:
            if view.tab:
                tabs.setdefault(view.tab, []).append(view)
        with TabbedContent():
            for tab, tab_views in tabs.items():
                with TabPane(tab), VerticalScroll(can_focus=False):  # so ↑ from the first row reaches the tab bar
                    group = None
                    for view in tab_views:
                        # Other tabs are a single toolset's settings, so group headings only make sense on General.
                        if tab == "General" and view.group != group:
                            group = view.group
                            if group:
                                yield Static(group, classes="group")
                        yield self.row(view)
        yield Static(id="description")
        yield Static("↑↓ move · ←→ switch tab or cycle option · space/enter change · click to change · esc back", id="footer")

    def row(self, view: SettingView) -> Horizontal:
        widget_id = f"setting-{len(self._keys)}"
        self._keys[widget_id] = view.key
        if view.kind == "toggle":
            widget = ToggleSwitch(view.value, id=widget_id)
        elif view.kind == "select":
            widget = SearchSelect(view.label, view.value, view.options or [], id=widget_id)
        else:
            widget = Input(view.value, compact=True, id=widget_id)
        return Horizontal(Label(view.label), widget, classes="row")

    def on_mount(self) -> None:
        if self._keys:
            self.query_one(f"#{next(iter(self._keys))}").focus()

    def on_descendant_focus(self, event: DescendantFocus) -> None:
        key = self._keys.get(event.widget.id or "")
        if key:
            self.query_one("#description", Static).update(self._views[key].description)

    def on_toggle_switch_changed(self, event: ToggleSwitch.Changed) -> None:
        self.save(event.toggle.id, event.value)

    def on_search_select_changed(self, event: SearchSelect.Changed) -> None:
        self.save(event.select.id, event.value)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self.save(event.input.id, event.value)

    def on_input_blurred(self, event: Input.Blurred) -> None:
        self.save(event.input.id, event.value)

    def save(self, widget_id: str | None, value: Any) -> None:
        key = self._keys.get(widget_id or "")
        if key is None or value == self._views[key].value:
            return
        try:
            self._views = {v.key: v for v in self.session.set_setting(key, value)}
        except (KeyError, ValueError) as e:
            self.notify(str(e), severity="error")
        # Show the saved value on every widget for this key: the other tab's copy, or the old value after an error.
        for other_id, other_key in self._keys.items():
            if other_key == key:
                self.query_one(f"#{other_id}").value = self._views[key].value  # type: ignore[attr-defined]

    def action_cycle(self, step: int) -> None:
        widget = self.focused
        key = self._keys.get(widget.id or "") if widget else None
        options = self._views[key].options if key else None
        if isinstance(widget, ToggleSwitch):
            widget.action_toggle()
        elif isinstance(widget, SearchSelect) and key and options:
            widget.choose(options[(options.index(self._views[key].value) + step) % len(options)])

    def action_back(self) -> None:
        if isinstance(self.focused, Input):  # Esc doesn't blur before the screen goes, so save an edit in progress
            self.save(self.focused.id, self.focused.value)
        self.dismiss()
