from __future__ import annotations

from pathlib import Path

import pytest
from fastmcp.exceptions import ToolError


def _data(result):
    return result.structured_content


async def test_tools_are_listed_with_schemas(mcp_client) -> None:
    tools = await mcp_client.list_tools()
    by_name = {tool.name: tool for tool in tools}
    assert set(by_name) == {
        "create_project",
        "get_project",
        "list_projects",
        "create_character",
        "import_character_svg",
        "save_storyboard",
        "estimate_cost",
        "generate_keyframe",
        "animate_shot",
        "get_job",
        "cancel_job",
        "generate_voice",
        "add_music",
        "compose_video",
        "get_edit",
        "save_edit",
        "render_video",
        "list_renders",
    }
    for tool in tools:
        assert tool.description
        assert tool.input_schema["type"] == "object"
        assert tool.output_schema is not None
    create_props = by_name["create_project"].input_schema["properties"]
    assert {"title", "style", "style_preset", "aspect_ratio", "spending_limit_usd", "mode"} <= set(create_props)


async def test_create_get_and_list_projects_through_mcp(mcp_client, isolated_home: Path) -> None:
    created = _data(
        await mcp_client.call_tool(
            "create_project",
            {"title": "Moon Garden", "style": "watercolor storybook", "spending_limit_usd": 12},
        )
    )
    project_id = created["id"]
    assert created["aspect_ratio"] == "9:16"
    assert created["spending_limit_usd"] == 12
    assert (isolated_home / project_id / "project.json").is_file()

    fetched = _data(await mcp_client.call_tool("get_project", {"project_id": project_id}))
    assert fetched["title"] == "Moon Garden"

    listed = _data(await mcp_client.call_tool("list_projects", {}))
    assert [item["id"] for item in listed["projects"]] == [project_id]


async def test_missing_project_returns_actionable_error(mcp_client) -> None:
    with pytest.raises(ToolError, match="list_projects"):
        await mcp_client.call_tool("get_project", {"project_id": "missing-project"})


async def test_bad_aspect_ratio_is_rejected(mcp_client) -> None:
    with pytest.raises(ToolError):
        await mcp_client.call_tool("create_project", {"title": "Bad", "style": "ink", "aspect_ratio": "2:1"})
