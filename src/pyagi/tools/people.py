from pyagi.types import Tool
import random
import json
from typing import TypedDict, Callable
from pathlib import Path
from pyagi.tools.base import Toolset

class Contact(TypedDict):
    id: str
    name: str
    birthday: str | None # YYYY-MM-DD if known, otherwise general

    relation: str | None
    relationship_status: str | None # intended for strength of relationship, regardless of type of relation.

    facts: dict[str, str]
    previous_interactions: dict[str, str]


class PeopleKnowledgeBase(Toolset):
    def __init__(self, people_folder: Path | str, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.people_folder = Path(people_folder)
        self.contacts_filepath = self.people_folder / "contacts.jsonl"

    @staticmethod
    def id_generation(title: str) -> str:
        base = title.lower()[:4].strip()
        rand_num = str(100 * random.random())[:3]
        return base + "-" + rand_num

    def _create_if_not_exists(self) -> None:
        if self.people_folder.is_file():
            raise Exception(f"{self.name} tool incorrectly configured: {str(self.people_folder)} is a file")

        if not self.people_folder.exists():
            self.people_folder.mkdir()

        if not self.contacts_filepath.exists():
            self.contacts_filepath.touch()

    def _read_contacts(self, limit: int) -> list[Contact]:
        self._create_if_not_exists()
        text = json.loads(self.contacts_filepath.read_text()).split("\n")
        return list(text)[:limit]

    def _find_contact(self, id: str, limit: int) -> tuple[Contact | None, int]:
        contacts = self._read_contacts(limit)

        for _c in contacts:
            if _c["id"] == id or _c["name"] == id:
                return _c, len(contacts)

        return None, len(contacts)

    @property
    def name(self) -> str:
        return "people"

    def list_contacts(self, /, name_search_string: str | None = None, limit: int = 50) -> list[dict[str, str | None]] | str:
        contacts = self._read_contacts(max(limit, 500))

        if len(contacts) == 0:
            return "No contacts found."

        if not name_search_string:
            return [{"name": c["name"], "relation": c["relation"]} for c in contacts]

        search = name_search_string.lower()
        filtered = [{"name": c["name"], "relation": c["relation"]} for c in contacts if search in c["name"].lower()]

        if len(filtered) == 0:
            return f"No contacts found with name search matching {name_search_string}. Try a smaller search term or higher limit."

        return filtered

    def fetch_contact(self, /, name_or_id: str) -> Contact | str:
        c, contacts = self._find_contact(name_or_id, 1_000)

        if contacts == 0:
            return "No contacts exist yet."

        if c is not None:
            return c

        return f"Could not find person {name_or_id} in contacts. Try listing contacts with a smaller search term to find them, or they may not yet exist as a contact."

    def create_contact(
        self, /,
        name: str,
        known_birthday: str | None = None,
        relation: str | None = None,
        relationship_status: str | None = None,
        facts: dict[str, str] | None = None) -> str:
            existing, _ = self._find_contact(name, 1000)
            if existing:
                f"Contact {name} already existing. if it's the same person, try updating instead. Otherwise, create a contact with their name and a unique idenifier, e.g. Mark Smith (work)"

            id = self.id_generation(name)
            contact: Contact = {
                "id": id,
                "name": name,
                "birthday": known_birthday,
                "relation": relation,
                "relationship_status": relationship_status,
                "facts": facts or {},
                "previous_interactions": {},
            }

            with open(self.contacts_filepath, mode="a") as f:
                f.write(json.dumps(contact))

            return f"Created contact {name} with id {id}"

    def update_contact(self, /,
        id: str,
        name: str | None = None,
        known_birthday: str | None = None,
        relation: str | None = None,
        relationship_status: str | None = None,
        new_facts: dict[str, str] | None = None,
        recent_interactions: dict[str, str] | None = None) -> str:
        existing, _ = self._find_contact(id, 1000)
        if not existing:
            return f"Contact with id {id} does not exist. Try searching to find their ID."

        contact: Contact = {
            "id": id,
            "name": name or existing["name"],
            "birthday": known_birthday or existing["birthday"],
            "relation": relation or existing["relation"],
            "relationship_status": relationship_status or existing["relationship_status"],
            "facts": (new_facts or {}) | existing["facts"],
            "previous_interactions": (recent_interactions or {}) | existing["previous_interactions"],
        }

        # TODO: replace

    @property
    def tool_list(self) -> list[Tool]:
        return [
            {
                "tool_name": "list_contacts",
                "description": "Find existing contacts, optionally filtering by name",
                "parameters": {
                    "name_search_string": "str | None, any part of contact's name to filter the search",
                    "limit": "int, optional; number of contacts to search over; default 50; max 500"
                }
            },
            {
                "tool_name": "create_contact",
                "description": "Create a new contact with any number of useful information.",
                "parameters": {
                    "name": "str",
                    "known_birthday": "str, optional; YYYY-MM-DD or rough birthday if known",
                    "relation": "str, optional; Relation to user",
                    "relationship_status": "str, optional; Strength and details of relationship",
                    "new_facts": "list, optional; any new facts about the contact that are worth recording for future interactions",
                }
            },
            {
                "tool_name": "update_contact",
                "description": "Change or append any set of information on an existing contact.",
                "parameters": {
                    "id": "str; ID to find contact to update",
                    "name": "str, optional",
                    "known_birthday": "str, optional; YYYY-MM-DD or rough birthday if known",
                    "relation": "str, optional; Relation to user",
                    "relationship_status": "str, optional; Strength and details of relationship",
                    "new_facts": "list, optional; any new facts about the contact that are worth recording for future interactions",
                    "recent_interactions": "list, optional; key details from interactions in this session that should be saved for future interactions"
                }
            },
            {
                "tool_name": "fetch_contact",
                "description": "Fetch all information for a given contact, found through their ID.",
                "parameters": {
                    "name_or_id": "str"
                }
            },
        ]

    @property
    def tool_mapping(self) -> dict[str, Callable]:
        return {
            "update_contact": self.update_contact,
            "create_contact": self.create_contact,
            "list_contacts": self.list_contacts,
            "fetch_contact": self.fetch_contact,
        }

# create; list; update; find
