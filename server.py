from __future__ import annotations

from fastmcp import FastMCP

from openanimate.config import configure_logging
from openanimate.tools.projects import register as register_project_tools

configure_logging()

mcp = FastMCP(
    "OpenAnimate",
    instructions=(
        "OpenAnimate makes animated Shorts locally. Use project tools to create and inspect projects. "
        "All generated files stay inside the project folder under ~/OpenAnimate."
    ),
)

register_project_tools(mcp)


if __name__ == "__main__":
    mcp.run()
