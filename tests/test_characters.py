from __future__ import annotations

from pathlib import Path

import pytest
from fastmcp.exceptions import ToolError

from openanimate import jobs, projects, providers

DESCRIPTION = "A young fox explorer with amber eyes and a green scarf"


async def _new_project(client, limit: float = 10.0) -> str:
    result = await client.call_tool(
        "create_project",
        {"title": "Character Test", "style": "watercolor storybook", "spending_limit_usd": limit},
    )
    return result.structured_content["id"]


async def test_create_character_generates_and_dedupes(mcp_client) -> None:
    project_id = await _new_project(mcp_client)
    result = await mcp_client.call_tool(
        "create_character",
        {"project_id": project_id, "name": "Mira", "description": DESCRIPTION},
    )
    data = result.structured_content
    assert data["character"]["id"] == "mira"
    assert data["character"]["name"] == "Mira"
    assert data["character"]["reference_images"] == ["characters/mira_ref_1.png"]
    assert data["deduplicated"] is False
    assert data["cost_usd"] == 0.15
    assert data["job"]["status"] == "completed"
    assert data["image_paths"] == [str(projects.project_dir(project_id) / "characters" / "mira_ref_1.png")]
    assert Path(data["image_paths"][0]).read_bytes().startswith(b"\x89PNG")
    assert any(getattr(block, "type", None) == "image" for block in result.content)
    assert any("save_storyboard" in getattr(block, "text", "") for block in result.content)
    character = projects.get_character(project_id, "mira")
    assert character is not None
    assert character.reference_images == ["characters/mira_ref_1.png"]
    assert (projects.project_dir(project_id) / "characters" / "mira.json").is_file()
    assert jobs.budget_state(project_id) == (0.15, 0.0)

    repeated = await mcp_client.call_tool(
        "create_character",
        {"project_id": project_id, "name": "Mira", "description": DESCRIPTION},
    )
    repeated_data = repeated.structured_content
    assert repeated_data["deduplicated"] is True
    assert repeated_data["cost_usd"] == 0.0
    assert repeated_data["character"]["id"] == "mira"
    assert repeated_data["job"]["id"] == data["job"]["id"]
    assert len(providers.get_provider().requests) == 1
    assert jobs.budget_state(project_id) == (0.15, 0.0)

    regenerated = await mcp_client.call_tool(
        "create_character",
        {"project_id": project_id, "name": "Mira", "description": DESCRIPTION, "regenerate": True},
    )
    regenerated_data = regenerated.structured_content
    assert regenerated_data["deduplicated"] is False
    assert regenerated_data["job"]["id"] != data["job"]["id"]
    assert regenerated_data["cost_usd"] == 0.15
    assert jobs.budget_state(project_id) == (0.3, 0.0)


async def test_create_character_multiple_references_and_auto_ids(mcp_client) -> None:
    project_id = await _new_project(mcp_client)
    result = await mcp_client.call_tool(
        "create_character",
        {
            "project_id": project_id,
            "name": "Mira",
            "description": DESCRIPTION,
            "num_references": 2,
        },
    )
    data = result.structured_content
    assert data["character"]["reference_images"] == [
        "characters/mira_ref_1.png",
        "characters/mira_ref_2.png",
    ]
    assert len(data["image_paths"]) == 2
    for path in data["image_paths"]:
        assert Path(path).is_file()
        assert Path(path).read_bytes().startswith(b"\x89PNG")
    assert data["cost_usd"] == 0.3
    assert data["job"]["status"] == "completed"
    requests = list(providers.get_provider().requests.values())
    assert requests[0]["arguments"]["num_images"] == 2
    assert "amber eyes and a green scarf" in requests[0]["arguments"]["prompt"]
    assert "Visual style: watercolor storybook." in requests[0]["arguments"]["prompt"]
    assert jobs.budget_state(project_id) == (0.3, 0.0)

    second = await mcp_client.call_tool(
        "create_character",
        {
            "project_id": project_id,
            "name": "Mira",
            "description": "An older fox with a blue coat",
        },
    )
    assert second.structured_content["character"]["id"] == "mira-2"

    explicit = await mcp_client.call_tool(
        "create_character",
        {
            "project_id": project_id,
            "name": "Mira",
            "description": "The same fox again",
            "character_id": "mira",
        },
    )
    assert explicit.structured_content["character"]["id"] == "mira"
    assert projects.get_character(project_id, "mira").reference_images == ["characters/mira_ref_1.png"]
    assert jobs.budget_state(project_id) == (0.6, 0.0)


async def test_create_character_budget_refusal(mcp_client) -> None:
    project_id = await _new_project(mcp_client, limit=0.1)
    with pytest.raises(ToolError, match="Budget refused") as error:
        await mcp_client.call_tool(
            "create_character",
            {"project_id": project_id, "name": "Mira", "description": DESCRIPTION},
        )
    assert "Nothing was submitted" in str(error.value)
    assert projects.list_characters(project_id) == []
    assert len(providers.get_provider().requests) == 0
    assert jobs.budget_state(project_id) == (0.0, 0.0)


async def test_create_character_validation(mcp_client) -> None:
    project_id = await _new_project(mcp_client)
    with pytest.raises(ToolError, match="Name must not be empty"):
        await mcp_client.call_tool(
            "create_character",
            {"project_id": project_id, "name": "  ", "description": DESCRIPTION},
        )
    with pytest.raises(ToolError, match="Description must not be empty"):
        await mcp_client.call_tool(
            "create_character",
            {"project_id": project_id, "name": "Mira", "description": " "},
        )
    with pytest.raises(ToolError, match="num_references"):
        await mcp_client.call_tool(
            "create_character",
            {"project_id": project_id, "name": "Mira", "description": DESCRIPTION, "num_references": 5},
        )
    with pytest.raises(ToolError, match="Invalid character id"):
        await mcp_client.call_tool(
            "create_character",
            {
                "project_id": project_id,
                "name": "Mira",
                "description": DESCRIPTION,
                "character_id": "Bad ID",
            },
        )
    with pytest.raises(ToolError, match="list_projects"):
        await mcp_client.call_tool(
            "create_character",
            {"project_id": "missing-project", "name": "Mira", "description": DESCRIPTION},
        )


async def test_character_stays_referenced_across_three_shots(mcp_client) -> None:
    project_id = await _new_project(mcp_client)
    created = await mcp_client.call_tool(
        "create_character",
        {"project_id": project_id, "name": "Mira", "description": DESCRIPTION},
    )
    character_id = created.structured_content["character"]["id"]

    storyboard = await mcp_client.call_tool(
        "save_storyboard",
        {
            "project_id": project_id,
            "shots": [
                {
                    "id": "shot-01",
                    "order": 1,
                    "prompt": "Mira steps into a moonlit garden",
                    "duration_seconds": 5,
                    "character_ids": [character_id],
                },
                {
                    "id": "shot-02",
                    "order": 2,
                    "prompt": "Mira finds a glowing flower",
                    "duration_seconds": 5,
                    "character_ids": [character_id],
                },
                {
                    "id": "shot-03",
                    "order": 3,
                    "prompt": "Mira smiles and holds the flower up",
                    "duration_seconds": 5,
                    "character_ids": [character_id],
                },
            ],
        },
    )
    board = storyboard.structured_content
    assert board["total_duration_seconds"] == 15.0
    assert board["estimated_cost_usd"] == 1.5
    assert [shot["id"] for shot in board["shots"]] == ["shot-01", "shot-02", "shot-03"]

    reference_urls: list[str] = []
    for shot in board["shots"]:
        keyframe = await mcp_client.call_tool(
            "generate_keyframe",
            {
                "project_id": project_id,
                "shot_id": shot["id"],
                "prompt": shot["prompt"],
                "duration_seconds": 5,
                "character_ids": [character_id],
            },
        )
        data = keyframe.structured_content
        assert data["job"]["status"] == "completed"
        assert data["shot"]["character_ids"] == [character_id]
        assert data["shot"]["status"] == "keyframe_ready"
        assert Path(data["image_path"]).is_file()

    requests = list(providers.get_provider().requests.values())
    keyframe_requests = [item for item in requests if item["endpoint"] == "fal-ai/nano-banana-pro/edit"]
    assert len(keyframe_requests) == 3
    for item in keyframe_requests:
        assert len(item["arguments"]["image_urls"]) == 1
        assert item["arguments"]["image_urls"][0].startswith("mock://upload/")
        reference_urls.append(item["arguments"]["image_urls"][0])
    assert len(set(reference_urls)) == 1
    assert reference_urls[0].endswith("/mira_ref_1.png")
    assert jobs.budget_state(project_id) == (0.6, 0.0)

    animated_ids: list[str] = []
    for shot in board["shots"]:
        animation = await mcp_client.call_tool(
            "animate_shot",
            {"project_id": project_id, "shot_id": shot["id"]},
        )
        animated_ids.append(animation.structured_content["job"]["id"])
    assert jobs.budget_state(project_id) == (0.6, 1.05)

    for job_id in animated_ids:
        finished = await mcp_client.call_tool("get_job", {"job_id": job_id})
        data = finished.structured_content
        assert data["status"] == "completed"
        assert Path(data["output_path"]).is_file()

    final_shots = projects.load_shots(project_id)
    assert all(shot.status == "animated" for shot in final_shots)
    assert all(shot.character_ids == [character_id] for shot in final_shots)
    assert jobs.budget_state(project_id) == (1.65, 0.0)
    estimate = (await mcp_client.call_tool("estimate_cost", {"project_id": project_id})).structured_content
    assert estimate["total_usd"] == 1.5
    assert estimate["spent_usd"] == 1.65
    assert estimate["remaining_usd"] == 8.35
