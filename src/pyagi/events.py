"""What the agent reports during a turn. Plain values so any UI (or a future server, via dataclasses.asdict) can use them."""
from dataclasses import dataclass, field
from typing import Any, Literal


@dataclass(frozen=True)
class Thinking:
    text: str
    type: Literal["thinking"] = field(default="thinking", init=False)


@dataclass(frozen=True)
class ThinkingDelta:
    """A piece of thinking as it streams in. The full text follows as Thinking."""
    text: str
    type: Literal["thinking_delta"] = field(default="thinking_delta", init=False)


@dataclass(frozen=True)
class Message:
    """The full reply after each model call, with tool calls removed. Can be empty."""
    text: str
    type: Literal["message"] = field(default="message", init=False)


@dataclass(frozen=True)
class MessageDelta:
    """A piece of the reply as it streams in. The full text, with tool calls removed, follows as Message."""
    text: str
    type: Literal["message_delta"] = field(default="message_delta", init=False)


@dataclass(frozen=True)
class ToolCall:
    name: str
    inputs: dict[str, Any]
    type: Literal["tool_call"] = field(default="tool_call", init=False)


@dataclass(frozen=True)
class ToolResult:
    name: str
    ok: bool
    output: str
    type: Literal["tool_result"] = field(default="tool_result", init=False)


@dataclass(frozen=True)
class Error:
    message: str
    type: Literal["error"] = field(default="error", init=False)


@dataclass(frozen=True)
class TurnEnd:
    type: Literal["turn_end"] = field(default="turn_end", init=False)


Event = Thinking | ThinkingDelta | Message | MessageDelta | ToolCall | ToolResult | Error | TurnEnd
