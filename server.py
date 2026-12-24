from __future__ import annotations

from fastmcp import FastMCP

from openanimate.config import configure_logging
from openanimate.tools.audio import register as register_audio_tools
from openanimate.tools.characters import register as register_character_tools
from openanimate.tools.edit import register as register_edit_tools
from openanimate.tools.projects import register as register_project_tools
from openanimate.tools.shots import register as register_shot_tools

configure_logging()

mcp = FastMCP(
    "OpenAnimate",
    instructions=(
        "OpenAnimate makes animated Shorts locally. Use project tools to create and inspect projects. "
        "Edit and export video with get_edit, save_edit and render_video (Remotion); compose_video is the FFmpeg fallback. "
        "Use list_renders to show past exports and failed attempts. "
        "Estimate cost before any paid generation. Review every keyframe with the user before animating. "
        "All generated files stay inside the project folder under ~/OpenAnimate."
    ),
)

register_project_tools(mcp)
register_character_tools(mcp)
register_audio_tools(mcp)
register_shot_tools(mcp)
register_edit_tools(mcp)


if __name__ == "__main__":
    mcp.run()
