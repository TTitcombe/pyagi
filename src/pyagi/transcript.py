import datetime
import json
import logging
import uuid
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, Iterator, Self

from pyagi.context.manager import Entry

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class SessionMeta:
    id: str
    started: str  # ISO 8601
    updated: str # ISO 8601
    name: str | None = None
    model: str | None = None

    @classmethod
    def new(cls, model: str | None = None) -> Self:
        now = datetime.datetime.now()
        # Timestamp first so sorting ids sorts by start time; the suffix stops two sessions in one second colliding.
        started = now.isoformat(timespec="seconds")
        return cls(id=f"{now:%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:4]}", started=started, updated=started, model=model)

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2) + "\n"

    @classmethod
    def from_json(cls, text: str) -> Self:
        data: dict[str, Any] = json.loads(text)

        # healing for sessions saved before updated field.
        if "updated" not in data:
            now = datetime.datetime.now()
            updated_at = now.isoformat(timespec="seconds")
            data["updated"] = updated_at

        return cls(**{k: data.get(k) for k in ("id", "started", "name", "model", "updated")})


class Transcript:
    def __init__(self, root: Path, meta: SessionMeta):
        self.meta = meta
        self.folder = root / meta.id
        self._meta_path = self.folder / "meta.json"
        self._entries_path = self.folder / "entries.jsonl"

    @classmethod
    def new(cls, root: Path, model: str | None = None) -> Self:
        return cls(root, SessionMeta.new(model))

    @classmethod
    def open(cls, root: Path, id: str) -> Self:
        """Raises FileNotFoundError if there's no saved session with this id."""
        return cls(root, SessionMeta.from_json((root / id / "meta.json").read_text()))

    @staticmethod
    def list(root: Path) -> list[SessionMeta]:
        """Saved sessions, newest first."""
        if not root.is_dir():
            return []
        metas = [SessionMeta.from_json(p.read_text()) for p in root.glob("*/meta.json")]
        return sorted(metas, key=lambda m: m.updated, reverse=True)

    @property
    def saved(self) -> bool:
        return self._meta_path.exists()

    def update(self, **changes: Any) -> None:
        """Change metadata, e.g. update(name="Trip planning"). Saved now if the session is, else with the first entry."""
        now = datetime.datetime.now()
        updated_at = now.isoformat(timespec="seconds")

        changes["updated"] = updated_at
        self.meta = replace(self.meta, **changes)
        if self.saved:
            self._write_meta()

    def _write_meta(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        # Write then rename so a crash can't leave a half-written file.
        tmp = self._meta_path.with_suffix(".tmp")
        tmp.write_text(self.meta.to_json())
        tmp.replace(self._meta_path)

    def append(self, entry: Entry) -> None:
        if not self.saved:
            self._write_meta()
        # One line per entry, written immediately: a crash loses at most the entry being written.
        with self._entries_path.open("a") as f:
            f.write(json.dumps(entry) + "\n")

    def entries(self) -> Iterator[Entry]:
        if not self._entries_path.exists():
            return
        with self._entries_path.open() as f:
            for line in f:
                try:
                    yield json.loads(line)
                except json.JSONDecodeError:
                    # Only expected for a last line cut off by a crash.
                    log.warning("Skipping unreadable line in %s", self._entries_path)
