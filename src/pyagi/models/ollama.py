import logging
import statistics
from abc import abstractmethod
from hashlib import new
import json
import re
from typing import List, Callable, Iterator
import requests

from pyagi.models.base import BaseModel, Done, Delta
from pyagi.types import ToolUse, Message, ToolAttempt, Tool

OLLAMA_HOST = "http://localhost:11434"
OLLAMA_URL = f"{OLLAMA_HOST}/api/chat"

logger = logging.getLogger(__name__)


def list_models(host: str = OLLAMA_HOST) -> list[str]:
    """Names of the installed models, or [] if Ollama can't be reached."""
    try:
        r = requests.get(f"{host}/api/tags", timeout=2)
        r.raise_for_status()
    except requests.RequestException as e:
        logger.warning("Couldn't list Ollama models: %s", e)
        return []
    return sorted(m["name"] for m in r.json()["models"])


class OllamaChatModel(BaseModel):
    """
    Use ollama chat api to invoke a model.

    Inserts tools into chat template and extracts tool use on our behalf.
    """
    def stream(self, messages: List[Message], tools: List[Tool]):
        raise NotImplementedError()

class OllamaDirect(BaseModel):
    def __init__(self, model: str, ollama_url: str = OLLAMA_URL, thinking: bool = False):
        super().__init__(model)
        self.ollama_url = ollama_url
        self.tool_use_regex = rf'<tool>(.+?)</tool>'
        self.thinking = thinking

    def process_message(self, message: str) -> str:
        return re.sub(self.tool_use_regex, "", message).strip()

    def process_tools(self, message: str) -> list[ToolAttempt]:
        tool_regex = re.findall(self.tool_use_regex, message, re.DOTALL)
        tools: list[ToolAttempt] = []

        for maybe_tool in tool_regex:
            try:
                #print(f"Got json regex: {maybe_tool}")
                tool_json = json.loads(maybe_tool)
                tool_name = tool_json["tool"]
                tool_params = tool_json["parameters"] if "parameters" in tool_json else {}
                #print(f"Got tool: {tool_name} | {tool_params}")
                tools.append({ "tool_name": tool_name, "inputs": tool_params })
            except Exception as e:
                logger.warning("Error parsing tool: %s", e)

        return tools

    def add_tool_to_system(self, messages: List[Message], tools: List[Tool]) -> List[Message]:
        new_messages: list[Message] = []
        for message in messages:
            if message["role"] == "system":
                new_message: Message = {
                    "role": "system",
                    "content": message["content"] + f"\n\n{self.tool_prompt(tools)}"
                }
                new_messages.append(new_message)
            else:
                new_messages.append(message)

        return new_messages

    @staticmethod
    def tool_prompt(tools: List[Tool]):
        prompt = "You have access to the following tools:\n<tools>"

        for tool in tools:
            prompt += f"<tool_definition>{tool['tool_name']}:\n{tool['parameters']}\n{tool['description']}</tool_definition>\n"

        prompt += '\n</tools>\n\nInvoke a tool by outputting\n<tool>\n{"tool": tool_name, "parameters": <dict of parameters>}\n</tool>'
        return prompt.strip()

    def stream(self, messages: List[Message], tools: List[Tool]) -> Iterator[Done | Delta]:
        processed_messages = self.add_tool_to_system(messages, tools)
        # print("Sending...")
        # for _m in processed_messages:
        #     print(_m["content"])

        payload = {
            "model": self.model,
            "messages": processed_messages,
            "stream": True,
            "think": self.thinking,
        }

        # A cold model has to be loaded into memory first, which can take a while.
        message: str = ""
        thinking: str = ""

        with requests.post(self.ollama_url, json=payload, timeout=300, stream=True) as r:
            r.raise_for_status()
            for line in r.iter_lines():
                if not line:
                    continue

                line_json = json.loads(line)

                if (err := line_json.get("error", None)) is not None:
                    raise Exception(f"Error parsing message: {err}")

                line_message = line_json.get("message", {})

                if line_content := line_message.get("content", ""):
                    message += line_content
                    yield Delta(line_content, "content")

                if line_thinking := line_message.get("thinking", ""):
                    thinking += line_thinking
                    yield Delta(line_thinking, "thinking")

                if line_json.get("done", False):
                    break

        yield Done(self.process_message(message), thinking, self.process_tools(message))
