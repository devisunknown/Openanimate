from __future__ import annotations

import logging
from typing import Annotated

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pydantic import Field

from openanimate.models import EditResult, EditSpec, RenderResult
from openanimate.projects import ProjectError
from openanimate.remotion import (
    EditError,
    RenderError,
    get_edit as get_edit_impl,
    render_video as render_video_impl,
    save_edit as save_edit_impl,
)

logger = logging.getLogger(__name__)


def register(mcp: FastMCP) -> None:
    @mcp.tool
    def get_edit(
        project_id: Annotated[str, Field(description="Project ID from list_projects.")],
    ) -> EditResult:
        """Read the edit plan for a project. Costs $0.00.

        Returns the saved edit.json when it exists. Otherwise it returns the default plan built from the storyboard: clips in order, voice at each shot start, subtitles from the voice text and music across the film.
        Edit layers use frame numbers at the canvas fps. Layer types: clip, image (PNG, SVG, transparent PNG), text, audio and shape.
        Next step: change the plan and call save_edit, or call render_video to export it as is.
        """
        try:
            return get_edit_impl(project_id)
        except (EditError, ProjectError) as exc:
            raise ToolError(str(exc)) from exc

    @mcp.tool
    def save_edit(
        project_id: Annotated[str, Field(description="Project ID from list_projects.")],
        edit: Annotated[
            EditSpec,
            Field(description="Full edit plan. Read it with get_edit first, change it, then save the whole plan back."),
        ],
    ) -> EditResult:
        """Validate and save the edit plan to edit.json in the project folder. Costs $0.00.

        Checks that layers fit the canvas, files exist inside the project folder, colors are hex and text is present.
        Animations: none, fade, fade_up, slide_left, slide_right, zoom_in, zoom_out, ken_burns. Audio layers use volume, fade_in_frames and fade_out_frames.
        For an SVG character, use characters/<id>_alpha.png in an image layer so the background shows through.
        Next step: call render_video to export the MP4 with Remotion.
        """
        try:
            return save_edit_impl(project_id, edit)
        except (EditError, ProjectError) as exc:
            raise ToolError(str(exc)) from exc

    @mcp.tool
    def render_video(
        project_id: Annotated[str, Field(description="Project ID from list_projects.")],
        output_name: Annotated[
            str,
            Field(description="Name for the export file without folder or extension, for example 'final'."),
        ] = "final",
    ) -> RenderResult:
        """Render the edit plan to exports/<output_name>.mp4 with Remotion. Costs $0.00.

        Uses the saved edit.json when it exists; otherwise it builds the default plan from the storyboard. Every shot needs a clip from animate_shot and get_job.
        Remotion runs locally with Node.js and needs 'cd remotion && npm ci' once. The first render also downloads a headless browser.
        The video is written to a temporary file, checked with ffprobe, then moved to exports/<output_name>.mp4. A failed render keeps the old export.
        Next step: review the exported video with the user.
        """
        try:
            return render_video_impl(project_id, output_name=output_name)
        except (EditError, RenderError, ProjectError) as exc:
            raise ToolError(str(exc)) from exc
