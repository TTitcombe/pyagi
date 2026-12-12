import threading
from typing import Iterable, Literal, Protocol, TypedDict

from pyagi.models.base import BaseModel
from pyagi.types import Message


# Every change to the context is one of these. Replaying them in order rebuilds the context exactly,
# which is what makes a session resumable.
class MessageEntry(TypedDict):
    kind: Literal["message"]
    message: Message

class ResetEntry(TypedDict):
    kind: Literal["reset"]

class CompactEntry(TypedDict):
    kind: Literal["compact"]
    summary: Message

type Entry = MessageEntry | ResetEntry | CompactEntry


class ContextLog(Protocol):
    """Anywhere entries can be recorded.

    ContextManager doesn't know or care what's behind it (a file, a list in a test...).
    """
    def append(self, entry: Entry) -> None: ...


class ContextManager:
    """
    Holds the messages sent to the model.

    Every change goes through one path: record the entry to `log` (if any), then `_apply` it. `load` runs
    saved entries through the same `_apply`, so a resumed context can't differ from the one that was saved.
    """
    def __init__(self, system: str | None, log: ContextLog | None = None):
        self.system_prompt = system
        self.log = log
        self.messages: list[Message] = self._fresh()

    def _fresh(self) -> list[Message]:
        # The system prompt isn't logged: it comes from current config, so changing it affects resumed sessions.
        return [{"role": "system", "content": self.system_prompt}] if self.system_prompt else []

    def _apply(self, entry: Entry) -> None:
        match entry["kind"]:
            case "message":
                self.messages.append(entry["message"])
            case "reset":
                self.messages = self._fresh()
            case "compact":
                self.messages = [*self._fresh(), entry["summary"]]

    def _record(self, entry: Entry) -> None:
        # Written before applying, so if the write fails the context is unchanged and still matches the log.
        if self.log is not None:
            self.log.append(entry)
        self._apply(entry)

    def load(self, entries: Iterable[Entry], log: ContextLog | None) -> None:
        """Replace the context with one rebuilt from `entries`, then record future changes to `log`."""
        self.messages = self._fresh()
        for entry in entries:
            self._apply(entry)
        self.log = log

    def reset(self) -> None:
        self._record({"kind": "reset"})

    def add(self, messages: Message | list[Message]) -> None:
        for message in messages if isinstance(messages, list) else [messages]:
            self._record({"kind": "message", "message": message})

    def compact(self, model: BaseModel, guidance: str | None = None, cancel: threading.Event | None = None) -> bool:
        """Returns False when there is nothing to compact. Raises Cancelled, leaving the context unchanged."""
        if all(m["role"] == "system" for m in self.messages):
            return False
        guidance = guidance or "Summarise the key parts of this conversation so that another AI can pick it up. Include provenance of what the user and you have done."
        output_message, _, _ = model.query([*self.messages, { "role": "user", "content": guidance }], [], cancel)

        self._record({"kind": "compact", "summary": {"role": "assistant", "content": output_message}})
        return True
