"""What the agent reports during a turn. Plain values so any UI (or a future server, via dataclasses.asdict) can use them."""
from dataclasses import dataclass, field
from typing import Any, Literal


@dataclass(frozen=True)
class Thinking:
    text: str
    type: Literal["thinking"] = field(default="thinking", init=False)


@dataclass(frozen=True)
class Message:
    text: str
    type: Literal["message"] = field(default="message", init=False)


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


Event = Thinking | Message | ToolCall | ToolResult | Error | TurnEnd
