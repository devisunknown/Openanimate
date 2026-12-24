from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from fastmcp.exceptions import ToolError

from openanimate import projects, providers

REMOTION_DIR = Path(__file__).resolve().parent.parent / "remotion"
requires_svg_renderer = pytest.mark.skipif(
    shutil.which("node") is None or not (REMOTION_DIR / "node_modules" / "@resvg" / "resvg-js").exists(),
    reason="resvg SVG renderer or Node.js is not installed",
)

SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 300" width="400" height="600">
  <circle cx="100" cy="80" r="50" fill="#f08a24"/>
  <path d="M40 240 Q100 140 160 240 Z" fill="#5aa86b"/>
</svg>
"""


async def _new_project(client) -> str:
    result = await client.call_tool(
        "create_project",
        {"title": "SVG Test", "style": "watercolor storybook", "spending_limit_usd": 1.0},
    )
    return result.structured_content["id"]


@requires_svg_renderer
async def test_import_character_svg_saves_png_reference(mcp_client, tmp_path: Path) -> None:
    project_id = await _new_project(mcp_client)
    source = tmp_path / "fox.svg"
    source.write_text(SVG, encoding="utf-8")

    result = await mcp_client.call_tool(
        "import_character_svg",
        {"project_id": project_id, "name": "Luna", "svg_path": str(source), "description": "Orange fox"},
    )
    data = result.structured_content
    assert data["character"]["id"] == "luna"
    assert data["character"]["reference_images"] == ["characters/luna.png"]
    assert data["has_transparency"] is True
    assert data["cost_usd"] == 0.0
    assert any(getattr(block, "type", None) == "image" for block in result.content)
    assert any("save_storyboard" in getattr(block, "text", "") for block in result.content)

    root = projects.project_dir(project_id)
    assert (root / "characters" / "luna.svg").read_text(encoding="utf-8") == SVG
    png = Path(data["image_path"])
    assert png == root / "characters" / "luna.png"
    assert png.read_bytes().startswith(b"\x89PNG")
    alpha = Path(data["transparent_image_path"])
    assert alpha == root / "characters" / "luna_alpha.png"
    assert alpha.read_bytes().startswith(b"\x89PNG")
    from PIL import Image

    with Image.open(png) as reference_image:
        assert reference_image.mode == "RGB"
    with Image.open(alpha) as alpha_image:
        assert alpha_image.mode == "RGBA"
        assert alpha_image.getchannel("A").getextrema()[0] == 0
    character = projects.get_character(project_id, "luna")
    assert character.reference_images == ["characters/luna.png"]
    assert character.transparent_image == "characters/luna_alpha.png"
    assert providers.get_provider().requests == {}


@requires_svg_renderer
async def test_import_character_svg_allows_doctype(mcp_client, tmp_path: Path) -> None:
    project_id = await _new_project(mcp_client)
    source = tmp_path / "inked.svg"
    doctype = (
        '<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" '
        '"http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd">\n'
    )
    source.write_text(doctype + SVG, encoding="utf-8")
    result = await mcp_client.call_tool(
        "import_character_svg", {"project_id": project_id, "name": "Luna", "svg_path": str(source)}
    )
    assert Path(result.structured_content["image_path"]).is_file()


async def test_failed_render_leaves_project_unchanged(mcp_client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from openanimate.svg import SvgError
    from openanimate.tools import characters as character_tools

    project_id = await _new_project(mcp_client)
    source = tmp_path / "fox.svg"
    source.write_text(SVG, encoding="utf-8")

    def fail_render(*args, **kwargs):
        raise SvgError("render failed")

    monkeypatch.setattr(character_tools, "render_svg_to_png", fail_render)
    with pytest.raises(ToolError, match="render failed"):
        await mcp_client.call_tool(
            "import_character_svg", {"project_id": project_id, "name": "Luna", "svg_path": str(source)}
        )
    root = projects.project_dir(project_id)
    assert not (root / "characters" / "luna.svg").exists()
    assert not (root / "characters" / "luna.png").exists()
    assert not (root / "characters" / "luna_alpha.png").exists()
    assert projects.get_character(project_id, "luna") is None


@requires_svg_renderer
async def test_imported_svg_is_used_as_keyframe_reference(mcp_client, tmp_path: Path) -> None:
    project_id = await _new_project(mcp_client)
    source = tmp_path / "fox.svg"
    source.write_text(SVG, encoding="utf-8")
    await mcp_client.call_tool(
        "import_character_svg", {"project_id": project_id, "name": "Luna", "svg_path": str(source)}
    )
    keyframe = await mcp_client.call_tool(
        "generate_keyframe",
        {
            "project_id": project_id,
            "shot_id": "shot-01",
            "prompt": "Luna walks through a meadow",
            "duration_seconds": 5,
            "character_ids": ["luna"],
        },
    )
    assert keyframe.structured_content["job"]["status"] == "completed"
    requests = list(providers.get_provider().requests.values())
    assert requests[0]["endpoint"] == "fal-ai/nano-banana-pro/edit"
    assert requests[0]["arguments"]["image_urls"][0].endswith("/luna.png")


async def test_import_character_svg_reports_opaque_drawing(mcp_client, tmp_path: Path) -> None:
    project_id = await _new_project(mcp_client)
    source = tmp_path / "card.svg"
    source.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 300" width="400" height="600">'
        '<rect width="200" height="300" fill="#e8f4f8"/>'
        '<circle cx="100" cy="120" r="70" fill="#f08a24"/>'
        "</svg>",
        encoding="utf-8",
    )
    result = await mcp_client.call_tool(
        "import_character_svg", {"project_id": project_id, "name": "Luna", "svg_path": str(source)}
    )
    data = result.structured_content
    assert data["has_transparency"] is False
    text = " ".join(getattr(block, "text", "") for block in result.content)
    assert "no transparent areas" in text
    assert "Remove the background shape" in text


@requires_svg_renderer
async def test_import_character_svg_rejects_empty_drawing(mcp_client, tmp_path: Path) -> None:
    project_id = await _new_project(mcp_client)
    source = tmp_path / "empty.svg"
    source.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"></svg>', encoding="utf-8")
    with pytest.raises(ToolError, match="no visible pixels"):
        await mcp_client.call_tool(
            "import_character_svg", {"project_id": project_id, "name": "Luna", "svg_path": str(source)}
        )
    assert projects.list_characters(project_id) == []
    assert not (projects.project_dir(project_id) / "characters" / "luna.svg").exists()


async def test_import_character_svg_validation(mcp_client, tmp_path: Path) -> None:
    project_id = await _new_project(mcp_client)
    missing = tmp_path / "missing.svg"
    with pytest.raises(ToolError, match="was not found"):
        await mcp_client.call_tool(
            "import_character_svg", {"project_id": project_id, "name": "Luna", "svg_path": str(missing)}
        )
    wrong_suffix = tmp_path / "fox.png"
    wrong_suffix.write_text(SVG, encoding="utf-8")
    with pytest.raises(ToolError, match="ends with .svg"):
        await mcp_client.call_tool(
            "import_character_svg", {"project_id": project_id, "name": "Luna", "svg_path": str(wrong_suffix)}
        )
    not_svg = tmp_path / "note.svg"
    not_svg.write_text("<html><body>hi</body></html>", encoding="utf-8")
    with pytest.raises(ToolError, match="root element must be <svg>"):
        await mcp_client.call_tool(
            "import_character_svg", {"project_id": project_id, "name": "Luna", "svg_path": str(not_svg)}
        )
    with_script = tmp_path / "script.svg"
    with_script.write_text('<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>', encoding="utf-8")
    with pytest.raises(ToolError, match="script"):
        await mcp_client.call_tool(
            "import_character_svg", {"project_id": project_id, "name": "Luna", "svg_path": str(with_script)}
        )
    bad_xml = tmp_path / "broken.svg"
    bad_xml.write_text("<svg><circle></svg>", encoding="utf-8")
    with pytest.raises(ToolError, match="not valid XML"):
        await mcp_client.call_tool(
            "import_character_svg", {"project_id": project_id, "name": "Luna", "svg_path": str(bad_xml)}
        )
    with pytest.raises(ToolError, match="Name must not be empty"):
        await mcp_client.call_tool(
            "import_character_svg", {"project_id": project_id, "name": " ", "svg_path": str(wrong_suffix)}
        )
    assert projects.list_characters(project_id) == []
