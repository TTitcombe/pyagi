from pyagi.context.manager import ContextManager
from pyagi.session import Session
from pyagi.settings.schema import SETTINGS
from pyagi.settings.store import SettingsStore
from pyagi.transcript import SessionMeta, Transcript

from test_cli import FakeModel


def test_meta_round_trips():
    meta = SessionMeta.new(model="m")
    assert SessionMeta.from_json(meta.to_json()) == meta


def test_nothing_written_until_first_entry(tmp_path):
    t = Transcript.new(tmp_path)
    t.update(name="x")
    assert Transcript.list(tmp_path) == []
    t.append({"kind": "reset"})
    assert [m.name for m in Transcript.list(tmp_path)] == ["x"]


def test_replay_rebuilds_context_including_compact_and_reset(tmp_path):
    t = Transcript.new(tmp_path)
    ctx = ContextManager("sys", log=t)
    ctx.add({"role": "user", "content": "a"})
    ctx.reset()
    ctx.add([{"role": "user", "content": "b"}, {"role": "assistant", "content": "c"}])
    ctx.compact(FakeModel([("summary", "", [])]))
    ctx.add({"role": "user", "content": "d"})

    resumed = ContextManager("sys")
    resumed.load(Transcript.open(tmp_path, t.meta.id).entries(), None)
    assert resumed.messages == ctx.messages
    assert [m["content"] for m in resumed.messages] == ["sys", "summary", "d"]


def test_truncated_last_line_is_skipped(tmp_path):
    t = Transcript.new(tmp_path)
    t.append({"kind": "message", "message": {"role": "user", "content": "a"}})
    with (t.folder / "entries.jsonl").open("a") as f:
        f.write('{"kind": "mess')
    assert len(list(t.entries())) == 1


def test_session_resume(tmp_path):
    store = SettingsStore(tmp_path / "settings.json", SETTINGS)
    first = Session(store, tmp_path / "sessions")
    first.agent.model = FakeModel([("hi there", "", [])])
    list(first.send("hello"))

    second = Session(store, tmp_path / "sessions")
    [saved] = second.saved_sessions()
    second.resume(saved.id)
    assert [m["content"] for m in second.agent.context_manager.messages][1:] == ["hello", "hi there"]

    # Later messages go to the resumed session, not a new one.
    second.agent.model = FakeModel([("again", "", [])])
    list(second.send("more"))
    assert len(second.saved_sessions()) == 1
    assert len(list(second.transcript.entries())) == 4
