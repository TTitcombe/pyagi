import json
import threading
import time
from typing import Callable

from rich.text import Text
from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.containers import Horizontal, VerticalScroll
from textual.widget import Widget
from textual.widgets import Collapsible, Input, LoadingIndicator, Markdown, Static
from textual.widgets.markdown import MarkdownStream

from pyagi import events
from pyagi.models.base import Cancelled
from pyagi.session import Session
from pyagi.tui.commands import COMMANDS

MAX_TOOLS_IN_HEADER = 3
MAX_TOOL_OUTPUT_CHARS = 200


class ChatScreen(Screen):
    BINDINGS = [
        Binding("escape", "cancel", "Cancel", show=False),
        Binding("up", "history(-1)", show=False),
        Binding("down", "history(1)", show=False),
        Binding("tab", "tab", show=False)
    ]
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
    #prompt { margin: 0 1; border-title-align: right; border-title-color: $text-muted; }
    #hints { color: $text-muted; padding: 0 2; }
    #footer { color: $text-muted; padding: 0 2; }
    """

    def __init__(self, session: Session):
        super().__init__()
        self.session = session
        self._cancel: threading.Event | None = None
        self._status_label = ""
        # The reply and thinking currently streaming in, if any.
        self._reply: Markdown | None = None
        self._reply_stream: MarkdownStream | None = None
        self._thinking: Static | None = None
        self._thinking_text = ""

        self._history_offset: int = 0
        self._history: list[str] = []

    def compose(self) -> ComposeResult:
        yield Static(id="header")
        yield VerticalScroll(id="transcript")
        with Horizontal(id="status"):
            yield LoadingIndicator()
            yield Static(id="status-text")
        yield Input(placeholder="Message pyagi, or / for commands", id="prompt")
        yield Static(id="hints")
        yield Static("enter send · / commands · esc cancel · ctrl+q quit", id="footer")

    def on_mount(self) -> None:
        self.refresh_header()
        self.fill_history()
        self.query_one("#transcript", VerticalScroll).anchor()
        self.query_one("#prompt", Input).focus()

    def fill_history(self) -> None:
        if self.session.transcript is None:
            return

        for entry in self.session.transcript.entries():
            if entry["kind"] != "message" or entry["message"]["role"] != "user":
                continue
            self._history.append(entry["message"]["content"])

    def refresh_header(self) -> None:
        settings = {s.key: s for s in self.session.settings()}
        parts = [self.session.name or "pyagi"]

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

    def refresh_prompt_title(self) -> None:
        self.query_one("#prompt", Input).border_title = self.session.name or ""

    def on_input_changed(self, event: Input.Changed) -> None:
        value = event.value
        matches = [] if not value.startswith("/") or " " in value else [c for c in COMMANDS.values() if c.name.startswith(value)]
        self.query_one("#hints", Static).update(Text("\n".join(f"{c.name:<11}{c.description}" for c in matches)))

    def on_input_submitted(self, event: Input.Submitted) -> None:
        text = event.value.strip()
        event.input.clear()
        if not text:
            return

        self._history.append(text)

        if text.startswith("/"):
            command_name, *command_args = text.split()
            command = COMMANDS.get(command_name)
            if command is None:
                self.write(Static(Text(f"Unknown command {text.split()[0]}. Try /help."), classes="error"))
            else:
                command.run(self, " ".join(command_args))
            return

        self.write(Static(Text("> " + text, style="bold")))

        def job(cancel: threading.Event) -> None:
            for event in self.session.send(text, cancel):
                self.app.call_from_thread(self.show, event)
        self.start(job, "Working")

    def start(self, job: Callable[[threading.Event], None], label: str) -> None:
        """Run blocking agent work off the UI thread, showing `label` and disabling the prompt until it finishes.

        `job` gets a fresh cancel event per run, which Esc sets.
        """
        started = time.monotonic()
        status_text = self.query_one("#status-text", Static)
        self._status_label = label

        def tick() -> None:
            status_text.update(f"{self._status_label}… {time.monotonic() - started:.0f}s")
        tick()
        self._status_tick = tick
        self._status_timer = self.set_interval(1, tick)
        self._cancel = threading.Event()
        self.set_busy(True)
        self._run(job, self._cancel)

    def action_tab(self) -> None:
        prompt = self.query_one("#prompt", Input)
        value = prompt.value
        matches = [] if not value.startswith("/") or " " in value else [c for c in COMMANDS.values() if c.name.startswith(value)]
        if len(matches) == 1:
            text = matches[0].name
            prompt.value = text
            prompt.cursor_position = len(text)

    def action_history(self, step: int) -> None:
        self._history_offset = max(min(0, self._history_offset + step), -1 * len(self._history))
        try:
            text = self._history[self._history_offset]
        except IndexError:
            return

        prompt = self.query_one("#prompt", Input)
        prompt.value = text
        prompt.cursor_position = len(text)

    def action_cancel(self) -> None:
        if self._cancel is not None and not self._cancel.is_set():
            self._cancel.set()
            # Takes effect at the next streamed token, or when a running tool returns.
            self._status_label = "Cancelling"
            self._status_tick()

    @work(thread=True, exclusive=True)
    def _run(self, job: Callable[[threading.Event], None], cancel: threading.Event) -> None:
        try:
            job(cancel)
        except Cancelled:
            self.app.call_from_thread(self.note, "Cancelled.")
        except Exception as e:
            self.app.call_from_thread(self.show, events.Error(f"{type(e).__name__}: {e}"))
        finally:
            self.app.call_from_thread(self._finish)

    async def _finish(self) -> None:
        if self._reply_stream is not None:
            await self._reply_stream.stop()
        self._reply = self._reply_stream = self._thinking = None
        self._cancel = None
        self.set_busy(False)

    def set_busy(self, busy: bool) -> None:
        self.query_one("#status").display = busy
        prompt = self.query_one("#prompt", Input)
        prompt.disabled = busy
        if not busy:
            self._status_timer.stop()
            prompt.focus()

    async def show(self, event: events.Event) -> None:
        match event:
            case events.ThinkingDelta(text=text):
                if self._thinking is None:
                    self._thinking = Static(classes="note")
                    self._thinking_text = ""
                    self.write(Collapsible(self._thinking, title="thinking"))
                self._thinking_text += text
                self._thinking.update(Text(self._thinking_text))
            case events.Thinking(text=text):
                if self._thinking is None:
                    self.write(Collapsible(Static(Text(text), classes="note"), title="thinking"))
                self._thinking = None
            case events.MessageDelta(text=text):
                if self._reply_stream is None:
                    self._reply = Markdown()
                    self.write(self._reply)
                    self._reply_stream = Markdown.get_stream(self._reply)
                await self._reply_stream.write(text)
            case events.Message(text=text):
                # Swap the streamed text for the final version, which has the raw <tool> calls removed.
                if self._reply_stream is not None:
                    await self._reply_stream.stop()
                if self._reply is not None:
                    await (self._reply.update(text) if text else self._reply.remove())
                elif text:
                    self.write(Markdown(text))
                self._reply = self._reply_stream = None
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
