# Install OpenAnimate

This guide installs OpenAnimate on macOS with Apple Silicon. It covers the local tools, the Python packages, the Remotion packages, your fal.ai key, your MCP client and common problems.

OpenAnimate is a local MCP server. It runs on your computer and speaks to your agent over stdio. It has no backend server and calls no LLM. Paid image, video, voice and music calls go to fal.ai with your own key. Local edit and render steps cost $0.00.

For a short overview, read [README.md](README.md). For all tools, read [docs/TOOLS.md](docs/TOOLS.md). For the edit plan format, read [docs/EDITING.md](docs/EDITING.md).

## Contents

- [1. What you need](#1-what-you-need)
- [2. Get the code](#2-get-the-code)
- [3. Install the Python packages](#3-install-the-python-packages)
- [4. Install FFmpeg](#4-install-ffmpeg)
- [5. Install Node.js and the Remotion packages](#5-install-nodejs-and-the-remotion-packages)
- [6. Set your fal.ai key](#6-set-your-falai-key)
- [7. Use mock mode for free dry runs](#7-use-mock-mode-for-free-dry-runs)
- [8. Check the installation](#8-check-the-installation)
- [9. Connect your MCP client](#9-connect-your-mcp-client)
- [10. Add the agent instructions](#10-add-the-agent-instructions)
- [11. Make your first video](#11-make-your-first-video)
- [Environment variables](#environment-variables)
- [Folders and data](#folders-and-data)
- [Update OpenAnimate](#update-openanimate)
- [Uninstall OpenAnimate](#uninstall-openanimate)
- [Troubleshooting](#troubleshooting)

## 1. What you need

| Item | Why | Check |
|---|---|---|
| macOS on Apple Silicon | OpenAnimate is built and tested here | Apple menu > About This Mac |
| Python 3.11 or newer | Runs the MCP server. Python 3.12 is recommended | `python3.12 --version` |
| uv (optional) | Makes the Python virtual environment fast and simple | `uv --version` |
| FFmpeg with ffprobe | Used by the `compose_video` fallback, media checks and tests | `ffmpeg -version` |
| Node.js 18 or newer with npm | Runs Remotion for `render_video` and the SVG renderer | `node --version` |
| A fal.ai account and API key | Makes paid image, video, voice and music calls | [fal.ai](https://fal.ai) |
| An MCP client | An app that runs OpenAnimate tools, such as Claude Desktop or Cursor | Your client's MCP settings |

The local tools are free. fal.ai charges for generated media. OpenAnimate shows the expected cost with `estimate_cost` and refuses calls above the project spending limit.

On Debian or Ubuntu, use `sudo apt install ffmpeg` for FFmpeg. OpenAnimate is not tested on Windows or Linux.

## 2. Get the code

Clone the repository and go into its folder. Replace the URL with your repository URL.

```bash
git clone https://github.com/YOUR-USER/openanimate.git
cd openanimate
```

All commands below run from this folder unless they say otherwise.

## 3. Install the Python packages

Use a virtual environment so the packages stay in this folder. Pick one option.

Option A: with uv.

```bash
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt
```

Option B: with Python's built-in venv and pip.

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
```

`requirements.txt` pins `fastmcp==4.2.11` and `fal-client==1.1.1`, and installs Pydantic, HTTPX, Pillow, pytest and pytest-asyncio. FastMCP needs Python 3.11 or newer. Python 3.12 avoids known issues.

Check that the server imports:

```bash
.venv/bin/python -c "import server; print('OpenAnimate server imports OK')"
```

## 4. Install FFmpeg

On macOS with Homebrew:

```bash
brew install ffmpeg
```

Check that both `ffmpeg` and `ffprobe` work:

```bash
ffmpeg -version
ffprobe -version
```

OpenAnimate uses FFmpeg in three places:

- `compose_video` joins clips, mixes audio and burns subtitles.
- `render_video` checks the exported MP4 with `ffprobe` before it replaces the old file.
- `get_edit` and `render_video` read clip and voice lengths with `ffprobe`.

## 5. Install Node.js and the Remotion packages

On macOS with Homebrew:

```bash
brew install node
node --version
npm --version
```

Node.js 18 or newer is required. Version 26 is tested.

Then install the pinned Remotion packages inside the `remotion` folder:

```bash
cd remotion
npm ci
cd ..
```

Use `npm ci`, not `npm install`. `npm ci` uses `remotion/package-lock.json`, so every user gets the same pinned versions: Remotion 4.0.551, `@remotion/media`, React 19.3.1 and `@resvg/resvg-js` 2.6.2.

The first `render_video` call downloads a headless browser for Remotion. It needs network access once. Later renders use the saved browser.

Remotion is free for individuals and for companies with up to 3 people. Larger companies need a paid Remotion Company License.

The `remotion/node_modules/` folder is ignored by git and stays on your computer.

## 6. Set your fal.ai key

Get an API key from the fal.ai dashboard. Keep the key secret. Never put it in project files, commits, screenshots or chat messages. The repository ignores `.env`, but the server does not load `.env` files by itself. It reads the process environment only.

For a terminal session:

```bash
export FAL_KEY="your-fal-key"
```

To keep it for new terminal sessions, add that line to `~/.zshrc` and open a new terminal.

For an MCP client, put `FAL_KEY` in the `env` block of the client config, as shown in [section 9](#9-connect-your-mcp-client). This is the most reliable place, because desktop apps may not read your shell profile.

If `FAL_KEY` is missing, OpenAnimate refuses to start a real fal provider. The error tells you to set `FAL_KEY` or to use mock mode.

## 7. Use mock mode for free dry runs

Mock mode makes no network calls and needs no key. It returns placeholder files, so you can check the agent flow and tool results for $0.00.

```bash
export OPENANIMATE_PROVIDER=mock
```

The placeholder media files are not valid video or audio. `render_video` and `compose_video` need real media. Use mock mode to test project, storyboard, cost and job logic, or run the test suite.

To return to real calls, unset the variable or set it to `fal`:

```bash
unset OPENANIMATE_PROVIDER
```

## 8. Check the installation

Run the test suite. Tests mock all paid APIs and need no `FAL_KEY`.

```bash
.venv/bin/python -m pytest -q
```

The test that runs Remotion is skipped when Node.js or the Remotion packages are missing. When they are installed, it renders a short test video and can take about 20 seconds.

Check the TypeScript in the Remotion folder:

```bash
cd remotion
npx tsc --noEmit
cd ..
```

You can also start the server by hand:

```bash
.venv/bin/python server.py
```

The server uses stdio, so it waits for MCP messages on stdin and prints no prompt. Logs go to stderr only. Press Ctrl+C to stop it. If it starts without an error, your Python setup is good. Your MCP client starts its own copy when you connect it.

## 9. Connect your MCP client

Add a server entry to your MCP client config. Use absolute paths. Do not use `~` or relative paths in the config.

Example for Claude Desktop (`~/Library/Application Support/Claude/claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "openanimate": {
      "command": "/absolute/path/openanimate/.venv/bin/python",
      "args": ["/absolute/path/openanimate/server.py"],
      "env": {
        "FAL_KEY": "your-fal-key"
      }
    }
  }
}
```

Example for Cursor (`.cursor/mcp.json` in a project, or `~/.cursor/mcp.json` for all projects):

```json
{
  "mcpServers": {
    "openanimate": {
      "command": "/absolute/path/openanimate/.venv/bin/python",
      "args": ["/absolute/path/openanimate/server.py"],
      "env": {
        "FAL_KEY": "your-fal-key",
        "OPENANIMATE_HOME": "/absolute/path/OpenAnimate"
      }
    }
  }
}
```

Notes:

- Replace `/absolute/path/openanimate` with the folder where you cloned the repository.
- Keep your client config outside the repository, or keep it private. It contains your `FAL_KEY`.
- If your client has a secrets field, use it for the key instead of plain text.
- Restart the client after you change the config.
- `OPENANIMATE_HOME` is optional. The default data folder is `~/OpenAnimate`.
- If your client cannot find `node`, start the client from a shell where `which node` works, or add `/opt/homebrew/bin` to `PATH` in the `env` block. Node.js is only needed for `render_video` and SVG import. `compose_video` works without Node.js.

## 10. Add the agent instructions

`skill/SKILL.md` tells your agent how to use OpenAnimate in the right order, when to ask for approval and how to report cost.

Pick one method:

- Copy `skill/SKILL.md` into your agent's skills folder, or
- Keep the file path in your client rules and tell the agent to read it, or
- Paste the content into your agent's project instructions.

The server also sends short instructions to the client. The skill file gives the full workflow.

## 11. Make your first video

Ask your agent to make a Short with OpenAnimate. A good first prompt:

> Make a 15-second watercolor Short about a paper boat that sails across a puddle. Use draft mode, keep the total under $3, show me the cost first, and show each keyframe and clip before you continue.

The agent should follow these steps:

1. Agree the story, look, length and spending limit.
2. Call `create_project` and `save_storyboard`.
3. Call `estimate_cost` and wait for your approval.
4. Create characters, then keyframes. You review every image.
5. Animate approved shots and poll with `get_job`.
6. Add voice and music if you want them.
7. Call `get_edit` and `save_edit` if you want to change the edit, then call `render_video`.
8. Show the final MP4 in `~/OpenAnimate/<project_id>/exports/`.

Every paid step tells you the expected cost in the tool result. If a tool says `Budget refused`, it submitted nothing. Raise the limit or lower the scope.

For a free workflow check, set `OPENANIMATE_PROVIDER=mock` in the client `env` block and restart the client. Mock files are placeholders, not real media, so final renders need real media.

## Environment variables

Set these in the shell or in the `env` block of your MCP client config.

| Variable | Default | Effect |
|---|---|---|
| `FAL_KEY` | none | Your fal.ai API key. Required when `OPENANIMATE_PROVIDER` is `fal`. Never commit it. |
| `OPENANIMATE_PROVIDER` | `fal` | Use `fal` for real calls or `mock` for free placeholder calls. |
| `OPENANIMATE_HOME` | `~/OpenAnimate` | Folder for projects, media, exports and `openanimate.db`. |
| `OPENANIMATE_MODELS` | `models.toml` in the repository | Path to another model and price file. |
| `OPENANIMATE_LOG_LEVEL` | `INFO` | Log level: `DEBUG`, `INFO`, `WARNING` or `ERROR`. Logs go to stderr. |
| `OPENANIMATE_POLL_INTERVAL` | `2` | Seconds between job status checks for synchronous calls. |
| `OPENANIMATE_KEYFRAME_TIMEOUT` | `300` | Seconds to wait for synchronous calls before the server stops waiting. |

## Folders and data

OpenAnimate stores app code and user data in separate places.

App folder (the repository):

- `.venv/`: Python packages, ignored by git.
- `remotion/node_modules/`: Remotion packages, ignored by git.
- `models.toml`: model endpoints and prices.
- `skill/SKILL.md`: agent workflow.

Data folder (`~/OpenAnimate`, or `OPENANIMATE_HOME`):

```
~/OpenAnimate/
  openanimate.db          SQLite database: jobs, spending and render history
  <project_id>/
    project.json          title, style, aspect ratio, limit and mode
    storyboard.json       shots and their media paths
    edit.json             optional saved edit plan
    characters/           reference PNGs, SVG files and transparent PNGs
    shots/                keyframes and clips
    audio/                voice lines and music.mp3
    exports/              rendered MP4 files and SRT files
```

Do not edit `openanimate.db` by hand while the server is running. To back up a project, copy its project folder and close the server first.

## Update OpenAnimate

```bash
git pull
.venv/bin/python -m pip install -r requirements.txt
cd remotion
npm ci
cd ..
.venv/bin/python -m pytest -q
```

If you use uv, run `uv pip install --python .venv/bin/python -r requirements.txt` instead of the pip line.

New releases can add tables or columns to `openanimate.db` on startup. Your projects stay in `~/OpenAnimate` and are not touched by `git pull`.

## Uninstall OpenAnimate

1. Remove the `openanimate` entry from your MCP client config and restart the client.
2. Remove the folder where you cloned the repository. This removes `.venv` and `remotion/node_modules`.
3. Delete `~/OpenAnimate` only if you also want to delete all projects, exports and the database. Copy any exports you want to keep first.

Your `FAL_KEY` stays in your shell profile or client config until you remove it there.

## Troubleshooting

| Problem | Cause | Fix |
|---|---|---|
| `FAL_KEY is not set` | The server process has no key | Add `FAL_KEY` to the client `env` block, then restart the client. Or set `OPENANIMATE_PROVIDER=mock` for a free dry run. |
| `Budget refused` | The call would pass `spending_limit_usd` | Nothing was submitted. Check `estimate_cost`, lower the scope, or create a new project with a higher limit. |
| `InvalidProjectInput: Unknown character id` | The storyboard uses an ID that does not exist | Call `create_character` or `import_character_svg` first, or remove the ID from `character_ids`. |
| `Node.js was not found on PATH` | Node.js is missing, or the desktop client does not see Homebrew's path | Install Node.js 18 or newer. Check `which node` in the same environment. Add `/opt/homebrew/bin` to `PATH` in the client `env` block and restart. Until then, use `compose_video`. |
| `Remotion packages are not installed` | `remotion/node_modules` is missing | Run `cd remotion && npm ci` in the repository folder, then call `render_video` again. |
| `The Remotion render script is missing` | The `remotion` folder is incomplete | Run `git status` and `git pull`. Restore the `remotion` folder. |
| First render fails or waits a long time | Remotion downloads a headless browser on first use | Connect to the internet and call `render_video` again. Later renders do not download it again. |
| `Remotion took longer than 15 minutes and was stopped` | The edit is too long or too heavy | Shorten the edit, lower the canvas size or call `compose_video`. Then call `render_video` again. |
| `Remotion exported 1080x1920 instead of ...` | The saved `edit.json` canvas does not match the output | Call `get_edit` with `rebuild=true` to get a fresh plan, then `save_edit` and render again. |
| `output_name must be one name ...` | The name has a folder, extension or bad character | Use only letters, digits, `-` and `_`, for example `final`. |
| `edit.json ... is broken` or `is not valid` | The saved plan has bad JSON, a missing file or a bad layer | Call `get_edit(project_id, rebuild=true)` to get the default plan. Change it, call `save_edit`, then render. |
| `has_transparency: false` on an imported SVG | The drawing has its own background shape | Remove the background `<rect>` or similar shape from the SVG and call `import_character_svg` again. Then use `characters/<id>_alpha.png` in an image layer. |
| `ffmpeg not found` or `ffprobe not found` | FFmpeg is missing from PATH | Run `brew install ffmpeg`. Restart the client. Check `ffmpeg -version`. |
| `Unknown OPENANIMATE_PROVIDER` | The value is not `fal` or `mock` | Set `OPENANIMATE_PROVIDER` to `fal` or `mock`. |
| The client cannot start or connect to the server | Wrong paths, missing `python`, or JSON syntax error | Use absolute paths in the config, check the JSON, and start the client again. Test `.venv/bin/python server.py` in a terminal to see startup errors on stderr. |
| `npm ci` fails | Node.js is too old or the network is down | Check `node --version` is 18 or newer. Check your network and run `npm ci` again. |
| Audio or video is missing after mock mode | The mock provider writes placeholder files, not media | Switch to `OPENANIMATE_PROVIDER=fal` with a valid `FAL_KEY`, or replace files with real media, then render again. |
| High mode clips have no sound | High mode uses Kling 2.6 Pro with `generate_audio=false` | Voice and music are mixed locally by `render_video` or `compose_video`. Add voice and music in the edit plan. |
