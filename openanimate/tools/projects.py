from __future__ import annotations

from typing import Annotated

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pydantic import Field

from openanimate.models import AspectRatio, Project, ProjectList, StylePreset, VideoMode
from openanimate.projects import (
    ProjectError,
    create_project as create_project_record,
    get_project as get_project_record,
    list_projects as list_project_records,
)


def register(mcp: FastMCP) -> None:
    @mcp.tool
    def create_project(
        title: Annotated[str, Field(description="Short working title for the video.", min_length=1, max_length=120)],
        style: Annotated[
            str | None,
            Field(description="Free-text style, for example 'clay stop motion with warm lights'. Omit to use style_preset or the default watercolor look."),
        ] = None,
        style_preset: Annotated[
            StylePreset | None,
            Field(description="Named style preset: watercolor, cinematic, anime, claymation, pixel, 3d, noir or paper. Overrides style when set."),
        ] = None,
        aspect_ratio: Annotated[AspectRatio, Field(description="Output aspect ratio. Use 9:16 for vertical Shorts.")] = "9:16",
        spending_limit_usd: Annotated[float, Field(description="Hard spending limit in USD for this project.", gt=0)] = 10.0,
        mode: Annotated[
            VideoMode,
            Field(description="draft = cheaper images and voice; standard = balanced; high = 2K keyframes and Kling 2.6 Pro."),
        ] = "standard",
    ) -> Project:
        """Create a project folder under ~/OpenAnimate with characters, shots, audio and exports folders.

        Style can be a free-text description or a named preset. Mode sets model quality: draft costs less, high gives 2K keyframes.
        Next step: call estimate_cost with the user's budget, then create characters and save a storyboard.
        """
        try:
            return create_project_record(
                title=title,
                style=style,
                style_preset=style_preset,
                aspect_ratio=aspect_ratio,
                spending_limit_usd=spending_limit_usd,
                mode=mode,
            )
        except (ProjectError, ValueError) as exc:
            raise ToolError(str(exc)) from exc

    @mcp.tool
    def get_project(
        project_id: Annotated[str, Field(description="Project ID returned by create_project or list_projects.")],
    ) -> Project:
        """Get one project and its saved settings.

        If the ID is unknown, call list_projects to find the right ID.
        """
        try:
            return get_project_record(project_id)
        except ProjectError as exc:
            raise ToolError(str(exc)) from exc

    @mcp.tool
    def list_projects() -> ProjectList:
        """List all saved projects, newest first.

        Use a project ID from this list in all other project tools.
        """
        try:
            return ProjectList(projects=list_project_records())
        except ProjectError as exc:
            raise ToolError(str(exc)) from exc
