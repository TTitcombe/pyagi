import json
import time
from typing import Callable

from rich.text import Text
from textual import work
from textual.app import ComposeResult
from textual.screen import Screen
from textual.containers import Horizontal, VerticalScroll
from textual.widget import Widget
from textual.widgets import Collapsible, Input, LoadingIndicator, Markdown, Static

from pyagi import events
from pyagi.session import Session
from pyagi.tui.commands import COMMANDS

MAX_TOOLS_IN_HEADER = 3
MAX_TOOL_OUTPUT_CHARS = 200


class ChatScreen(Screen):
    DEFAULT_CSS = """
    #header { color: $text-muted; padding: 0 1; margin-bottom: 1; }
    #transcript { padding: 0 1; }
    #transcript > * { margin-bottom: 1; }
    #transcript Markdown { margin: 0 0 1 0; padding: 0; }
    .note { color: $text-muted; }
    .error { color: $error; }
    #status { height: 1; padding: 0 2; display: none; }
    #status LoadingIndicator { width: 6; height: 1; min-height: 1; }
    #status-text { color: $text-muted; }
    #prompt { margin: 0 1; }
    #hints { color: $text-muted; padding: 0 2; }
    #footer { color: $text-muted; padding: 0 2; }
    """

    def __init__(self, session: Session):
        super().__init__()
        self.session = session

    def compose(self) -> ComposeResult:
        yield Static(id="header")
        yield VerticalScroll(id="transcript")
        with Horizontal(id="status"):
            yield LoadingIndicator()
            yield Static(id="status-text")
        yield Input(placeholder="Message pyagi, or / for commands", id="prompt")
        yield Static(id="hints")
        yield Static("enter send · / commands · ctrl+q quit", id="footer")

    def on_mount(self) -> None:
        self.refresh_header()
        self.query_one("#prompt", Input).focus()

    def refresh_header(self) -> None:
        settings = {s.key: s for s in self.session.settings()}
        parts = ["pyagi"]
        if "model" in settings:
            parts.append(str(settings["model"].value))
        if "thinking" in settings:
            parts.append("thinking " + ("on" if settings["thinking"].value else "off"))
        tools = [s.label for s in settings.values() if s.group == "Tools" and s.value is True]
        if tools:
            shown = " · ".join(tools[:MAX_TOOLS_IN_HEADER])
            if len(tools) > MAX_TOOLS_IN_HEADER:
                shown += f" + {len(tools) - MAX_TOOLS_IN_HEADER} more"
            parts.append(f"tools: {shown}")
        self.query_one("#header", Static).update(Text(" | ".join(parts)))

    def on_input_changed(self, event: Input.Changed) -> None:
        value = event.value
        matches = [] if not value.startswith("/") or " " in value else [c for c in COMMANDS.values() if c.name.startswith(value)]
        self.query_one("#hints", Static).update(Text("\n".join(f"{c.name:<11}{c.description}" for c in matches)))

    def on_input_submitted(self, event: Input.Submitted) -> None:
        text = event.value.strip()
        event.input.clear()
        if not text:
            return
        if text.startswith("/"):
            command = COMMANDS.get(text.split()[0])
            if command is None:
                self.write(Static(Text(f"Unknown command {text.split()[0]}. Try /help."), classes="error"))
            else:
                command.run(self)
            return

        self.write(Static(Text("> " + text, style="bold")))

        def job() -> None:
            for event in self.session.send(text):
                self.app.call_from_thread(self.show, event)
        self.start(job, "Working")

    def start(self, job: Callable[[], None], label: str) -> None:
        """Run blocking agent work off the UI thread, showing `label` and disabling the prompt until it finishes."""
        started = time.monotonic()
        status_text = self.query_one("#status-text", Static)

        def tick() -> None:
            status_text.update(f"{label}… {time.monotonic() - started:.0f}s")
        tick()
        self._status_timer = self.set_interval(1, tick)
        self.set_busy(True)
        self._run(job)

    @work(thread=True, exclusive=True)
    def _run(self, job: Callable[[], None]) -> None:
        try:
            job()
        except Exception as e:
            self.app.call_from_thread(self.show, events.Error(f"{type(e).__name__}: {e}"))
        finally:
            self.app.call_from_thread(self.set_busy, False)

    def set_busy(self, busy: bool) -> None:
        self.query_one("#status").display = busy
        prompt = self.query_one("#prompt", Input)
        prompt.disabled = busy
        if not busy:
            self._status_timer.stop()
            prompt.focus()

    def show(self, event: events.Event) -> None:
        match event:
            case events.Thinking(text=text):
                self.write(Collapsible(Static(Text(text), classes="note"), title="thinking"))
            case events.Message(text=text):
                self.write(Markdown(text))
            case events.ToolCall(name=name, inputs=inputs):
                self.write(Static(Text.assemble(("● ", "bold"), name, " ", (json.dumps(inputs), "dim"))))
            case events.ToolResult(ok=ok, output=output):
                if len(output) > MAX_TOOL_OUTPUT_CHARS:
                    output = output[:MAX_TOOL_OUTPUT_CHARS] + "…"
                self.write(Static(Text.assemble(("  ⎿ ", "green" if ok else "red"), (output, "dim"))))
            case events.Error(message=message):
                self.write(Static(Text(message), classes="error"))
            case events.TurnEnd():
                pass

    def note(self, text: str) -> None:
        self.write(Static(Text(text), classes="note"))

    def write(self, widget: Widget) -> None:
        transcript = self.query_one("#transcript", VerticalScroll)
        transcript.mount(widget)
        transcript.scroll_end(animate=False)

    def clear_transcript(self) -> None:
        self.query_one("#transcript", VerticalScroll).remove_children()
