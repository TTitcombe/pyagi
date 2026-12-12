from pyagi.context.manager import ContextManager
from pyagi.tools.base import Toolset
from pyagi.tools.manager import ToolManager
import json
import threading
from contextlib import closing
from typing import Iterator
from pyagi.events import Event, Thinking, ThinkingDelta, Message, MessageDelta, ToolCall, ToolResult, Error, TurnEnd
from pyagi.types import Message as ContextMessage, ToolAttempt
from pyagi.models.base import BaseModel, Delta, Done, check_cancelled
from abc import ABC, abstractmethod

class BaseAgent(ABC):
    def __init__(self, model: BaseModel, tool_manager: ToolManager):
        self.model = model
        self.tools = tool_manager

    def add_toolset(self, toolset: Toolset) -> None:
        """Takes effect from the next model call. Replaces any toolset already added with the same `name`."""
        self.tools.register(toolset)

    def remove_toolset(self, name: str) -> None:
        self.tools.remove(name)

    @abstractmethod
    def send(self, text: str, cancel: threading.Event | None = None) -> Iterator[Event]:
        """Run one user turn, yielding what happens. Ends with TurnEnd, or raises Cancelled once `cancel` is set."""
        ...

class BasicLoopAgent(BaseAgent):
    """
    Take one user message and call the model until it stops calling tools, up to max_steps model calls.

    No memory management.
    """
    def __init__(self, model: BaseModel, tool_manager: ToolManager, system: str | None = None, max_steps: int = 25):
        super().__init__(model, tool_manager)
        system = system or "You are an agent helping with personal tasks"
        self.context_manager = ContextManager(system)
        # Backstop against an infinite tool loop. To be removed when this is less buggy.
        self.max_steps = max_steps

    def clear(self) -> None:
        self.context_manager.reset()

    def compact(self, cancel: threading.Event | None = None) -> bool:
        return self.context_manager.compact(self.model, cancel=cancel)

    def send(self, text: str, cancel: threading.Event | None = None) -> Iterator[Event]:
        # On Cancelled, whatever has completed (tool calls and their results) stays in the context; a reply
        # cut off mid-stream is dropped.
        self.context_manager.add({ "role": "user", "content": text })

        for _ in range(self.max_steps):
            done: Done | None = None
            # closing() shuts the stream as soon as we stop reading, which drops the connection so the model stops generating.
            with closing(self.model.stream(self.context_manager.messages, self.tools.tools)) as chunks:
                for chunk in chunks:
                    check_cancelled(cancel)
                    if isinstance(chunk, Done):
                        done = chunk
                    elif chunk.kind == "thinking":
                        yield ThinkingDelta(chunk.text)
                    else:
                        yield MessageDelta(chunk.text)

            if done is None:
                raise Exception("Done fragment not generated. Message incomplete.")

            self.context_manager.add({
                "role": "assistant",
                "content": done.message,
                "thinking": done.thinking,
            })

            if done.thinking:
                yield Thinking(done.thinking)
            # Always sent, even when empty (a reply that was only tool calls), so UIs know the streamed reply is complete.
            yield Message(done.message)

            for attempt in done.tool_attempts:
                check_cancelled(cancel)
                yield ToolCall(attempt["tool_name"], attempt["inputs"])
                ok, output = self.invoke(attempt)
                # Changed to assistant rather than 'tool' because some models don't have tool kind.
                self.context_manager.add({ "role": "assistant", "content": f"Called {attempt['tool_name']} with {json.dumps(attempt['inputs'])}; Output: {output}" })
                yield ToolResult(attempt["tool_name"], ok, output)

            if not done.tool_attempts:
                yield TurnEnd()
                return

        yield Error(f"Stopped after {self.max_steps} model calls without a final answer.")
        yield TurnEnd()

    def invoke(self, tool: ToolAttempt) -> tuple[bool, str]:
        try:
            did_invoke, tool_output = self.tools.invoke(tool["tool_name"], tool["inputs"])
        except Exception as e:
            return False, f"{tool['tool_name']} failed to run: {str(e)}"

        if did_invoke:
            return True, json.dumps(tool_output)
        # This is a terrible error message: the agent has no information to improve on.
        # TODO: tools handle their own errors and return structured errors.
        return False, f"{tool['tool_name']} failed to invoke"
