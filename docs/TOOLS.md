# OpenAnimate tool reference

OpenAnimate exposes 18 MCP tools. Your agent calls them in the order of the workflow: project, characters, storyboard, keyframes, clips, audio, edit and export.

Costs below are the defaults in `models.toml`, checked on fal.ai/pricing on 23 December 2026. Prices can change. Call `estimate_cost` before spend and read the tool result for the exact charge.

Rules that apply to all paid tools:

- OpenAnimate refuses a paid call that would pass `spending_limit_usd`. Nothing is submitted.
- A repeated call with the same input returns the saved job or file and costs $0.00.
- `regenerate=true` makes a new paid call even when the same input exists. Use it only after the user approves the extra cost.
- Paid calls need `FAL_KEY` and `OPENANIMATE_PROVIDER=fal`.

## Project tools

### `create_project`

Create a project folder under `~/OpenAnimate/<project_id>/` with `characters/`, `shots/`, `audio/` and `exports/`. Cost: $0.00.

| Parameter | Type | Default | Notes |
|---|---|---|---|
| `title` | string | required | 1 to 120 characters |
| `style` | string or null | null | Free-text look. Omit to use `style_preset` or the default watercolor look |
| `style_preset` | string or null | null | `watercolor`, `cinematic`, `anime`, `claymation`, `pixel`, `3d`, `noir` or `paper`. Overrides `style` |
| `aspect_ratio` | string | `"9:16"` | `9:16`, `16:9`, `1:1` or `4:5` |
| `spending_limit_usd` | number | `10.0` | Hard limit for this project. Must be above 0 |
| `mode` | string | `"standard"` | `draft` (cheaper), `standard` or `high` (2K keyframes, Kling 2.6 Pro) |

Returns the new project, including its `id`.

### `get_project`

Read one project by `project_id`. Cost: $0.00.

### `list_projects`

List all saved projects, newest first. Cost: $0.00.

## Character tools

### `create_character`

Generate and save reference images that keep a character's face and outfit the same across shots. Cost: image price times `num_references`. In `standard` and `high` mode the price is $0.15 per image. In `draft` mode it is $0.08 per image.

| Parameter | Type | Default | Notes |
|---|---|---|---|
| `project_id` | string | required | Project ID |
| `name` | string | required | Character name, for example `Mira` |
| `description` | string | required | Age, face, hair, clothes and colors |
| `character_id` | string or null | null | ID such as `mira`. Built from the name when omitted |
| `num_references` | integer | `1` | 1 to 4 reference images |
| `regenerate` | boolean | `false` | Pay for new images even if the same input exists |

Returns the character and reference image paths.

### `import_character_svg`

Import a local SVG drawing as a character. Cost: $0.00. It makes no image call.

The tool copies the SVG into `characters/` and renders two PNGs with resvg:

- `characters/<id>.png`: on a white background, for image model references
- `characters/<id>_alpha.png`: transparent, for Remotion image layers

| Parameter | Type | Default | Notes |
|---|---|---|---|
| `project_id` | string | required | Project ID |
| `name` | string | required | Character name |
| `svg_path` | string | required | Path to a local `.svg` file |
| `description` | string | `""` | Optional look description |
| `character_id` | string or null | null | ID such as `luna`. Built from the name when omitted |

Returns `character_id`, the three file paths and `has_transparency`. When `has_transparency` is false, the SVG has its own background shape. The character then shows as a rectangle over scenes. Remove the background shape and import again.

## Storyboard and shot tools

### `save_storyboard`

Validate and save the ordered shot list. This replaces the old storyboard. Cost: $0.00.

Existing keyframes and clips stay when a shot keeps the same `prompt`, `camera_preset`, `character_ids` and `duration_seconds`. Other changes clear the shot media.

| Parameter | Type | Default | Notes |
|---|---|---|---|
| `project_id` | string | required | Project ID |
| `shots` | list of objects | required | 1 to 100 shots, each with the fields below |

Shot fields:

| Field | Type | Default | Notes |
|---|---|---|---|
| `id` | string | required | Unique, for example `shot-01` |
| `order` | integer | required | Unique, starts at 1 |
| `prompt` | string | required | What happens, with light and mood. Up to 2,500 characters |
| `duration_seconds` | integer | `5` | 5 or 10 only |
| `camera_preset` | string | `"static"` | `static`, `dolly`, `orbit`, `pan` or `crash_zoom` |
| `character_ids` | list of strings | `[]` | IDs that exist in the project |

Returns the saved shots, total duration and estimated keyframe plus clip cost.

### `estimate_cost`

Price a shot or a project with the prices in `models.toml`. Cost: $0.00. It submits nothing.

| Parameter | Type | Default | Notes |
|---|---|---|---|
| `project_id` | string | required | Project ID |
| `shot_id` | string or null | null | Price one shot. Omit to price the whole project |
| `duration_seconds` | integer | `5` | Clip length to price when the project has no shots yet: 5 or 10 |
| `include_keyframe` | boolean | `true` | Add one keyframe per shot |
| `include_animation` | boolean | `true` | Add image-to-video per shot |
| `include_voice` | boolean | `false` | Add voice |
| `voice_characters` | integer | `0` | Narration characters to price with voice |
| `include_music` | boolean | `false` | Add one music track |
| `mode` | string or null | null | Price another mode: `draft`, `standard` or `high` |

Returns line items, `total_usd`, `spent_usd`, `reserved_usd`, `remaining_usd`, `spending_limit_usd` and `within_budget`.

### `generate_keyframe`

Create the first frame of a shot, save it and return the image to view. Cost: one image. $0.15 in `standard` and `high` mode, $0.08 in `draft` mode.

| Parameter | Type | Default | Notes |
|---|---|---|---|
| `project_id` | string | required | Project ID |
| `shot_id` | string | required | Shot ID |
| `prompt` | string | required | What the first frame shows |
| `duration_seconds` | integer | `5` | Planned clip length: 5 or 10 |
| `camera_preset` | string or null | null | Override the storyboard preset for this shot |
| `character_ids` | list of strings or null | null | Use reference images for these characters. Defaults to the shot list |
| `regenerate` | boolean | `false` | Pay for a new image even if the same input exists |

### `animate_shot`

Submit image-to-video for a shot with an approved keyframe. Cost: $0.07 per second in every mode: $0.35 for 5 seconds, $0.70 for 10 seconds.

| Parameter | Type | Default | Notes |
|---|---|---|---|
| `project_id` | string | required | Project ID |
| `shot_id` | string | required | Shot with a keyframe |
| `regenerate` | boolean | `false` | Pay for a new clip even if the same input was animated before |

Returns at once with a `job_id`. It does not wait. Poll with `get_job` about every 5 to 10 seconds.

### `get_job`

Check one job, update its state and download the output file when the provider is done. Cost: $0.00.

| Parameter | Type | Default | Notes |
|---|---|---|---|
| `job_id` | string | required | ID from `animate_shot` |

After a server restart, call `get_job` with the old `job_id` to resume polling. Never call `animate_shot` again to check a job.

Status values: `queued`, `submitted`, `in_progress`, `completed`, `failed`, `cancelled`. When the job is completed, `output_path` points to the saved file.

### `cancel_job`

Stop a pending job and release its reserved budget. Cost: $0.00.

| Parameter | Type | Default | Notes |
|---|---|---|---|
| `job_id` | string | required | Job ID |

If the clip is already running, the provider can still finish it and charge you. Check with `get_job`. A completed job cannot be cancelled.

## Audio tools

### `generate_voice`

Make narration or dialogue for one shot with MiniMax Speech and save it as MP3. The text also becomes the subtitle for that shot. Cost: $0.10 per 1,000 characters in `standard` and `high` mode. In `draft` mode it is $0.06 per 1,000 characters.

| Parameter | Type | Default | Notes |
|---|---|---|---|
| `project_id` | string | required | Project ID |
| `shot_id` | string | required | Shot ID |
| `text` | string | required | Line to speak. Up to 2,000 characters. Also the subtitle text |
| `voice_id` | string | `"Wise_Woman"` | MiniMax voice ID |
| `speed` | number | `1.0` | 0.5 to 2.0 |
| `emotion` | string or null | null | `happy`, `sad`, `angry`, `fearful`, `disgusted`, `surprised` or `neutral` |
| `regenerate` | boolean | `false` | Pay for new audio even if the same input exists |

### `add_music`

Make one background track with MiniMax Music v2 and save it as `audio/music.mp3`. Cost: $0.03 per generation in every mode.

| Parameter | Type | Default | Notes |
|---|---|---|---|
| `project_id` | string | required | Project ID |
| `prompt` | string | required | Style, mood and instruments. 10 to 2,000 characters |
| `lyrics_prompt` | string or null | null | Lyrics with tags such as `[Verse]`, or omit for an instrumental. 10 to 3,000 characters |
| `regenerate` | boolean | `false` | Pay for a new track even if the same prompt exists |

When `lyrics_prompt` is omitted, OpenAnimate sends `[Intro]`, `[Instrumental]`, `[Outro]` to the model.

## Edit and export tools

### `get_edit`

Read the edit plan and check it. Cost: $0.00.

| Parameter | Type | Default | Notes |
|---|---|---|---|
| `project_id` | string | required | Project ID |
| `rebuild` | boolean | `false` | Ignore a saved `edit.json` and build the default plan from the storyboard |

When a valid `edit.json` exists and `rebuild` is false, the tool returns it with `saved=true`. Otherwise it returns the default plan with `saved=false`:

- one `clip` layer for each shot, in order
- one `audio` layer for each shot voice, at the shot start
- one `text` layer with style `subtitle` for each shot voice text
- one `audio` layer for the music track at volume 0.25, with a 30-frame fade-out when the film is longer than 45 frames

If `edit.json` is broken or points to a missing file, call `get_edit` with `rebuild=true`, then call `save_edit`.

### `save_edit`

Validate and save the full edit plan to `edit.json`. Cost: $0.00.

| Parameter | Type | Default | Notes |
|---|---|---|---|
| `project_id` | string | required | Project ID |
| `edit` | object | required | Full edit plan with `version`, `canvas`, `background` and `layers` |

The tool checks that layers fit the canvas, files exist inside the project, colors are hex, text is present and layer fields match the layer type. A bad plan keeps the old `edit.json`. See [EDITING.md](EDITING.md) for all fields and an example.

### `render_video`

Render the edit plan to `exports/<output_name>.mp4` with Remotion. Cost: $0.00. Remotion runs locally with Node.js.

| Parameter | Type | Default | Notes |
|---|---|---|---|
| `project_id` | string | required | Project ID |
| `output_name` | string | `"final"` | File name without folder or extension. Letters, digits, `-` and `_` only |

The tool uses the saved `edit.json` when it exists, or builds the default plan when it does not. Every shot needs a clip from `animate_shot` and `get_job`.

It writes to a temporary file, checks dimensions with `ffprobe`, then moves the file into place. A failed render keeps the old export. Each attempt that starts Remotion writes a row to the `renders` table in `openanimate.db`, with cost $0.00. See [EDITING.md](EDITING.md#render-history).

Returns `video_path`, `duration_seconds`, `width`, `height`, `fps`, `frame_count`, `shot_count`, `layer_count`, `used_default_edit`, `engine`, `cost_usd` and `render_seconds`.

### `list_renders`

List past `render_video` attempts for one project, newest first. Cost: $0.00.

| Parameter | Type | Default | Notes |
|---|---|---|---|
| `project_id` | string | required | Project ID |
| `limit` | integer | `20` | 1 to 100 attempts, newest first |

Returns `project_id` and `renders`. Each render has:

| Field | Meaning |
|---|---|
| `id` | Row number. Increases with each attempt |
| `output_name` | Name passed to `render_video` |
| `status` | `completed` or `failed` |
| `output_path` | Full path to `exports/<name>.mp4` for a completed render. Null for a failed render |
| `error` | Error message for a failed render, cut to 1000 characters. Null on success |
| `render_seconds` | Wall time in seconds from the start of the render to success or failure |
| `duration_seconds` | Output video duration for a completed render. Null for a failed render |
| `width`, `height`, `fps`, `frame_count` | Canvas size and length from the edit plan |
| `cost_usd` | Always `0.0` |
| `created_at` | UTC time in ISO 8601 format |

Errors before Remotion starts write no history row. A failed render keeps the old export file. See [EDITING.md](EDITING.md#render-history).

### `compose_video`

FFmpeg fallback exporter. Cost: $0.00. It joins clips, mixes voice and music, burns subtitles and writes an SRT file.

| Parameter | Type | Default | Notes |
|---|---|---|---|
| `project_id` | string | required | Project ID |
| `output_name` | string | `"final"` | File name without folder or extension |
| `burn_subtitles` | boolean | `true` | Burn subtitles into the MP4. The SRT file is written either way |
| `voice_volume` | number | `1.0` | Voice volume, 0 or higher |
| `music_volume` | number | `0.25` | Music volume, 0 or higher |

Writes `exports/<name>.mp4` and `exports/<name>.srt`. For 9:16 projects the MP4 is 1080x1920. It needs every shot to have a clip and FFmpeg on PATH. It does not need Node.js or Remotion. Subtitles are burned with Pillow-rendered overlays because the Homebrew FFmpeg build has no libass.
