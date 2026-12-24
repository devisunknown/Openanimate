# Edit plans and rendering

`render_video` is the main exporter. It uses Remotion, runs locally and costs $0.00. Your agent controls the video through a JSON edit plan in `<project>/edit.json`, not by writing TypeScript.

`compose_video` is the FFmpeg fallback. It also costs $0.00 and writes an SRT file.

## How the edit plan works

- Call `get_edit(project_id)` to read the plan.
- When `edit.json` exists and is valid, `get_edit` returns it with `saved=true`.
- When no `edit.json` exists, `get_edit` builds a default plan from the storyboard and returns it with `saved=false`.
- Change the plan, then call `save_edit(project_id, edit)` to check and save the full plan.
- Call `render_video(project_id, output_name="final")` to export.

The default plan has:

- one `clip` layer for each shot, in shot order
- one `audio` layer for each shot voice, at the shot start
- one `text` layer with style `subtitle` for each shot voice text
- one `audio` layer for the music track at volume 0.25, with a 30-frame fade-out when the film is longer than 45 frames

All positions use frame numbers, not seconds. Multiply seconds by the canvas `fps` to get frames. At 30 fps, 5 seconds is 150 frames.

## Plan fields

The plan rejects unknown fields, so use only the names below.

| Field | Type | Required | Notes |
|---|---|---|---|
| `version` | integer | yes | Must be `1` |
| `canvas.width` | integer | yes | 64 to 4096. Use 1080 for 9:16 |
| `canvas.height` | integer | yes | 64 to 4096. Use 1920 for 9:16 |
| `canvas.fps` | integer | yes | 1 to 60. Default plan uses 30 |
| `canvas.duration_frames` | integer | yes | 1 to 36000 |
| `background` | string | no | Hex color such as `#000000`. Default `#000000` |
| `layers` | list | yes | At least one layer |

## Layer fields

Every layer needs `type` and `duration`. All layers share these fields:

| Field | Type | Default | Notes |
|---|---|---|---|
| `type` | string | required | `clip`, `image`, `text`, `audio` or `shape` |
| `start` | integer | `0` | First frame, 0 or higher |
| `duration` | integer | required | Number of frames, 1 to 36000. `start + duration` must not pass `canvas.duration_frames` |
| `x` | number | null | Layer center X in pixels |
| `y` | number | null | Layer center Y in pixels |
| `width` | number | null | Width in pixels, above 0 and up to 4096. Center is `x`, `y` |
| `height` | number | null | Shape height in pixels. Not allowed on image or text layers |
| `size` | integer | null | Text font size, 8 to 400 |
| `color` | string | null | Hex color for text or shape. 3, 6 or 8 hex digits |
| `style` | string | `"plain"` | Text only: `plain`, `subtitle` or `title` |
| `volume` | number | `1.0` | Audio only, 0 to 1 |
| `fade_in_frames` | integer | `0` | Audio only, 0 to the layer duration |
| `fade_out_frames` | integer | `0` | Audio only, 0 to the layer duration |
| `animation` | string | `"none"` | Image, text and shape only. See the table below |
| `animation_frames` | integer | `15` | Length of the animation in frames, 1 to 36000 |
| `opacity` | number | `1.0` | 0 to 1 |

### Layer type rules

| Type | Required fields | Forbidden fields | File types for `src` |
|---|---|---|---|
| `clip` | `src` | `text`, `style`, `animation` | `.mp4`, `.mov`, `.webm` |
| `image` | `src` | `text`, `height`, `style` | `.png`, `.jpg`, `.jpeg`, `.webp`, `.svg`, `.gif` |
| `text` | `text` | `src`, `height` | none |
| `audio` | `src` | `text`, `style`, `animation` | `.mp3`, `.wav`, `.m4a`, `.aac`, `.ogg` |
| `shape` | `width`, `height` | `src`, `text`, `style` | none |

`src` must be a relative path inside the project folder, for example `shots/shot-01_clip.mp4` or `characters/luna_alpha.png`. Absolute paths and `..` are refused. The file must exist when you save the plan.

Text length can be up to 1000 characters. A text layer with only spaces fails.

### Animations

| Value | Effect |
|---|---|
| `none` | No animation |
| `fade` | Fade in |
| `fade_up` | Fade in and move up |
| `slide_left` | Slide in from the right |
| `slide_right` | Slide in from the left |
| `zoom_in` | Scale up from smaller to normal |
| `zoom_out` | Scale down from larger to normal |
| `ken_burns` | Slow zoom with a small drift |

Set the animation length with `animation_frames`. Set the layer opacity with `opacity`.

## Transparent SVG characters

`import_character_svg` writes two PNG files:

- `characters/<id>.png`: white background, used as the reference image for fal
- `characters/<id>_alpha.png`: transparent background, used in an `image` layer over clips

Use the `_alpha.png` file in the `src` of an image layer. If `import_character_svg` returns `has_transparency: false`, the SVG has its own background shape. Remove the background shape from the SVG and import again. Otherwise the character shows as a rectangle over the scenes.

## Example edit plan

This plan is for a 9:16 project with two shots, a transparent character, a subtitle and music. Both shots take 2.5 seconds at 30 fps, so the film is 75 frames long.

```json
{
  "version": 1,
  "canvas": {
    "width": 1080,
    "height": 1920,
    "fps": 30,
    "duration_frames": 75
  },
  "background": "#101820",
  "layers": [
    {
      "type": "clip",
      "start": 0,
      "duration": 30,
      "src": "shots/shot-01_clip.mp4"
    },
    {
      "type": "clip",
      "start": 30,
      "duration": 45,
      "src": "shots/shot-02_clip.mp4"
    },
    {
      "type": "image",
      "start": 0,
      "duration": 30,
      "src": "characters/luna_alpha.png",
      "x": 540,
      "y": 1200,
      "width": 480,
      "animation": "zoom_in",
      "animation_frames": 10
    },
    {
      "type": "shape",
      "start": 5,
      "duration": 20,
      "x": 540,
      "y": 300,
      "width": 300,
      "height": 80,
      "color": "#ffcc00",
      "opacity": 0.5,
      "animation": "fade_up"
    },
    {
      "type": "text",
      "start": 0,
      "duration": 30,
      "text": "Luna wakes up",
      "x": 540,
      "y": 1650,
      "width": 900,
      "size": 54,
      "color": "#ffffff",
      "style": "subtitle",
      "animation": "fade",
      "animation_frames": 6
    },
    {
      "type": "audio",
      "start": 0,
      "duration": 24,
      "src": "audio/shot-01_voice.mp3",
      "volume": 0.9,
      "fade_in_frames": 4,
      "fade_out_frames": 4
    },
    {
      "type": "audio",
      "start": 0,
      "duration": 75,
      "src": "audio/music.mp3",
      "volume": 0.25,
      "fade_out_frames": 15
    }
  ]
}
```

## Recover from a broken plan

If `edit.json` has bad JSON, a missing layer file or an invalid layer, `get_edit` and `render_video` stop with an error. The error names `rebuild=True`.

1. Call `get_edit(project_id, rebuild=true)`. This ignores the saved file and returns the default plan from the storyboard. It does not delete or change `edit.json`.
2. Change the plan if needed.
3. Call `save_edit(project_id, edit)` to replace `edit.json`.
4. Call `render_video` again.

## Render flow

1. `render_video` checks the project and `output_name`. The name can have letters, digits, `-` and `_` only. No folder and no extension.
2. It reads `edit.json`. If no file exists, it builds the default edit from the storyboard. Every shot needs a clip file.
3. It checks Node.js, the render script and the Remotion packages. If one is missing, the error tells you how to fix it or to use `compose_video`.
4. It writes the edit plan to a temporary props file and starts the Remotion render script. The render script copies only the layer files into a temporary public folder, bundles the composition and renders `OpenAnimate` as H.264 video with AAC audio.
5. The output goes to `exports/.<name>.rendering.mp4`, not to the final file name.
6. OpenAnimate checks the temporary file with `ffprobe`. Its width and height must match the canvas.
7. OpenAnimate moves the temporary file to `exports/<name>.mp4` in one step. It then deletes the temporary files.

If a step fails, the old `exports/<name>.mp4` stays in place and the temporary file is removed. A render stops after 15 minutes. Remotion bundles for each render, so a short edit takes several seconds plus render time. The first render also downloads a headless browser.

## Render history

Each `render_video` attempt that starts Remotion writes one row to the `renders` table in `~/OpenAnimate/openanimate.db` (or `OPENANIMATE_HOME/openanimate.db`). The cost is always $0.00.

Errors before the render starts write no row. These are bad edit plans, missing clips and missing Node.js or Remotion packages.

When a write to the history table fails, OpenAnimate logs a warning on stderr and still returns the render result or the original render error.

Table columns:

| Column | Type | Meaning |
|---|---|---|
| `id` | integer | Row number, increases with each attempt |
| `project_id` | text | Project ID |
| `output_name` | text | Name passed to `render_video`, without extension |
| `output_path` | text or null | `exports/<name>.mp4` for a completed render. Null for a failed render |
| `status` | text | `completed` or `failed` |
| `width` | integer | Output width from the plan canvas |
| `height` | integer | Output height from the plan canvas |
| `fps` | integer | Canvas frame rate |
| `frame_count` | integer | Canvas duration in frames |
| `duration_seconds` | real or null | Output duration for a completed render. Null for a failed render |
| `cost_usd` | real | Always `0.0` |
| `render_seconds` | real | Wall time in seconds from the start of the render to success or failure |
| `error` | text or null | Error message for a failed render, cut to 1000 characters. Null on success |
| `created_at` | text | UTC time in ISO 8601 format |

Call `list_renders(project_id, limit=20)` to read the same history from your agent. It returns completed exports and failed attempts, newest first, with error text and timings. `output_path` is a full file path for completed renders and null for failed renders.

View recent renders:

```bash
sqlite3 ~/OpenAnimate/openanimate.db \
  "SELECT id, project_id, output_name, status, render_seconds, created_at FROM renders ORDER BY id DESC LIMIT 10;"
```

View failed renders with errors:

```bash
sqlite3 ~/OpenAnimate/openanimate.db \
  "SELECT created_at, project_id, output_name, error FROM renders WHERE status = 'failed' ORDER BY id DESC;"
```

## `render_video` or `compose_video`

Use `render_video` for normal work. It supports layers, keyframes, animations, shapes, transparent PNG characters, audio fades and custom layouts.

Use `compose_video` when:

- Node.js or Remotion is not installed.
- You need an SRT subtitle file.
- Remotion fails and the user needs a quick export.
- A render is too heavy or takes too long.

`compose_video` joins the shot clips in order, places each voice file at its shot start, mixes music at the chosen volume and burns subtitle text. It exports `exports/<name>.mp4` and `exports/<name>.srt`. For 9:16 projects the MP4 is 1080x1920.
