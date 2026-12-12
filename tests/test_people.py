import inspect
import json

import pytest

from pyagi.tools.people import RECENT_INTERACTIONS, PeopleKnowledgeBase


@pytest.fixture
def people(tmp_path):
    return PeopleKnowledgeBase(tmp_path / "people")


def create(people, name, **kwargs) -> str:
    result = people.create_contact(name, **kwargs)
    assert result.startswith("Created"), result
    return result.rsplit(" ", 1)[1].rstrip(".")


def test_tool_descriptions_list_exactly_the_function_parameters(people):
    for tool in people.tool_list:
        fn = people.tool_mapping[tool["tool_name"]]
        assert set(tool["parameters"]) == set(inspect.signature(fn).parameters), tool["tool_name"]


def test_empty_book(people):
    assert people.list_contacts() == "The contact book is empty."
    assert "No contact" in people.fetch_contact("Sam")


def test_create_list_and_fetch(people):
    id = create(people, "Sarah Jones", fields={"relation": "sister", "aliases": ["Sis"], "closeness": 5},
                dates={"birthday": "--03-14"}, facts=["Allergic to nuts"])
    create(people, "Mark Smith")

    listed = people.list_contacts()
    assert [c["name"] for c in listed["contacts"]] == ["Mark Smith", "Sarah Jones"]
    assert people.list_contacts(search="sis")["contacts"][0]["id"] == id   # aliases are searched, ignoring case
    assert people.list_contacts(limit=1)["total_matches"] == 2

    for key in [id, "sarah jones", "Sis"]:
        contact = people.fetch_contact(key)
        assert contact["relation"] == "sister" and contact["dates"] == {"birthday": "--03-14"}
        assert [f["text"] for f in contact["facts"]] == ["Allergic to nuts"]


def test_one_file_per_person(people, tmp_path):
    id = create(people, "Sarah Jones")
    data = json.loads((tmp_path / "people" / f"{id}.json").read_text())
    assert data["name"] == "Sarah Jones" and data["version"] == 1


def test_same_name_needs_confirming(people):
    first = create(people, "Mark Smith")
    result = people.create_contact("mark smith")
    assert result.startswith("Nothing saved") and first in result
    create(people, "Mark Smith", fields={"aliases": ["Mark from work"]}, distinct_from_existing=True)

    result = people.fetch_contact("Mark Smith")
    assert isinstance(result, str) and "Several" in result
    assert people.fetch_contact("Mark from work")["name"] == "Mark Smith"


def test_update_sets_clears_and_replaces(people):
    id = create(people, "Sarah", fields={"relation": "sister", "email": "s@example.com"}, dates={"birthday": "--03-14"})
    assert people.update_contact(id, fields={"name": "Sarah Jones", "email": None, "closeness": 4},
                                 dates={"birthday": "1990-03-14", "anniversary": "2019-06-01"}).startswith("Updated")
    contact = people.fetch_contact(id)
    assert (contact["name"], contact["email"], contact["closeness"], contact["relation"]) == ("Sarah Jones", None, 4, "sister")
    assert contact["dates"] == {"birthday": "1990-03-14", "anniversary": "2019-06-01"}

    people.update_contact(id, dates={"anniversary": None})
    assert people.fetch_contact(id)["dates"] == {"birthday": "1990-03-14"}


def test_facts_are_added_and_corrected_by_id(people):
    id = create(people, "Sarah", facts=["Lives in Leeds"])
    [old] = people.fetch_contact(id)["facts"]
    people.update_contact(id, add_facts=["Lives in York"], remove_facts=[old["id"]])
    assert [f["text"] for f in people.fetch_contact(id)["facts"]] == ["Lives in York"]


def test_bad_changes_save_nothing(people):
    id = create(people, "Sarah", fields={"relation": "sister"})
    for change in [
        {"fields": {"relation": "friend", "closeness": 9}},
        {"fields": {"relation": "friend", "favourite_colour": "red"}},
        {"fields": {"name": None}},
        {"dates": {"birthday": "14th March"}},
        {"remove_facts": ["nope"]},
    ]:
        assert people.update_contact(id, **change).startswith("Nothing saved"), change
    assert people.fetch_contact(id)["relation"] == "sister"
    assert people.update_contact(id) .startswith("Nothing to update")
    assert people.create_contact("Bob", fields={"closeness": "high"}).startswith("Nothing saved")
    assert people.list_contacts(search="bob").startswith("No contact")


def test_only_recent_interactions_are_shown(people):
    id = create(people, "Sarah")
    for i in range(RECENT_INTERACTIONS + 3):
        people.update_contact(id, log_interaction=f"call {i}")
    contact = people.fetch_contact(id)
    assert len(contact["interactions"]) == RECENT_INTERACTIONS
    assert contact["interactions"][-1]["summary"] == f"call {RECENT_INTERACTIONS + 2}"
    assert contact["earlier_interactions_not_shown"] == 3


def test_old_records_get_new_fields_and_keep_unknown_ones(people, tmp_path):
    folder = tmp_path / "people"
    folder.mkdir()
    (folder / "0123abcd.json").write_text(json.dumps({"id": "0123abcd", "name": "Old Friend", "pet": "Rex"}))
    contact = people.fetch_contact("0123abcd")
    assert contact["aliases"] == [] and contact["phone"] is None and contact["pet"] == "Rex"
    people.update_contact("0123abcd", fields={"phone": "0123"})
    assert json.loads((folder / "0123abcd.json").read_text())["pet"] == "Rex"


def test_ids_cant_reach_outside_the_folder(people, tmp_path):
    (tmp_path / "secret.json").write_text(json.dumps({"id": "x", "name": "x"}))
    assert isinstance(people.fetch_contact("../secret"), str)
    assert people.delete_contact("../secret").startswith("No contact")
    assert (tmp_path / "secret.json").exists()


def test_delete(people):
    id = create(people, "Sarah")
    assert people.delete_contact(id) == "Deleted contact Sarah."
    assert people.list_contacts() == "The contact book is empty."


def test_folder_that_is_a_file_is_rejected(tmp_path):
    (tmp_path / "people").write_text("")
    with pytest.raises(ValueError):
        PeopleKnowledgeBase(tmp_path / "people")
