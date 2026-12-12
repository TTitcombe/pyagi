from typing import Callable
from pyagi.types import Tool
import os
import statistics
from pathlib import Path
from pyagi.tools.base import Toolset

class FileToolset(Toolset):
    def __init__(self, root: str | None = None):
        super().__init__()

        self.root = Path(root) if isinstance(root, str) else Path.cwd()

    @property
    def name(self) -> str:
        return "file_manager"

    def edit_file(self, filepath: str, new_content: str, old_content: str | None = None):
        """
        Edit part of a file by appending text to the end (creates file if does not exist).

        Params
        ------
        filepath: str
            Complete filepath to the file to edit or create
        content: str
            Content to insert.

        """

        p = self.root / filepath

        if not p.exists():
            p.touch()

        if not p.is_file():
            f"Failed: {str(p)} is not a file"

        text = p.read_text()

        if old_content is None:
            new_content = text + "\n" + new_content
            p.write_text(new_content)
            return f"{filepath} edited. Text appended."

        matches = 0
        last_index = None
        while True:
            next_match = text.index(old_content, last_index)
            if next_match < 0 or next_match is None:
                break
            if next_match > len(text):
                break
            else:
                matches += 1
                last_index = next_match


        if matches == 0:
            return f"Failed: found no instances of {old_content}. Read the file again."
        elif matches > 1:
            return f"Failed: found {matches} matches of {old_content}. Try narrowing the replacement term."
        else:
            new_content = text.replace(old_content, new_content)
            p.write_text(new_content)
            return f"{filepath} edited. Text replaced."

    def read_file(self, filepath: str):
        """
        Read the content of the given filepath.
        """
        p = self.root / filepath
        with p.open('r') as fp:
            out = fp.read()

        return out

    def grep_text(self, search_string: str, file_path: str):
        files_walked = 0
        matches: list[tuple[str, int, str]] = [] # filepath, line, match
        max_line_length = 10_000
        max_matches = 100

        file_path_as_path = Path(file_path)

        if not file_path_as_path.exists():
            return f"Failed to search: {file_path} does not exist. Try listing files."

        if file_path_as_path.is_dir():
            for p in self.root.rglob("*"):
                try:
                    fp = p.read_text()
                    files_walked += 1
                    for i, fp_line in enumerate(fp.split("\n")):
                        if search_string in fp_line:
                            matches.append((str(p), i + 1, fp_line[:max_line_length]))
                except:
                    ...

            if files_walked == 0:
                return "Failed to walk or read any files. Nothing searched. Try giving a specific file to grep."
            if len(matches) == 0:
                return f"Failed to find any matches for {search_string}. Searched {files_walked} files. Try a shorter search pattern."

            return "\n".join(f"{_filepath} at line {_line}: {_text}" for (_filepath, _line, _text) in matches[:max_matches])
        elif file_path_as_path.is_file():
            fp = file_path_as_path.read_text()
            for i, fp_line in enumerate(fp.split("\n")):
                if search_string in fp_line:
                    matches.append((str(file_path_as_path), i + 1, fp_line[:max_line_length]))

            output = "\n".join(f"line {_line}: {_text}" for (_filepath, _line, _text) in matches[:max_matches])
            return f"Found {len(matches)} matches for {search_string} in file:\n\n{output}"

    def list_files(self):
        """
        List files in the current working directory, and the cwd.
        """
        cwd = self.root.cwd()
        files = [f for f in os.listdir(cwd) if os.path.isfile(os.path.join(cwd, f))]

        return f"CWD: {cwd}; contains {files}"

    @property
    def tool_list(self) -> list[Tool]:
        return [
            {
                "tool_name": "search_files",
                "description": "Grep for a piece of text in given files. Can provide a folder as file_path, which walks all files recursively for the string, otherwise searches the file provided.",
                "parameters": {"search_string": "str", "file_path": "str, folder to walk or file to search for search_string"}
            },
            {
                "tool_name": "edit_file",
                "description": "Edit part of a file by replacing a string with new content. Creates the file if it does not exist. If old content to replace is not provided, new content is appended to the end.",
                "parameters": {"filepath": f"str, relative to root at {self.root}", "new_content": "str, the text to add into the file", "old_content": "str, optional, the text to replace with new_content. If not provided, new_content is appended."}
            },
            {
                "tool_name": "read_file",
                "description": "Read the content of the given filepath.",
                "parameters": {"filepath": f"str, relative to root at {self.root}"}
            },
            {
                "tool_name": "list_files",
                "description": f"List files in root at {self.root}, and the cwd itself.",
                "parameters": {}
            },
        ]

    @property
    def tool_mapping(self) -> dict[str, Callable]:
        return {
            "search_files": self.grep_text,
            "list_files": self.list_files,
            "edit_file": self.edit_file,
            "read_file": self.read_file,
        }
