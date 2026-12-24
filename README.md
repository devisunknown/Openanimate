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

Agent instructions live in `skill/SKILL.md`. Copy that file into your agent's skills folder, or paste it into the agent instructions so the agent follows the story, budget, review and compose workflow.

For a free dry run with no paid calls, set `OPENANIMATE_PROVIDER=mock`. The mock provider writes placeholder files and needs no key.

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

Tools so far:

| Tool | Does |
|---|---|
| `create_project` | Create `~/OpenAnimate/<project_id>/` with style preset or free style, aspect ratio, limit and mode |
| `get_project` | Read one project |
| `list_projects` | List all projects, newest first |
| `create_character` | Generate and save 1 to 4 reference images for a character |
| `import_character_svg` | Import a local SVG drawing as a character reference PNG for $0.00 |
| `save_storyboard` | Validate and store the ordered shots, keeping existing media when a shot is unchanged |
| `estimate_cost` | Price a shot or a project in USD before spending |
| `generate_keyframe` | Create the first frame of a shot, save it and return the image |
| `animate_shot` | Submit image-to-video for a shot and return a `job_id` at once |
| `get_job` | Check a job, resume it after a restart, and download the result |
| `cancel_job` | Cancel a pending job and release its reserved budget |
| `generate_voice` | Make narration or dialogue for one shot and store its subtitle text |
| `add_music` | Make one background music track and save `audio/music.mp3` |
| `compose_video` | Join clips, mix voice and music, burn subtitles, and export MP4 and SRT |

## Default models and prices

Prices were checked on fal.ai/pricing on 23 December 2026 and live in `models.toml`.

| Use | Endpoint | Price |
|---|---|---|
| Keyframe (text to image) | `fal-ai/nano-banana-pro` | $0.15 per image |
| Keyframe (with character refs) | `fal-ai/nano-banana-pro/edit` | $0.15 per image |
| Character references | `fal-ai/nano-banana-pro` | $0.15 per image |
| Image to video | `fal-ai/kling-video/v2.5-turbo/pro/image-to-video` | $0.35 for 5 s, $0.70 for 10 s |
| Voice | `fal-ai/minimax/speech-2.8-hd` | $0.10 per 1,000 characters |
| Music | `fal-ai/minimax-music/v2` | $0.03 per generation |

Example: one 5-second shot costs $0.15 for the keyframe plus $0.35 for the clip, so $0.50 before retries in standard mode. Kling clips support 5 or 10 seconds only.

## Presets and modes

- **Style presets** (`style_preset` on `create_project`): `watercolor`, `cinematic`, `anime`, `claymation`, `pixel`, `3d`, `noir`, `paper`. A free-text `style` still works. Presets are stored as full style sentences in `project.json`.
- **Camera presets** (`camera_preset` on each storyboard shot): `static`, `dolly`, `orbit`, `pan`, `crash_zoom`. The preset adds framing words to the keyframe prompt and camera movement words to the clip prompt. This model has no separate camera parameter, so the move is written in the prompt text.
- **Modes** (`mode` on `create_project`, or `mode` on `estimate_cost` to price another mode):

| Mode | Keyframes and characters | Video | Voice |
|---|---|---|---|
| `draft` | Nano Banana 2 at 1K, $0.08 per image | Kling 2.5 Turbo Pro, $0.07/s | MiniMax Speech 2.8 Turbo, $0.06 per 1,000 chars |
| `standard` | Nano Banana Pro at 1K, $0.15 per image | Kling 2.5 Turbo Pro, $0.07/s | MiniMax Speech 2.8 HD, $0.10 per 1,000 chars |
| `high` | Nano Banana Pro at 2K, $0.15 per image | Kling 2.6 Pro with `generate_audio=false`, $0.07/s | MiniMax Speech 2.8 HD, $0.10 per 1,000 chars |

Music is MiniMax Music v2 at $0.03 per track in all modes. High mode uses Kling 2.6 Pro without native audio because voice and music are mixed in `compose_video`. Sources: fal.ai/pricing and the model API pages for Nano Banana 2, Nano Banana Pro, Kling 2.5 Turbo Pro, Kling 2.6 Pro, Speech 2.8 HD and Turbo, and MiniMax Music v2 (checked 23 December 2026).

`compose_video` runs FFmpeg locally and costs $0.00. It writes `exports/<name>.mp4` and `exports/<name>.srt`. For 9:16 projects the MP4 is 1080x1920. Subtitles come from each shot's voice text and are burned with Pillow-rendered overlays, because the Homebrew FFmpeg build has no libass.

## Safety and reliability

- The server refuses any generation that would pass `spending_limit_usd`. It counts money spent plus estimates reserved by pending jobs.
- The same input is never submitted twice unless `regenerate=true`. A repeat returns the old job and costs $0.00.
- The provider request id is saved as soon as fal accepts the job. After a restart, call `get_job` with the old `job_id` to resume polling and download.
- Temporary network errors on status, result, upload and download retry with backoff. Submit is not retried, to avoid a double charge.
- A job stops with a clear message if the server crashed before a request id was saved. Nothing is charged in that case.
- File paths stay inside the project folder.

## Data and folders

- Projects live in `~/OpenAnimate/<project_id>/` with `characters/`, `shots/`, `audio/`, `exports/`, `project.json` and `storyboard.json`.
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
- [x] Phase 2: First clip (keyframe, animate, jobs, cost estimate, budget, dedupe, restart resume)
- [x] Phase 3: Characters (references and storyboard)
- [x] Phase 4: Full video (voice, music, compose)
- [x] Phase 5: Polish (camera presets, style presets, draft and high-quality modes, SKILL.md)
