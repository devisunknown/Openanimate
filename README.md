# OpenAnimate

OpenAnimate is a local MCP server (stdio) that makes animated Shorts. Your agent plans the story, shots and prompts, and calls the OpenAnimate tools. The server generates images, video, voice and music through fal.ai with your own `FAL_KEY`, tracks jobs and spending, and edits the MP4 with Remotion (video as code). FFmpeg stays as a fallback exporter. OpenAnimate runs no backend and calls no LLM.

## Quick start

```bash
git clone https://github.com/devisunknown/Openanimate.git
cd Openanimate
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt
brew install ffmpeg node
cd remotion && npm ci && cd ..
export FAL_KEY="your-fal-key"
```

For pip instead of uv, other platforms, MCP client config and fixes, read [INSTALL.md](INSTALL.md).

## Documentation

| Document | Content |
|---|---|
| [INSTALL.md](INSTALL.md) | Detailed install, MCP client setup, environment variables, update, uninstall and troubleshooting |
| [docs/TOOLS.md](docs/TOOLS.md) | All 18 MCP tools with parameters, defaults, returns and costs |
| [docs/EDITING.md](docs/EDITING.md) | Edit plan format, layer rules, animations, example JSON, render flow and render history |
| [skill/SKILL.md](skill/SKILL.md) | Agent workflow instructions |
| [models.toml](models.toml) | Model endpoints and prices |

## Requirements

- macOS on Apple Silicon
- Python 3.11 or newer (FastMCP 4.2.11 needs it)
- FFmpeg (used by the compose fallback and media checks)
- Node.js 18 or newer with npm (used by Remotion; tested with Node 26)
- A fal.ai account and API key

## Setup

See [INSTALL.md](INSTALL.md) for full setup steps. Short version:

```bash
cd /path/to/openanimate
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt
cd remotion && npm ci && cd ..
export FAL_KEY="your-fal-key"
```

Keep `FAL_KEY` in your shell or in the MCP client config. Never commit it.

Remotion packages are pinned to version 4.0.551 in `remotion/package.json`, and `@resvg/resvg-js` 2.6.2 renders SVG characters with transparency. The first `render_video` call downloads a headless browser, so it needs network access once. Remotion is free for individuals and companies with up to 3 people. Bigger companies need a Remotion Company License.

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
| `import_character_svg` | Import a local SVG drawing as a reference PNG plus a transparent PNG layer for $0.00 |
| `save_storyboard` | Validate and store the ordered shots, keeping existing media when a shot is unchanged |
| `estimate_cost` | Price a shot or a project in USD before spending |
| `generate_keyframe` | Create the first frame of a shot, save it and return the image |
| `animate_shot` | Submit image-to-video for a shot and return a `job_id` at once |
| `get_job` | Check a job, resume it after a restart, and download the result |
| `cancel_job` | Cancel a pending job and release its reserved budget |
| `generate_voice` | Make narration or dialogue for one shot and store its subtitle text |
| `add_music` | Make one background music track and save `audio/music.mp3` |
| `get_edit` | Read the edit plan from `edit.json` or build the default plan from the storyboard |
| `save_edit` | Check and save the edit plan to `edit.json` for $0.00 |
| `render_video` | Render the edit plan to `exports/<name>.mp4` with Remotion for $0.00 |
| `list_renders` | List past render attempts for a project, newest first, with errors and timings |
| `compose_video` | FFmpeg fallback: join clips, mix voice and music, burn subtitles, export MP4 and SRT |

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

Music is MiniMax Music v2 at $0.03 per track in all modes. High mode uses Kling 2.6 Pro without native audio because voice and music are mixed locally in `render_video` or `compose_video`. Sources: fal.ai/pricing and the model API pages for Nano Banana 2, Nano Banana Pro, Kling 2.5 Turbo Pro, Kling 2.6 Pro, Speech 2.8 HD and Turbo, and MiniMax Music v2 (checked 23 December 2026).

## Editing with Remotion

`render_video` is the main exporter. It runs Remotion locally and costs $0.00. It reads the saved `edit.json`; when no edit is saved, it builds the default plan from the storyboard:

- one `clip` layer for each shot, in order
- one `audio` layer for each shot voice, at the shot start
- one `text` layer with style `subtitle` for each shot voice text
- one `audio` layer for the music track, at volume 0.25, with a fade-out at the end

Use `get_edit` and `save_edit` to change the plan. Use `get_edit(project_id, rebuild=true)` to ignore a saved `edit.json` and get the default plan again. This also works when `edit.json` is broken or points to a missing file. Layers use frame numbers at the canvas frame rate. Each layer has a `type`, a `start` frame and a `duration` in frames.

| Layer type | Fields |
|---|---|
| `clip` | `src`: video file inside the project |
| `image` | `src`: PNG, SVG or other image; optional `x`, `y` (center), `width` |
| `text` | `text`; optional `x`, `y`, `width`, `size`, `color`, `style` (`plain`, `subtitle`, `title`) |
| `audio` | `src`; optional `volume` (0 to 1), `fade_in_frames`, `fade_out_frames` |
| `shape` | `width`, `height`, `color`; optional `x`, `y` |

Animations for image, text and shape layers: `none`, `fade`, `fade_up`, `slide_left`, `slide_right`, `zoom_in`, `zoom_out`, `ken_burns`. Set the speed with `animation_frames`. Set layer opacity with `opacity`.

SVG characters get a transparent PNG at `characters/<id>_alpha.png`. Put it in an `image` layer over the clips so the background shows through. The white-background `characters/<id>.png` stays as the reference image for fal. Transparency comes from the drawing itself: if the SVG has a background shape, the result has `has_transparency: false` and the character shows as a rectangle. Remove the background shape in the SVG to let the scene show through.

`render_video` writes to a temporary file, checks it with ffprobe, then moves it to `exports/<name>.mp4`. A failed render keeps the old export. Each `render_video` attempt that starts Remotion is saved in the `renders` table in `openanimate.db`: project, output path inside the project, status, size, time and cost of $0.00. A failed render is saved with its error message. Use `list_renders` to show past exports and failed attempts, with their errors and timings, to your agent.

`compose_video` runs FFmpeg locally and also costs $0.00. It writes `exports/<name>.mp4` and `exports/<name>.srt`. For 9:16 projects the MP4 is 1080x1920. It is the fallback when Node.js or Remotion is not set up, and the way to get an SRT file. Subtitles come from each shot's voice text and are burned with Pillow-rendered overlays, because the Homebrew FFmpeg build has no libass.

## Safety and reliability

- The server refuses any generation that would pass `spending_limit_usd`. It counts money spent plus estimates reserved by pending jobs.
- The same input is never submitted twice unless `regenerate=true`. A repeat returns the old job and costs $0.00.
- The provider request id is saved as soon as fal accepts the job. After a restart, call `get_job` with the old `job_id` to resume polling and download.
- Temporary network errors on status, result, upload and download retry with backoff. Submit is not retried, to avoid a double charge.
- A job stops with a clear message if the server crashed before a request id was saved. Nothing is charged in that case.
- File paths stay inside the project folder.

## Data and folders

- Projects live in `~/OpenAnimate/<project_id>/` with `characters/`, `shots/`, `audio/`, `exports/`, `project.json`, `storyboard.json` and the optional saved edit `edit.json`.
- Jobs, spending and the `render_video` history (table `renders`) live in `~/OpenAnimate/openanimate.db` (SQLite).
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
- [x] Phase 6: Remotion editing (default edit plan, get_edit, save_edit, render_video, transparent SVG layer)
