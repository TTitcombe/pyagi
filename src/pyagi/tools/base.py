from typing import Callable, Any
from pyagi.types import Tool
from abc import abstractmethod, ABC

class Toolset(ABC):
    @property
    @abstractmethod
    def name(self) -> str:
        ...

    @property
    def tools(self) -> list[Tool]:
        t: list[Tool] = []
        for _tool in self.tool_list:
            _tool["tool_name"] = self.name + "." + _tool["tool_name"]
            t.append(_tool)

        return t

    @property
    @abstractmethod
    def tool_list(self) -> list[Tool]:
        ...

    @property
    @abstractmethod
    def tool_mapping(self) -> dict[str, Callable]:
        ...

    def invoke(self, tool_name: str, params: dict) -> tuple[bool, Any]:
        internal_fn = self.tool_mapping.get(tool_name)

        if internal_fn is None:
            return False, None
        else:
            return True, internal_fn(**params)
