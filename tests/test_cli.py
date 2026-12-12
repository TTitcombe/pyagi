import asyncio
import json
from typing import Callable

import pytest
from textual.widgets import Markdown

from pyagi import events
from pyagi.agent.basic import BasicLoopAgent
from pyagi.models.base import BaseModel, Delta, Done
from pyagi.session import Session
from pyagi.settings.schema import Select, Toggle
from pyagi.settings.store import SettingsStore
from pyagi.tools.base import Toolset
from pyagi.tools.manager import ToolManager
from pyagi.tui.app import PyagiApp
from pyagi.tui.chat import ChatScreen
from pyagi.tui.settings import OptionPicker, SearchSelect, SettingsScreen
from pyagi.types import Tool


class FakeModel(BaseModel):
    def __init__(self, replies):
        super().__init__("fake")
        self.replies = list(replies)

    def stream(self, messages, tools):
        message, thinking, tool_attempts = self.reply()
        if thinking:
            yield Delta(thinking, "thinking")
        if message:
            yield Delta(message, "content")
        yield Done(message, thinking, tool_attempts)

    def reply(self):
        return self.replies.pop(0) if self.replies else ("again", "", [{"tool_name": "echo.echo", "inputs": {"x": 1}}])


class Echo(Toolset):
    @property
    def name(self) -> str:
        return "echo"

    @property
    def tool_list(self) -> list[Tool]:
        return [{"tool_name": "echo", "description": "", "parameters": {}}]

    @property
    def tool_mapping(self) -> dict[str, Callable]:
        return {"echo": lambda **kw: kw}


def make_agent(replies, max_steps=6) -> BasicLoopAgent:
    tools = ToolManager()
    tools.register(Echo())
    return BasicLoopAgent(FakeModel(replies), tools, max_steps=max_steps)


SETTINGS = [
    Select("model", "Model", default="a", options=lambda: ["a", "b"]),
    Toggle("thinking", "Thinking mode", default=False),
    *[Toggle(f"tools.t{i}", f"T{i}", group="Tools", default=True) for i in range(5)],
]


# --- settings store ---

def test_store_defaults_saved_values_and_unknown_keys(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"model": "b", "future.key": 1}))
    store = SettingsStore(path, SETTINGS)
    assert store.values["model"] == "b" and store.values["thinking"] is False

    store.set("thinking", True)
    assert json.loads(path.read_text()) == store.values
    assert json.loads(path.read_text())["future.key"] == 1


def test_store_rejects_invalid_values(tmp_path):
    store = SettingsStore(tmp_path / "settings.json", SETTINGS)
    with pytest.raises(ValueError):
        store.set("model", "missing")
    with pytest.raises(ValueError):
        store.set("thinking", "yes")
    with pytest.raises(KeyError):
        store.set("nope", True)
    assert not (tmp_path / "settings.json").exists()


def test_select_view_keeps_a_saved_value_that_is_no_longer_an_option():
    assert SETTINGS[0].view("gone").options == ["gone", "a", "b"]


# --- agent ---

def test_send_runs_tools_then_ends_turn():
    agent = make_agent([
        ("let me check", "hmm", [{"tool_name": "echo.echo", "inputs": {"x": 1}}]),
        ("done", "", []),
    ])
    got = list(agent.send("hi"))
    assert got == [
        events.ThinkingDelta("hmm"),
        events.MessageDelta("let me check"),
        events.Thinking("hmm"),
        events.Message("let me check"),
        events.ToolCall("echo.echo", {"x": 1}),
        events.ToolResult("echo.echo", True, '{"x": 1}'),
        events.MessageDelta("done"),
        events.Message("done"),
        events.TurnEnd(),
    ]
    assert [m["role"] for m in agent.context_manager.messages] == ["system", "user", "assistant", "tool", "assistant"]


def test_send_stops_at_max_steps_without_exiting():
    got = list(make_agent([], max_steps=2).send("loop forever"))
    assert sum(isinstance(e, events.ToolCall) for e in got) == 2
    assert isinstance(got[-2], events.Error) and got[-1] == events.TurnEnd()


def test_unknown_tool_is_reported_not_raised():
    got = list(make_agent([("", "", [{"tool_name": "nope", "inputs": {}}]), ("ok", "", [])]).send("x"))
    assert events.ToolResult("nope", False, "nope failed to invoke") in got


def test_compact_replaces_context_with_summary():
    agent = make_agent([("summary", "", [])])
    agent.context_manager.add({"role": "user", "content": "old"})
    agent.compact()
    assert [m["content"] for m in agent.context_manager.messages][-1] == "summary"


# --- TUI ---

def make_session(tmp_path, replies=()) -> Session:
    session = Session(SettingsStore(tmp_path / "settings.json", SETTINGS))
    session.agent = make_agent(replies)
    return session


def run_app(session: Session, test):
    async def go():
        app = PyagiApp(session)
        async with app.run_test(size=(100, 30)) as pilot:
            await test(app, pilot)
    asyncio.run(go())


def test_header_truncates_tools(tmp_path):
    async def test(app, pilot):
        header = str(app.screen.query_one("#header").render())
        assert header == "pyagi | a | thinking off | tools: T0 · T1 · T2 + 2 more"
    run_app(make_session(tmp_path), test)


def test_message_goes_to_agent_and_reply_renders(tmp_path):
    async def test(app, pilot):
        await pilot.press(*"hello", "enter")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert app.screen.query_one(Markdown).source == "**hi**"
    session = make_session(tmp_path, [("**hi**", "", [])])
    run_app(session, test)
    assert session.agent.context_manager.messages[1] == {"role": "user", "content": "hello"}


def test_slash_commands_never_reach_agent(tmp_path):
    async def test(app, pilot):
        await pilot.press(*"/nope", "enter")
        await pilot.pause()
        assert "Unknown command /nope" in str(app.screen.query_one(".error").render())
        await pilot.press(*"/clear", "enter")
        await pilot.pause()
    session = make_session(tmp_path)
    run_app(session, test)
    assert [m["role"] for m in session.agent.context_manager.messages] == ["system"]


def test_settings_keyboard_and_click_save_and_update_header(tmp_path):
    async def test(app, pilot):
        await pilot.press(*"/settings", "enter")
        await pilot.pause()
        assert isinstance(app.screen, SettingsScreen)
        assert isinstance(app.focused, SearchSelect)

        await pilot.press("right")              # model a -> b without opening the menu
        await pilot.press("down", "space")      # thinking on
        await pilot.pause()
        assert session.store.values["model"] == "b" and session.store.values["thinking"] is True
        await pilot.click("#setting-2", offset=(2, 0))  # T0 switch off by mouse
        await pilot.pause()
        assert session.store.values["tools.t0"] is False
        await pilot.press("up", "left")         # back to thinking; left flips it off
        await pilot.press("escape")
        await pilot.pause()
        assert isinstance(app.screen, ChatScreen)
        assert str(app.screen.query_one("#header").render()) == "pyagi | b | thinking off | tools: T1 · T2 · T3 + 1 more"
    session = make_session(tmp_path)
    run_app(session, test)
    saved = json.loads((tmp_path / "settings.json").read_text())
    assert saved["model"] == "b" and saved["thinking"] is False and saved["tools.t0"] is False


def test_compact_on_empty_session_skips_model():
    agent = make_agent([])  # FakeModel would return a tool loop if called
    assert agent.compact() is False
    assert [m["role"] for m in agent.context_manager.messages] == ["system"]


def test_status_shows_while_working_and_empty_compact_is_reported(tmp_path):
    import threading
    release = threading.Event()

    class SlowModel(FakeModel):
        def reply(self):
            release.wait(5)
            return ("done", "", [])

    async def test(app, pilot):
        await pilot.press(*"/compact", "enter")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert "Nothing to compact." in str(app.screen.query(".note").last().render())

        session.agent.model = SlowModel([])
        await pilot.press(*"hi", "enter")
        await pilot.pause()
        assert app.screen.query_one("#status").display is True
        assert str(app.screen.query_one("#status-text").render()).startswith("Working… ")
        release.set()
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert app.screen.query_one("#status").display is False
    session = make_session(tmp_path)
    run_app(session, test)


# --- streaming and cancel ---

import threading

from textual.widgets import Input

from pyagi.models.base import Cancelled


class GatedModel(BaseModel):
    """Streams "Hel", waits for `gate`, then streams "lo". Records whether its stream was closed."""
    def __init__(self):
        super().__init__("gated")
        self.gate = threading.Event()
        self.closed = False

    def stream(self, messages, tools):
        try:
            yield Delta("Hel", "content")
            self.gate.wait(5)
            yield Delta("lo", "content")
            yield Done("Hello", "", [])
        finally:
            self.closed = True


def test_cancel_mid_stream_closes_model_stream_and_drops_partial_reply():
    model = GatedModel()
    agent = BasicLoopAgent(model, ToolManager())
    cancel = threading.Event()
    stream = agent.send("hi", cancel)
    assert next(stream) == events.MessageDelta("Hel")
    cancel.set()
    model.gate.set()
    with pytest.raises(Cancelled):
        next(stream)
    assert model.closed  # closing the stream is what drops Ollama's connection
    assert [m["role"] for m in agent.context_manager.messages] == ["system", "user"]


def test_cancelled_compact_leaves_context_unchanged():
    agent = make_agent([("summary", "", [])])
    agent.context_manager.add({"role": "user", "content": "old"})
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(Cancelled):
        agent.compact(cancel)
    assert [m["content"] for m in agent.context_manager.messages][-1] == "old"


def test_reply_streams_live_and_esc_cancels(tmp_path):
    model = GatedModel()

    async def test(app, pilot):
        await pilot.press(*"hi", "enter")
        for _ in range(50):
            await pilot.pause(0.02)
            if app.screen.query(Markdown) and app.screen.query_one(Markdown).source == "Hel":
                break
        assert app.screen.query_one(Markdown).source == "Hel"   # visible before the reply finishes
        await pilot.press("escape")
        assert "Cancelling" in str(app.screen.query_one("#status-text").render())
        model.gate.set()
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert "Cancelled." in str(app.screen.query(".note").last().render())
        assert app.screen.query_one("#prompt", Input).disabled is False
    session = make_session(tmp_path)
    session.agent.model = model
    run_app(session, test)
    assert [m["role"] for m in session.agent.context_manager.messages] == ["system", "user"]


class ToolTagModel(BaseModel):
    """Step 1 streams raw tool-call text; step 2 answers."""
    def __init__(self, first_text: str, first_message: str):
        super().__init__("tooltag")
        self.steps = [
            (first_text, Done(first_message, "", [{"tool_name": "echo.echo", "inputs": {}}])),
            ("ok", Done("ok", "", [])),
        ]

    def stream(self, messages, tools):
        text, done = self.steps.pop(0)
        yield Delta(text, "content")
        yield Done(done.message, done.thinking, done.tool_attempts)


@pytest.mark.parametrize("first_text,first_message,expected", [
    ('Sure <tool>{"tool": "echo"}</tool>', "Sure", ["Sure", "ok"]),   # streamed tool text replaced by clean text
    ('<tool>{"tool": "echo"}</tool>', "", ["ok"]),                     # reply that was only a tool call is removed
])
def test_final_message_replaces_streamed_text(tmp_path, first_text, first_message, expected):
    async def test(app, pilot):
        await pilot.press(*"go", "enter")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert [m.source for m in app.screen.query(Markdown)] == expected
    session = make_session(tmp_path)
    session.agent = BasicLoopAgent(ToolTagModel(first_text, first_message), session.agent.tools)
    run_app(session, test)


def test_select_opens_searchable_picker(tmp_path):
    many = ["deepseek-r1:14b", "gpt-oss:20b", "qwen3:14b", "qwen3:8b"]
    settings = [Select("model", "Model", default="deepseek-r1:14b", options=lambda: many), Toggle("thinking", "Thinking", default=False)]

    async def test(app, pilot):
        await pilot.press(*"/settings", "enter")
        await pilot.pause()
        await pilot.press("enter")
        await pilot.pause()
        assert isinstance(app.screen, OptionPicker)
        assert app.screen._shown == many
        await pilot.press(*"QWEN")                      # case-insensitive substring filter
        await pilot.pause()
        assert app.screen._shown == ["qwen3:14b", "qwen3:8b"]
        await pilot.press("down", "enter")              # second match
        await pilot.pause()
        assert isinstance(app.screen, SettingsScreen)
        await pilot.press("enter", "escape")            # reopen, then Esc keeps the value
        await pilot.pause()
        assert isinstance(app.screen, SettingsScreen)
    session = Session(SettingsStore(tmp_path / "settings.json", settings))
    run_app(session, test)
    assert session.store.values["model"] == "qwen3:8b"


def test_list_models_reads_ollama_tags(monkeypatch):
    from pyagi.models import ollama

    class Response:
        def raise_for_status(self): pass
        def json(self): return {"models": [{"name": "qwen3:8b"}, {"name": "deepseek-r1:14b"}]}

    monkeypatch.setattr(ollama.requests, "get", lambda url, timeout: Response())
    assert ollama.list_models() == ["deepseek-r1:14b", "qwen3:8b"]

    def unreachable(url, timeout):
        raise ollama.requests.ConnectionError("refused")
    monkeypatch.setattr(ollama.requests, "get", unreachable)
    assert ollama.list_models() == []


# --- toolset settings ---

from pyagi.session import TOOLSETS
from pyagi.settings.schema import SETTINGS as REAL_SETTINGS, Text

EMAIL_SETTINGS = [
    Select("model", "Model", default="a", options=lambda: ["a", "b"]),
    Toggle("thinking", "Thinking mode", default=False),
    Toggle("tools.email", "Email", group="Tools", tab="Email", default=False),
    Text("tools.email.path", "Mailbox file", tab="Email", default="unused"),
    Text("tools.email.address", "Your address", tab="Email", default="me@example.com"),
]


def test_every_toolset_toggle_has_a_builder():
    toggles = {s.key.split(".")[1] for s in REAL_SETTINGS if s.key.startswith("tools.") and s.key.count(".") == 1}
    assert toggles == set(TOOLSETS)


def test_toolset_settings_add_rebuild_and_remove_toolsets(tmp_path):
    session = Session(SettingsStore(tmp_path / "settings.json", EMAIL_SETTINGS))
    session.set_setting("tools.email.path", str(tmp_path / "mail.json"))
    assert "email" not in session.agent.tools.toolsets   # configuring a disabled toolset doesn't enable it

    session.set_setting("tools.email", True)
    assert (tmp_path / "mail.json").exists() and "email" in session.agent.tools.toolsets

    session.set_setting("tools.email.address", "sam@example.com")
    assert session.agent.tools.toolsets["email"].user_email == "sam@example.com"

    with pytest.raises(ValueError):
        session.set_setting("tools.email.path", str(tmp_path / "missing-dir" / "mail.json"))
    assert session.store.values["tools.email.path"] == str(tmp_path / "mail.json")
    assert session.agent.tools.toolsets["email"].email_filepath == tmp_path / "mail.json"

    session.set_setting("tools.email", False)
    assert "email" not in session.agent.tools.toolsets


def test_toolset_tab_mirrors_general_toggle_and_saves_text(tmp_path):
    store = SettingsStore(tmp_path / "settings.json", EMAIL_SETTINGS)
    store.set("tools.email.path", str(tmp_path / "mail.json"))
    session = Session(store)

    async def test(app, pilot):
        await pilot.press(*"/settings", "enter")
        await pilot.pause()
        # General: model, thinking, Email toggle. Email tab: Email toggle, path, address.
        assert [s._keys[f"setting-{i}"] for s in [app.screen] for i in range(6)] == [
            "model", "thinking", "tools.email", "tools.email", "tools.email.path", "tools.email.address"]
        await pilot.press("down", "down", "space")        # Email on from General
        await pilot.pause()
        assert app.screen.query_one("#setting-3").value is True
        await pilot.press("up", "up", "up", "right")       # to the tab bar, then the Email tab
        await pilot.pause()
        await pilot.press("down", "down", "down")          # past the toggle and path to the address
        await pilot.pause()
        assert app.focused.id == "setting-5"
        app.focused.value = "sam@example.com"
        await pilot.press("enter")
        await pilot.pause()
    run_app(session, test)
    assert session.store.values["tools.email"] is True
    assert session.agent.tools.toolsets["email"].user_email == "sam@example.com"
