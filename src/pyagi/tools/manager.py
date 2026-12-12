from typing import Any
from pyagi.tools.base import Toolset


class ToolManager:
    def __init__(self):
        self.toolsets: dict[str, Toolset] = {}

    def register(self, toolset: Toolset) -> None:
        """Adds the toolset, replacing any already registered with the same `name`."""
        self.toolsets[toolset.name] = toolset

    def remove(self, name: str) -> None:
        self.toolsets.pop(name, None)

    @property
    def tools(self):
        all_tools = []
        for toolset in self.toolsets.values():
            all_tools.extend(toolset.tools)

        return all_tools

    def invoke(self, tool: str, params: dict) -> tuple[bool, Any]:
        # Names the model makes up may have no dot; those find no toolset rather than raising.
        toolset_name, _, tool_name = tool.partition(".")
        toolset = self.toolsets.get(toolset_name)
        if toolset is None:
            return False, None

        return toolset.invoke(tool_name, params)
