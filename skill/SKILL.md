---
name: openanimate
description: Make an animated Short with the OpenAnimate MCP server. Use when the user asks for an animated video, Short, Reel or TikTok clip and OpenAnimate tools are available.
---

# OpenAnimate workflow

OpenAnimate runs locally as an MCP server. You plan the story, shots and prompts, review quality with the user, and call the tools. The server generates images, video, voice and music, tracks jobs and spending, and builds the MP4 with FFmpeg. It does not call an LLM.

## Rules

1. Agree the story and budget with the user before any paid call. State the expected cost and wait for a clear yes.
2. Never make a paid call above the project spending limit. If a tool says "Budget refused", stop and tell the user. Nothing was submitted.
3. The same input is never submitted twice unless `regenerate=true`. Do not call `animate_shot` or `generate_keyframe` again to "check" a job. Use `get_job`.
4. Review every keyframe and every finished clip with the user before moving on.
5. Files stay inside `~/OpenAnimate/<project_id>/`. Never print, log or store `FAL_KEY`.
6. Valid clip lengths are 5 or 10 seconds. Kling clips only come in those sizes.

## Default models and prices (USD, checked 23 Dec 2026 on fal.ai/pricing)

| Step | Tool | draft | standard | high |
|---|---|---|---|---|
| Character refs | `create_character` | $0.08/image (Nano Banana 2) | $0.15/image (Nano Banana Pro 1K) | $0.15/image (Nano Banana Pro 2K) |
| Keyframe | `generate_keyframe` | $0.08/image (Nano Banana 2) | $0.15/image (Nano Banana Pro 1K) | $0.15/image (Nano Banana Pro 2K) |
| Clip | `animate_shot` | $0.07/s Kling 2.5 Turbo Pro | $0.07/s Kling 2.5 Turbo Pro | $0.07/s Kling 2.6 Pro (no native audio) |
| Voice | `generate_voice` | $0.06 per 1,000 chars | $0.10 per 1,000 chars | $0.10 per 1,000 chars |
| Music | `add_music` | $0.03/track | $0.03/track | $0.03/track |
| Compose | `compose_video` | $0.00 (local FFmpeg) | $0.00 | $0.00 |

A 5-second shot costs $0.43 in draft and $0.50 in standard or high, plus optional audio. Always confirm with `estimate_cost` because models and prices live in `models.toml`.

## Step 1: Agree the story and budget

- Ask the user for the story idea, look, length and budget if they did not say.
- Pick a style preset: `watercolor`, `cinematic`, `anime`, `claymation`, `pixel`, `3d`, `noir`, `paper`. A free-text style also works.
- Pick a mode: `draft` (cheap review pass), `standard` (final), `high` (2K keyframes, Kling 2.6 Pro).
- Call `create_project(title, style_preset, aspect_ratio="9:16", spending_limit_usd=<user budget>, mode)`.
- Write the shot plan: 5 or 10 seconds per shot. A 30-second Short is six 5-second shots or three 10-second shots.
- Wait for approval of the budget before the first paid tool call. `save_storyboard` costs $0.00, so use it next to get an exact estimate.

## Step 2: Create characters

- For each recurring character call `create_character(project_id, name, description, character_id, num_references)`.
- Describe age, face, hair, clothes and colors in plain words. Use 1 reference image for simple characters, 2 for heroes.
- If the user has an SVG drawing, call `import_character_svg(project_id, name, svg_path)` instead. It costs $0.00, copies the SVG into the project, and renders a PNG reference image with macOS QuickLook.
- Show the returned images to the user. If the look is wrong, call `create_character` again with `regenerate=true` after the user approves the extra cost.
- Reuse the same `character_id` in every shot so the face and outfit stay the same.

## Step 3: Save the storyboard

- Call `save_storyboard(project_id, shots)` with an ordered list. Each shot needs:
  - a unique `id` such as `shot-01`
  - a unique `order` starting at 1
  - a `prompt`: what happens in the shot plus lighting and mood, up to 2,500 characters
  - `duration_seconds`: 5 or 10
  - `camera_preset`: `static`, `dolly`, `orbit`, `pan` or `crash_zoom`
  - `character_ids`: IDs from step 2
- The tool checks IDs, orders, durations and characters. It keeps existing media when a shot is unchanged.
- Call `estimate_cost(project_id, include_voice=true, voice_characters=<total narration chars>, include_music=true)` for the full list, or add `mode="draft"` to compare modes.
- Show the shot list, the line items and the total to the user. Get approval before keyframes.

## Step 4: Keyframes

- For each shot call `generate_keyframe(project_id, shot_id, prompt, duration_seconds, character_ids=[...])`. Leave `camera_preset` empty to keep the storyboard preset.
- The tool saves the image, returns it to view and charges the keyframe price. A repeated call with the same input returns the saved image for $0.00.
- Show every keyframe to the user. Change the prompt and call with `regenerate=true` only after the user approves the extra cost.
- Do not animate a shot until the user approves its keyframe.

## Step 5: Animate approved shots

- Call `animate_shot(project_id, shot_id)` for each approved shot. It returns a `job_id` at once and costs the clip price.
- Poll `get_job(job_id)` about every 5 to 10 seconds until `status` is `completed`, `failed` or `cancelled`.
- Do not call `animate_shot` again while a job is pending. If the MCP server restarts, `get_job` resumes the pending job from its saved provider request id.
- If a job failed, read `error`, then ask the user before calling `animate_shot` with `regenerate=true`.
- When a job is completed, `output_path` points to `shots/<shot_id>_clip.mp4`. Show the clips to the user and note any shot that needs a retake.

## Step 6: Check the results

- Check each clip: the character matches the reference, the motion follows the camera preset, no extra limbs or warped faces, and the clip fits its duration.
- If a clip is weak, tell the user what is wrong and the cost to redo it. Use `regenerate=true` only with approval.
- If the user changes a shot prompt, duration, camera preset or character_ids, call `save_storyboard` again. The changed shot loses its keyframe and clip, so it needs both again.

## Step 7: Audio

- For each shot with narration or dialogue call `generate_voice(project_id, shot_id, text, voice_id, speed, emotion)`. The text becomes the subtitle for that shot.
- Keep each line short enough to fit its clip (about 2 words per second is safe).
- Call `add_music(project_id, prompt, lyrics_prompt)` once for a background track. Omit `lyrics_prompt` for an instrumental.
- Show the audio file paths and costs to the user and change lines with `regenerate=true` only with approval.

## Step 8: Compose and deliver

- Call `compose_video(project_id, output_name="final", burn_subtitles=true, voice_volume=1.0, music_volume=0.25)`. It costs $0.00 and needs every shot to have a clip.
- Check the returned `video_path`, `srt_path`, `width`, `height`, `duration_seconds` and `subtitle_cues`. For 9:16 the MP4 is 1080x1920.
- Show both paths to the user and ask for a review. Use `burn_subtitles=false` if the user wants clean video plus the SRT file only.
- Report the total from `estimate_cost` (`spent_usd` plus `reserved_usd`) and confirm the final files are inside `~/OpenAnimate/<project_id>/exports/`.

## Error recovery

- "Budget refused": nothing was submitted. Tell the user how much is left. Lower the scope, or create a new project with a higher `spending_limit_usd`.
- "Submission failed ... did not retry the submit": check the fal dashboard before using `regenerate=true`, so you do not pay twice.
- "Still in_progress" or a timeout: call `get_job` again. Never submit a duplicate job.
- FAL_KEY error: tell the user to export `FAL_KEY` in the environment that starts the server. For a free dry run, set `OPENANIMATE_PROVIDER=mock`.
