import threading
from contextlib import closing
from dataclasses import dataclass
from abc import abstractmethod, ABC
from pyagi.types import ToolUse, Message, ToolAttempt, Tool
from typing import List, Literal, Iterator

@dataclass
class Delta: text: str; kind: Literal["content", "thinking"]

@dataclass
class Done: message: str; thinking: str; tool_attempts: list[ToolAttempt]

class Cancelled(Exception):
    """The caller set its cancel event."""


def check_cancelled(cancel: threading.Event | None) -> None:
    if cancel is not None and cancel.is_set():
        raise Cancelled()


class BaseModel(ABC):
    def __init__(self, model: str):
        self.model = model

    @abstractmethod
    def stream(self, messages, tools) -> Iterator[Delta | Done]: ...

    def query(self, messages, tools, cancel: threading.Event | None = None):
        # closing() shuts the stream as soon as we stop reading, which drops the connection so the model stops generating.
        with closing(self.stream(messages, tools)) as chunks:
            for chunk in chunks:
                check_cancelled(cancel)
                if isinstance(chunk, Done):
                    return chunk.message, chunk.thinking, chunk.tool_attempts
        raise RuntimeError("Model stream ended without a Done")
