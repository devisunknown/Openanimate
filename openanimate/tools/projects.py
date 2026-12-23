from __future__ import annotations

from typing import Annotated

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pydantic import Field

from openanimate.models import AspectRatio, Project, ProjectList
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
        style: Annotated[str, Field(description="Visual style for the whole project, for example 'cinematic watercolor storybook'.", min_length=1)],
        aspect_ratio: Annotated[AspectRatio, Field(description="Output aspect ratio. Use 9:16 for vertical Shorts.")] = "9:16",
        spending_limit_usd: Annotated[float, Field(description="Hard spending limit in USD for this project.", gt=0)] = 10.0,
    ) -> Project:
        """Create a project folder under ~/OpenAnimate with characters, shots, audio and exports folders.

        Next step: call get_project to confirm the settings, then create characters or save a storyboard.
        """
        try:
            return create_project_record(
                title=title,
                style=style,
                aspect_ratio=aspect_ratio,
                spending_limit_usd=spending_limit_usd,
            )
        except ProjectError as exc:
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
