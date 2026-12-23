from __future__ import annotations

from pathlib import Path

import pytest
from fastmcp.exceptions import ToolError

from openanimate import projects


async def _new_project(client, limit: float = 10.0) -> str:
    result = await client.call_tool(
        "create_project",
        {"title": "Storyboard Test", "style": "clay stop motion", "spending_limit_usd": limit},
    )
    return result.structured_content["id"]


def _shot(
    shot_id: str,
    order: int,
    prompt: str = "A paper boat sails on a puddle",
    duration: int = 5,
    character_ids: list[str] | None = None,
) -> dict:
    return {
        "id": shot_id,
        "order": order,
        "prompt": prompt,
        "duration_seconds": duration,
        "character_ids": character_ids or [],
    }


async def test_save_storyboard_validates_and_sorts_shots(mcp_client) -> None:
    project_id = await _new_project(mcp_client)
    result = await mcp_client.call_tool(
        "save_storyboard",
        {
            "project_id": project_id,
            "shots": [
                _shot("shot-02", 2, "The boat reaches a stone", 10),
                _shot("shot-01", 1, "A paper boat sails on a puddle", 5),
            ],
        },
    )
    data = result.structured_content
    assert [shot["id"] for shot in data["shots"]] == ["shot-01", "shot-02"]
    assert data["total_duration_seconds"] == 15.0
    assert data["estimated_cost_usd"] == 1.35
    saved = projects.load_shots(project_id)
    assert [shot.id for shot in saved] == ["shot-01", "shot-02"]
    assert saved[0].status == "planned"
    assert (projects.project_dir(project_id) / "storyboard.json").is_file()


async def test_save_storyboard_preserves_media_when_shot_is_unchanged(mcp_client) -> None:
    project_id = await _new_project(mcp_client)
    await mcp_client.call_tool("save_storyboard", {"project_id": project_id, "shots": [_shot("shot-01", 1)]})
    await mcp_client.call_tool(
        "generate_keyframe",
        {"project_id": project_id, "shot_id": "shot-01", "prompt": "A paper boat sails on a puddle"},
    )
    animation = await mcp_client.call_tool("animate_shot", {"project_id": project_id, "shot_id": "shot-01"})
    await mcp_client.call_tool("get_job", {"job_id": animation.structured_content["job"]["id"]})

    kept = await mcp_client.call_tool(
        "save_storyboard",
        {
            "project_id": project_id,
            "shots": [
                _shot("shot-01", 2),
                _shot("shot-02", 1, "A frog watches from a lily pad"),
            ],
        },
    )
    kept_shots = {shot["id"]: shot for shot in kept.structured_content["shots"]}
    assert kept_shots["shot-01"]["status"] == "animated"
    assert kept_shots["shot-01"]["first_frame"] == "shots/shot-01_keyframe.png"
    assert kept_shots["shot-01"]["clip"] == "shots/shot-01_clip.mp4"
    assert kept_shots["shot-01"]["order"] == 2
    assert Path(projects.resolve_inside(project_id, kept_shots["shot-01"]["clip"])).is_file()

    changed = await mcp_client.call_tool(
        "save_storyboard",
        {
            "project_id": project_id,
            "shots": [
                _shot("shot-01", 1, "A paper boat sails on a wide river"),
                _shot("shot-02", 2, "A frog watches from a lily pad"),
            ],
        },
    )
    changed_shots = {shot["id"]: shot for shot in changed.structured_content["shots"]}
    assert changed_shots["shot-01"]["status"] == "planned"
    assert changed_shots["shot-01"]["first_frame"] is None
    assert changed_shots["shot-01"]["clip"] is None


async def test_save_storyboard_rejects_bad_input(mcp_client) -> None:
    project_id = await _new_project(mcp_client)

    with pytest.raises(ToolError, match="at least one shot"):
        await mcp_client.call_tool("save_storyboard", {"project_id": project_id, "shots": []})

    with pytest.raises(ToolError, match="Duplicate shot id"):
        await mcp_client.call_tool(
            "save_storyboard",
            {"project_id": project_id, "shots": [_shot("shot-01", 1), _shot("shot-01", 2)]},
        )

    with pytest.raises(ToolError, match="Duplicate order"):
        await mcp_client.call_tool(
            "save_storyboard",
            {"project_id": project_id, "shots": [_shot("shot-01", 1), _shot("shot-02", 1)]},
        )

    with pytest.raises(ToolError, match="create_character"):
        await mcp_client.call_tool(
            "save_storyboard",
            {
                "project_id": project_id,
                "shots": [_shot("shot-01", 1, character_ids=["mira"])],
            },
        )

    with pytest.raises(ToolError, match="5 or 10"):
        await mcp_client.call_tool(
            "save_storyboard",
            {"project_id": project_id, "shots": [_shot("shot-01", 1, duration=7)]},
        )

    with pytest.raises(ToolError, match="Prompt must not be empty"):
        await mcp_client.call_tool(
            "save_storyboard",
            {"project_id": project_id, "shots": [_shot("shot-01", 1, prompt="   ")]},
        )

    with pytest.raises(ToolError, match="Invalid shot id"):
        await mcp_client.call_tool(
            "save_storyboard",
            {"project_id": project_id, "shots": [_shot("Shot 01", 1)]},
        )

    with pytest.raises(ToolError):
        await mcp_client.call_tool(
            "save_storyboard",
            {"project_id": project_id, "shots": [_shot("shot-01", 0)]},
        )

    assert projects.load_shots(project_id) == []


async def test_save_storyboard_with_known_character(mcp_client) -> None:
    project_id = await _new_project(mcp_client)
    created = await mcp_client.call_tool(
        "create_character",
        {
            "project_id": project_id,
            "name": "Mira",
            "description": "A young fox explorer with a green scarf",
        },
    )
    character_id = created.structured_content["character"]["id"]
    result = await mcp_client.call_tool(
        "save_storyboard",
        {"project_id": project_id, "shots": [_shot("shot-01", 1, character_ids=[character_id])]},
    )
    assert result.structured_content["shots"][0]["character_ids"] == [character_id]
    assert result.structured_content["estimated_cost_usd"] == 0.5
