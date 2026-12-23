# OpenAnimate

OpenAnimate is a local MCP server (stdio) that makes animated Shorts. Your agent plans the story, shots and prompts, and calls the OpenAnimate tools. The server generates images, video, voice and music through fal.ai with your own `FAL_KEY`, tracks jobs and spending, and builds an MP4 with FFmpeg. OpenAnimate runs no backend and calls no LLM.

## Requirements

- macOS on Apple Silicon
- Python 3.11 or newer (FastMCP 4.2.11 needs it)
- FFmpeg (needed from Phase 4)
- A fal.ai account and API key

## Setup

```bash
cd /path/to/openanimate
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt
export FAL_KEY="your-fal-key"
```

Keep `FAL_KEY` in your shell or in the MCP client config. Never commit it.

## Run the server

```bash
.venv/bin/python server.py
```

The server uses stdio. Stdout carries MCP messages, so logs go to stderr only.

## Connect an MCP client

Add this entry to your MCP client config (for example Claude Desktop or Cursor). Use absolute paths.

```json
{
  "mcpServers": {
    "openanimate": {
      "command": "/absolute/path/.venv/bin/python",
      "args": ["/absolute/path/server.py"],
      "env": {
        "FAL_KEY": "your-fal-key"
      }
    }
  }
}
```

## Tools

Phase 1 tools:

| Tool | Does |
|---|---|
| `create_project` | Create `~/OpenAnimate/<project_id>/` with `project.json` and subfolders |
| `get_project` | Read one project |
| `list_projects` | List all projects, newest first |

More tools arrive in later phases: `create_character`, `save_storyboard`, `estimate_cost`, `generate_keyframe`, `animate_shot`, `get_job`, `cancel_job`, `generate_voice`, `add_music`, `compose_video`.

## Data and folders

- Projects live in `~/OpenAnimate/<project_id>/` with `characters/`, `shots/`, `audio/`, `exports/` and `project.json`.
- Jobs and spending live in `~/OpenAnimate/openanimate.db` (SQLite).
- Set `OPENANIMATE_HOME` to use a different folder.
- Model endpoints and prices live in `models.toml`. Edit that file to change models without code edits.

## Tests

Tests mock every paid API and need no `FAL_KEY`.

```bash
.venv/bin/python -m pytest
```

## Phase status

- [x] Phase 1: Skeleton (projects, database, mock provider, server)
- [ ] Phase 2: First clip (keyframe, animate, jobs, cost estimate)
- [ ] Phase 3: Characters (references and storyboard)
- [ ] Phase 4: Full video (voice, music, compose)
- [ ] Phase 5: Polish (camera presets, style presets, draft and high-quality modes, SKILL.md)
