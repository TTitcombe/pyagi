"""A contact book the agent builds up from conversations: who people are, dates worth remembering, facts and past interactions.

One JSON file per person in `people_folder`, so an update rewrites one small file and a contact can be read or fixed by hand.
"""
import datetime
import json
import logging
import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, NotRequired, TypedDict

from pyagi.tools.base import Toolset
from pyagi.types import Tool

log = logging.getLogger(__name__)

VERSION = 1
RECENT_INTERACTIONS = 10  # fetch_contact shows this many; older ones are counted, not shown
MAX_LIST = 500
ID_PATTERN = re.compile(r"[0-9a-f]{8}")  # also stops an id being used as a path, e.g. "../x"


class Fact(TypedDict):
    id: str
    text: str
    learned: str  # YYYY-MM-DD


class Interaction(TypedDict):
    date: str  # YYYY-MM-DD
    summary: str


class Contact(TypedDict):
    version: int
    id: str
    name: str
    aliases: list[str]
    relation: str | None
    closeness: int | None
    email: str | None
    phone: str | None
    address: str | None
    dates: dict[str, str]  # label -> YYYY-MM-DD or --MM-DD, e.g. {"birthday": "--03-14"}
    facts: list[Fact]
    interactions: list[Interaction]
    created: str
    updated: str
    earlier_interactions_not_shown: NotRequired[int]  # only in what fetch_contact returns


# --- fields ---
# Plain fields the agent sets through `fields`. Adding one here adds it to the tool descriptions, validation and
# records; old records get the default when read. Also add it to Contact for the type checker.

def _text(value: Any) -> str | None:
    return None if isinstance(value, str) and value.strip() else "must be non-empty text"


def _text_list(value: Any) -> str | None:
    ok = isinstance(value, list) and all(isinstance(v, str) and v.strip() for v in value)
    return None if ok else "must be a list of non-empty text"


def _closeness(value: Any) -> str | None:
    ok = isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= 5
    return None if ok else "must be a whole number from 1 to 5"


@dataclass(frozen=True)
class Field:
    description: str
    check: Callable[[Any], str | None]  # an error message, or None if the value is fine
    default: Callable[[], Any] = lambda: None


FIELDS: dict[str, Field] = {
    "name": Field("str; full name", _text),
    "aliases": Field("list[str]; other names the user uses for them, e.g. 'Mum' or 'Mark from work'", _text_list, list),
    "relation": Field("str; how they relate to the user, e.g. 'sister' or 'manager at Acme'", _text),
    "closeness": Field("int 1-5; how close the user is to them, whatever the relation (5 = closest)", _closeness),
    "email": Field("str", _text),
    "phone": Field("str", _text),
    "address": Field("str; postal address", _text),
}


def check_date(value: Any) -> str | None:
    """YYYY-MM-DD, or --MM-DD when the year isn't known (both ISO 8601)."""
    if isinstance(value, str):
        try:
            if value.startswith("--"):
                datetime.date.fromisoformat("2000" + value[1:])  # a leap year, so --02-29 is allowed
            else:
                datetime.date.fromisoformat(value)
            return None
        except ValueError:
            pass
    return "must be YYYY-MM-DD, or --MM-DD if the year isn't known"


def blank(id: str, name: str) -> Contact:
    now = datetime.datetime.now().isoformat(timespec="seconds")
    contact: dict[str, Any] = {"version": VERSION, "id": id}
    contact |= {key: field.default() for key, field in FIELDS.items()}
    contact |= {"name": name, "dates": {}, "facts": [], "interactions": [], "created": now, "updated": now}
    return contact  # type: ignore[return-value]


def normalise(data: dict[str, Any]) -> Contact:
    """Fill in anything an older record is missing. Keys we don't know are kept, so hand edits aren't lost."""
    return {**blank(data["id"], data["name"]), **data}  # type: ignore[typeddict-item]


def summary(contact: Contact) -> dict[str, Any]:
    return {k: contact[k] for k in ("id", "name", "aliases", "relation")}


def today() -> str:
    return datetime.date.today().isoformat()


class PeopleKnowledgeBase(Toolset):
    def __init__(self, people_folder: Path | str, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.people_folder = Path(people_folder)
        if self.people_folder.is_file():
            raise ValueError(f"{self.people_folder} is a file, not a folder")

    @property
    def name(self) -> str:
        return "people"

    # --- storage ---

    def _path(self, id: str) -> Path | None:
        return self.people_folder / f"{id}.json" if ID_PATTERN.fullmatch(id) else None

    def _load(self, id: str) -> Contact | None:
        path = self._path(id)
        if path is None or not path.exists():
            return None
        return normalise(json.loads(path.read_text()))

    def _all(self) -> list[Contact]:
        if not self.people_folder.is_dir():
            return []
        contacts = []
        for path in self.people_folder.glob("*.json"):
            try:
                contacts.append(normalise(json.loads(path.read_text())))
            except (OSError, json.JSONDecodeError, KeyError):
                log.warning("Skipping unreadable contact %s", path)
        return sorted(contacts, key=lambda c: c["name"].lower())

    def _save(self, contact: Contact) -> None:
        path = self._path(contact["id"])
        assert path is not None
        self.people_folder.mkdir(parents=True, exist_ok=True)
        # Write then rename so a crash can't leave a half-written file.
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(contact, indent=2) + "\n")
        tmp.replace(path)

    def _named(self, name: str) -> list[Contact]:
        """Contacts whose name or an alias is exactly `name`, ignoring case."""
        name = name.strip().lower()
        return [c for c in self._all() if name in (n.lower() for n in [c["name"], *c["aliases"]])]

    # --- tools ---

    def list_contacts(self, search: str | None = None, limit: int = 50) -> dict[str, Any] | str:
        contacts = self._all()
        if not contacts:
            return "The contact book is empty."
        if search:
            needle = search.strip().lower()
            contacts = [c for c in contacts if any(needle in n.lower() for n in [c["name"], *c["aliases"]])]
            if not contacts:
                return f"No contact's name or alias contains {search!r}. Try part of a name, or list without a search."
        limit = max(1, min(limit, MAX_LIST))
        return {"contacts": [summary(c) for c in contacts[:limit]], "total_matches": len(contacts)}

    def fetch_contact(self, id_or_name: str) -> Contact | str:
        contact = self._load(id_or_name)
        if contact is None:
            matches = self._named(id_or_name)
            if len(matches) > 1:
                return f"Several contacts are called {id_or_name!r}; fetch one by id: {json.dumps([summary(c) for c in matches])}"
            if not matches:
                return f"No contact has the id or name {id_or_name!r}. Search with list_contacts, using part of the name."
            contact = matches[0]
        shown: Contact = {**contact, "interactions": contact["interactions"][-RECENT_INTERACTIONS:]}
        hidden = len(contact["interactions"]) - RECENT_INTERACTIONS
        if hidden > 0:
            shown["earlier_interactions_not_shown"] = hidden
        return shown

    def create_contact(
        self,
        name: str,
        fields: dict[str, Any] | None = None,
        dates: dict[str, str] | None = None,
        facts: list[str] | None = None,
        distinct_from_existing: bool = False,
    ) -> str:
        fields = fields or {}
        errors = [f"name {e}" for e in [_text(name)] if e]
        if "name" in fields:
            errors.append("pass the name as `name`, not in `fields`")
        errors += self._check(fields, dates or {}, facts or [], [], None)
        if errors:
            return "Nothing saved: " + "; ".join(errors)

        existing = self._named(name) + [c for a in fields.get("aliases") or [] for c in self._named(a)]
        if existing and not distinct_from_existing:
            found = json.dumps([summary(c) for c in {c["id"]: c for c in existing}.values()])
            return (f"Nothing saved: these contacts already have that name or alias: {found}. If one is the same person, "
                    "update them instead. If not, call create_contact again with distinct_from_existing true and an "
                    "alias that tells them apart, e.g. 'Mark from work'.")

        id = uuid.uuid4().hex[:8]
        while self._load(id) is not None:
            id = uuid.uuid4().hex[:8]
        contact = blank(id, name.strip())
        self._apply(contact, fields, dates or {}, facts or [], [], None)
        self._save(contact)
        return f"Created contact {contact['name']} with id {id}."

    def update_contact(
        self,
        id: str,
        fields: dict[str, Any] | None = None,
        dates: dict[str, str | None] | None = None,
        add_facts: list[str] | None = None,
        remove_facts: list[str] | None = None,
        log_interaction: str | None = None,
    ) -> str:
        contact = self._load(id)
        if contact is None:
            return f"No contact has the id {id!r}. Find their id with list_contacts."
        fields, dates, add_facts, remove_facts = fields or {}, dates or {}, add_facts or [], remove_facts or []
        if not (fields or dates or add_facts or remove_facts or log_interaction):
            return "Nothing to update: pass at least one change."

        errors = self._check(fields, dates, add_facts, remove_facts, log_interaction, contact)
        if errors:  # checked first, so a bad change saves none of the others
            return "Nothing saved: " + "; ".join(errors)
        self._apply(contact, fields, dates, add_facts, remove_facts, log_interaction)
        contact["updated"] = datetime.datetime.now().isoformat(timespec="seconds")
        self._save(contact)
        return f"Updated contact {contact['name']}."

    def delete_contact(self, id: str) -> str:
        contact = self._load(id)
        if contact is None:
            return f"No contact has the id {id!r}."
        path = self._path(id)
        assert path is not None
        path.unlink()
        return f"Deleted contact {contact['name']}."

    # --- changes ---

    def _check(self, fields: dict[str, Any], dates: dict[str, Any], add_facts: list[Any], remove_facts: list[Any],
               log_interaction: Any, contact: Contact | None = None) -> list[str]:
        errors = []
        for key, value in fields.items():
            if key not in FIELDS:
                errors.append(f"unknown field {key!r} (fields are {', '.join(FIELDS)}; anything else goes in facts)")
            elif value is None:
                if key == "name":
                    errors.append("name can't be removed")
            elif error := FIELDS[key].check(value):
                errors.append(f"{key} {error}")
        for label, value in dates.items():
            if not label.strip():
                errors.append("date labels can't be empty")
            elif value is not None and (error := check_date(value)):
                errors.append(f"date {label!r} {error}")
        if any(_text(f) for f in add_facts):
            errors.append("facts must be non-empty text")
        known = {f["id"] for f in contact["facts"]} if contact else set()
        errors += [f"no fact has the id {f!r}" for f in remove_facts if f not in known]
        if log_interaction is not None and _text(log_interaction):
            errors.append("log_interaction must be non-empty text")
        return errors

    def _apply(self, contact: Contact, fields: dict[str, Any], dates: dict[str, Any], add_facts: list[str],
               remove_facts: list[str], log_interaction: str | None) -> None:
        for key, value in fields.items():
            contact[key] = FIELDS[key].default() if value is None else value  # type: ignore[literal-required]
        for label, value in dates.items():
            if value is None:
                contact["dates"].pop(label.strip(), None)
            else:
                contact["dates"][label.strip()] = value
        contact["facts"] = [f for f in contact["facts"] if f["id"] not in remove_facts]
        contact["facts"] += [{"id": uuid.uuid4().hex[:6], "text": f.strip(), "learned": today()} for f in add_facts]
        if log_interaction:
            contact["interactions"].append({"date": today(), "summary": log_interaction.strip()})

    # --- what the model sees ---

    @property
    def tool_list(self) -> list[Tool]:
        fields = ("dict, optional; any of: " + "; ".join(f"{k} ({f.description})" for k, f in FIELDS.items() if k != "name")
                  + ". Anything else worth knowing goes in facts.")
        dates = ('dict[str, str], optional; dates worth remembering, by label, e.g. {"birthday": "--03-14", '
                 '"wedding anniversary": "2019-06-01"}. YYYY-MM-DD, or --MM-DD if the year isn\'t known.')
        return [
            {
                "tool_name": "list_contacts",
                "description": "Find people in the user's contact book by part of their name or an alias. Returns ids, "
                               "names, aliases and relations. Check here before creating a contact.",
                "parameters": {
                    "search": "str, optional; part of a name or alias, ignoring case. Omit to list everyone",
                    "limit": f"int, optional; most contacts to return; default 50; max {MAX_LIST}",
                },
            },
            {
                "tool_name": "fetch_contact",
                "description": "Everything known about one person: details, dates, facts (each with an id) and "
                               f"their {RECENT_INTERACTIONS} most recent interactions. Look someone up before acting "
                               "for the user on their behalf, e.g. writing to them or choosing a gift.",
                "parameters": {"id_or_name": "str; their id, or their exact name or alias"},
            },
            {
                "tool_name": "create_contact",
                "description": "Add someone the user mentions who is likely to come up again. Search with list_contacts "
                               "first, so the same person isn't added twice.",
                "parameters": {
                    "name": "str; their full name, as best known",
                    "fields": fields,
                    "dates": dates,
                    "facts": "list[str], optional; things worth remembering about them, one per item, e.g. "
                             "'Allergic to nuts' or 'Supports Arsenal'",
                    "distinct_from_existing": "bool, optional; true to add someone who shares a name or alias with "
                                              "an existing contact but is a different person",
                },
            },
            {
                "tool_name": "update_contact",
                "description": "Change what's known about someone as you learn it. Only the changes you pass are made.",
                "parameters": {
                    "id": "str; their id, from list_contacts or fetch_contact",
                    "fields": fields.replace("dict, optional;", "dict, optional; fields to set, null to clear;")
                              + " To change name pass it here too.",
                    "dates": dates.replace("dict[str, str], optional;", "dict[str, str | null], optional; set or "
                                           "replace by label, null to remove;"),
                    "add_facts": "list[str], optional; new things worth remembering, one per item",
                    "remove_facts": "list[str], optional; ids of facts that are wrong or out of date. To correct a "
                                    "fact, remove it and add the new version",
                    "log_interaction": "str, optional; a short summary of something the user did with or for them "
                                       "today, e.g. 'Sent birthday flowers' or 'Caught up over lunch; she starts a "
                                       "new job in May'",
                },
            },
            {
                "tool_name": "delete_contact",
                "description": "Remove a contact entirely, e.g. a duplicate. Only when the user asks, or after "
                               "copying anything useful onto the contact that's being kept.",
                "parameters": {"id": "str"},
            },
        ]

    @property
    def tool_mapping(self) -> dict[str, Callable]:
        return {
            "list_contacts": self.list_contacts,
            "fetch_contact": self.fetch_contact,
            "create_contact": self.create_contact,
            "update_contact": self.update_contact,
            "delete_contact": self.delete_contact,
        }
