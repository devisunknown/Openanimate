from __future__ import annotations

import json
from pathlib import Path

import pytest

from openanimate import projects
from openanimate.models import Project


def test_create_project_writes_folder_and_file(isolated_home: Path) -> None:
    project = projects.create_project(title="Moon Garden", style="watercolor storybook", spending_limit_usd=7.5)

    directory = isolated_home / project.id
    assert project.id.startswith("moon-garden-")
    assert project.aspect_ratio == "9:16"
    assert project.spending_limit_usd == 7.5
    assert (directory / "project.json").is_file()
    for name in ("characters", "shots", "audio", "exports"):
        assert (directory / name).is_dir()

    saved = json.loads((directory / "project.json").read_text(encoding="utf-8"))
    assert saved["title"] == "Moon Garden"
    assert saved["style"] == "watercolor storybook"


def test_get_and_list_projects(isolated_home: Path) -> None:
    first = projects.create_project(title="First", style="noir")
    second = projects.create_project(title="Second", style="clay")

    loaded = projects.get_project(first.id)
    assert isinstance(loaded, Project)
    assert loaded.title == "First"

    listed = projects.list_projects()
    assert {item.id for item in listed} == {first.id, second.id}


def test_duplicate_titles_get_unique_ids() -> None:
    first = projects.create_project(title="Same", style="flat")
    second = projects.create_project(title="Same", style="flat")
    assert first.id != second.id


def test_list_projects_empty_when_home_missing(isolated_home: Path) -> None:
    assert projects.list_projects() == []


@pytest.mark.parametrize("bad_id", ["../etc", "a/b", "", "UPPER", "with space", "x" * 80])
def test_bad_project_ids_are_refused(bad_id: str) -> None:
    with pytest.raises(projects.InvalidProjectInput, match="list_projects"):
        projects.get_project(bad_id)


def test_missing_project_error_says_what_to_do() -> None:
    with pytest.raises(projects.ProjectNotFound, match="list_projects"):
        projects.get_project("does-not-exist")


def test_resolve_inside_blocks_escape(isolated_home: Path) -> None:
    project = projects.create_project(title="Safe", style="ink")
    inside = projects.resolve_inside(project.id, "shots/first.png")
    assert inside == (isolated_home / project.id / "shots" / "first.png").resolve()
    with pytest.raises(projects.InvalidProjectInput):
        projects.resolve_inside(project.id, "../other/project.json")


@pytest.mark.parametrize(
    "kwargs",
    [
        {"title": "  ", "style": "ink"},
        {"title": "x" * 121, "style": "ink"},
        {"title": "Ok", "style": " "},
        {"title": "Ok", "style": "ink", "spending_limit_usd": 0},
        {"title": "Ok", "style": "ink", "spending_limit_usd": -1},
        {"title": "Ok", "style": "ink", "aspect_ratio": "2:1"},
    ],
)
def test_invalid_inputs_are_refused(kwargs: dict, isolated_home: Path) -> None:
    with pytest.raises(projects.InvalidProjectInput):
        projects.create_project(**kwargs)
    if isolated_home.exists():
        assert list(isolated_home.iterdir()) == []
