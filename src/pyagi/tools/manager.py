from typing import Any
from pyagi.tools.base import Toolset


class ToolManager:
    def __init__(self):
        self.toolsets: dict[str, Toolset] = {}

    def register(self, name: str, toolset: Toolset) -> None:
        """Adds the toolset, replacing any already registered under `name`."""
        self.toolsets[name] = toolset

    def remove(self, name: str) -> None:
        self.toolsets.pop(name, None)

    @property
    def tools(self):
        all_tools = []
        for toolset in self.toolsets.values():
            all_tools.extend(toolset.tools)

        return all_tools

    def invoke(self, tool_name: str, params: dict) -> tuple[bool, Any]:
        for toolset in self.toolsets.values():
            did_match, result = toolset.invoke(tool_name, params)
            if did_match:
                return True, result

        return False, None
