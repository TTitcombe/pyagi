from pyagi.context.manager import ContextManager
from pyagi.tools.manager import ToolManager
import json
from typing import Iterator
from pyagi.events import Event, Thinking, Message, ToolCall, ToolResult, Error, TurnEnd
from pyagi.types import Message as ContextMessage, ToolAttempt
from pyagi.models.base import BaseModel
from abc import ABC, abstractmethod

class BaseAgent(ABC):
    def __init__(self, model: BaseModel, tool_manager: ToolManager):
        self.model = model
        self.tools = tool_manager

    @abstractmethod
    def send(self, text: str) -> Iterator[Event]:
        """Run one user turn, yielding what happens. Ends with TurnEnd."""
        ...

class BasicLoopAgent(BaseAgent):
    """
    Take one user message and call the model until it stops calling tools, up to max_steps model calls.

    No memory management.
    """
    def __init__(self, model: BaseModel, tool_manager: ToolManager, system: str | None = None, max_steps: int = 6):
        super().__init__(model, tool_manager)
        system = system or "You are an agent helping with personal tasks"
        self.context_manager = ContextManager(system)
        # Backstop against an infinite tool loop. To be removed when this is less buggy.
        self.max_steps = max_steps

    def clear(self) -> None:
        self.context_manager.reset()

    def compact(self) -> bool:
        return self.context_manager.compact(self.model)

    def send(self, text: str) -> Iterator[Event]:
        self.context_manager.add({ "role": "user", "content": text })

        for _ in range(self.max_steps):
            message, thinking, tool_attempts = self.model.query(self.context_manager.messages, self.tools.tools)
            self.context_manager.add({
                "role": "assistant",
                "content": message,
                "thinking": thinking,
            })
            if thinking:
                yield Thinking(thinking)
            if message:
                yield Message(message)

            for attempt in tool_attempts:
                yield ToolCall(attempt["tool_name"], attempt["inputs"])
                ok, output = self.invoke(attempt)
                self.context_manager.add({ "role": "tool", "content": output })
                yield ToolResult(attempt["tool_name"], ok, output)

            if not tool_attempts:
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
