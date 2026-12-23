from __future__ import annotations

import asyncio
import hashlib
import logging
import os
from decimal import Decimal
from pathlib import Path
from typing import Annotated

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.tools import ToolResult
from fastmcp.utilities.types import Image
from mcp.types import TextContent
from pydantic import Field

from openanimate import jobs
from openanimate.compose import ComposeError, compose_project
from openanimate.config import load_models
from openanimate.costs import CostError, estimate_cost as estimate_cost_impl
from openanimate.models import (
    AnimateResult,
    CameraPreset,
    ComposeResult,
    CostEstimate,
    Job,
    KeyframeResult,
    Shot,
    StoryboardResult,
    StoryboardShotInput,
    VideoMode,
)
from openanimate.projects import (
    InvalidProjectInput,
    ProjectError,
    ProjectNotFound,
    get_character,
    get_project,
    get_shot,
    list_characters,
    load_shots,
    next_shot_order,
    resolve_inside,
    save_shots,
    upsert_shot,
    validate_shot_id,
)
from openanimate.presets import camera_instruction, model_key_for
from openanimate.providers import get_provider
from openanimate.providers.base import Provider, ProviderError, with_retry

logger = logging.getLogger(__name__)

MAX_PROMPT_CHARS = 2500
SUPPORTED_DURATIONS = (5, 10)
DEFAULT_NEGATIVE_PROMPT = "blur, distort, and low quality"
TERMINAL_STATUSES = ("completed", "failed", "cancelled")


def _compose_prompt(prompt: str, camera_preset: str, stage: str, style: str | None = None) -> str:
    parts = [prompt.strip()]
    if style:
        parts.append(f"Visual style: {style.strip()}.")
    try:
        instruction = camera_instruction(camera_preset, stage)
    except ValueError as exc:
        raise InvalidProjectInput(str(exc)) from exc
    parts.append(f"Camera: {instruction}")
    composed = " ".join(parts)
    if len(composed) > MAX_PROMPT_CHARS:
        raise InvalidProjectInput(
            f"Prompt with style and camera instructions is too long ({len(composed)} characters). "
            f"Shorten the prompt so it stays at or below {MAX_PROMPT_CHARS} characters."
        )
    return composed


def _clean_prompt(prompt: str) -> str:
    if not isinstance(prompt, str) or not prompt.strip():
        raise InvalidProjectInput("Prompt must not be empty. Describe the shot in one or two sentences.")
    cleaned = prompt.strip()
    if len(cleaned) > MAX_PROMPT_CHARS:
        raise InvalidProjectInput(
            f"Prompt is too long ({len(cleaned)} characters). Keep it at or below {MAX_PROMPT_CHARS} characters."
        )
    return cleaned


def _file_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _check_duration(duration_seconds: float) -> int:
    if duration_seconds not in SUPPORTED_DURATIONS:
        raise InvalidProjectInput(
            f"duration_seconds must be one of {list(SUPPORTED_DURATIONS)}. Kling 2.5 Turbo Pro supports 5 or 10 second clips."
        )
    return int(duration_seconds)


def _character_refs(project_id: str, character_ids: list[str]) -> list[tuple[str, Path, str]]:
    refs: list[tuple[str, Path, str]] = []
    for character_id in character_ids:
        character = get_character(project_id, character_id)
        if character is None:
            raise InvalidProjectInput(
                f"Character {character_id!r} was not found in project {project_id!r}. "
                "Create it with create_character first, or remove it from character_ids."
            )
        if not character.reference_images:
            raise InvalidProjectInput(
                f"Character {character_id!r} has no reference images. Generate references with create_character "
                "or remove it from character_ids."
            )
        for relative_path in character.reference_images:
            path = resolve_inside(project_id, relative_path)
            if not path.is_file():
                raise ProjectError(
                    f"Reference image {relative_path!r} for character {character_id!r} is missing. "
                    "Regenerate the character references or remove it from character_ids."
                )
            refs.append((character_id, path, _file_digest(path)))
    return refs


async def _wait_for_job(job_id: str, provider: Provider) -> Job:
    timeout = float(os.environ.get("OPENANIMATE_KEYFRAME_TIMEOUT", "300"))
    interval = float(os.environ.get("OPENANIMATE_POLL_INTERVAL", "2"))
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while True:
        job = await jobs.get_job(job_id, provider)
        if job.status in TERMINAL_STATUSES:
            return job
        if loop.time() >= deadline:
            raise jobs.JobError(
                f"Job {job.id} is still {job.status}. Do not submit it again. "
                f"Call get_job with job_id {job.id!r} to check it later."
            )
        await asyncio.sleep(interval)


def _keyframe_tool_result(
    project_id: str,
    shot: Shot,
    job: Job,
    deduplicated: bool,
    cost_usd: float,
) -> ToolResult:
    if job.status == "failed":
        raise ToolError(
            f"Keyframe job {job.id} failed: {job.error or 'unknown provider error'}. "
            "Call generate_keyframe with regenerate=True to submit a new paid job."
        )
    if job.status == "cancelled":
        raise ToolError(f"Keyframe job {job.id} was cancelled. Call generate_keyframe again to start a new one.")
    if job.status != "completed" or not job.output_path:
        raise ToolError(
            f"Keyframe job {job.id} is {job.status}. Call get_job with job_id {job.id!r} to check it later."
        )
    image_path = job.output_path
    if not Path(image_path).is_file():
        raise ToolError(
            f"Keyframe file for job {job.id} is missing at {image_path}. "
            f"Call get_job with job_id {job.id!r} to refresh it, or generate_keyframe with regenerate=True."
        )
    result = KeyframeResult(
        project_id=project_id,
        shot=shot,
        job=job,
        image_path=image_path,
        deduplicated=deduplicated,
        cost_usd=cost_usd,
    )
    message = (
        f"Keyframe saved to {image_path}. "
        f"Next: call animate_shot with project_id {project_id!r} and shot_id {shot.id!r}."
    )
    return ToolResult(
        content=[Image(path=image_path), TextContent(type="text", text=message)],
        structured_content=result.model_dump(mode="json"),
    )


def register(mcp: FastMCP) -> None:
    @mcp.tool
    def save_storyboard(
        project_id: Annotated[str, Field(description="Project ID from list_projects.")],
        shots: Annotated[
            list[StoryboardShotInput],
            Field(description="Ordered shot list. Each shot needs a unique id, order, prompt, duration and optional character_ids."),
        ],
    ) -> StoryboardResult:
        """Validate and save the ordered shot list for a project. Replaces the old storyboard.

        Checks unique shot ids and orders, prompts, 5 or 10 second durations, and that every character_id exists.
        Existing keyframes and clips are kept when a shot's prompt, duration, camera_preset and character_ids stay the same.
        Returns total duration and the estimated cost for keyframes and clips.
        Next step: call estimate_cost, then generate_keyframe for every shot and review all keyframes with the user before animating.
        """
        try:
            get_project(project_id)
            if not shots:
                raise InvalidProjectInput(
                    "Storyboard needs at least one shot. Add shots with id, order, prompt and duration_seconds."
                )
            if len(shots) > 100:
                raise InvalidProjectInput("Storyboard has more than 100 shots. Split it into smaller projects.")

            existing_by_id = {item.id: item for item in load_shots(project_id)}
            known_characters = {item.id for item in list_characters(project_id)}
            seen_ids: set[str] = set()
            seen_orders: set[int] = set()
            new_shots: list[Shot] = []

            for item in shots:
                validate_shot_id(item.id)
                if item.id in seen_ids:
                    raise InvalidProjectInput(
                        f"Duplicate shot id {item.id!r}. Each shot needs a unique id, for example 'shot-01' and 'shot-02'."
                    )
                seen_ids.add(item.id)
                if item.order in seen_orders:
                    raise InvalidProjectInput(
                        f"Duplicate order {item.order} for shot {item.id!r}. Give each shot a unique order starting at 1."
                    )
                seen_orders.add(item.order)
                cleaned_prompt = _clean_prompt(item.prompt)
                duration = _check_duration(float(item.duration_seconds))
                missing = [character_id for character_id in item.character_ids if character_id not in known_characters]
                if missing:
                    raise InvalidProjectInput(
                        f"Unknown character id(s) {missing} in shot {item.id!r}. "
                        "Create each character with create_character first, or remove it from character_ids."
                    )

                existing = existing_by_id.get(item.id)
                same_media_inputs = (
                    existing is not None
                    and existing.prompt == cleaned_prompt
                    and existing.camera_preset == item.camera_preset
                    and existing.character_ids == list(item.character_ids)
                    and existing.duration_seconds == float(duration)
                )
                first_frame: str | None = None
                clip: str | None = None
                voice: str | None = None
                voice_text: str | None = None
                status = "planned"
                if same_media_inputs and existing is not None:
                    if existing.first_frame and resolve_inside(project_id, existing.first_frame).is_file():
                        first_frame = existing.first_frame
                    if existing.clip and resolve_inside(project_id, existing.clip).is_file():
                        clip = existing.clip
                    if first_frame and clip:
                        status = "animated"
                    elif first_frame:
                        status = "keyframe_ready"
                if (
                    existing is not None
                    and existing.voice
                    and existing.voice_text
                    and resolve_inside(project_id, existing.voice).is_file()
                ):
                    voice = existing.voice
                    voice_text = existing.voice_text
                new_shots.append(
                    Shot(
                        id=item.id,
                        order=item.order,
                        prompt=cleaned_prompt,
                        camera_preset=item.camera_preset,
                        character_ids=list(item.character_ids),
                        first_frame=first_frame,
                        clip=clip,
                        voice=voice,
                        voice_text=voice_text,
                        duration_seconds=float(duration),
                        status=status,
                    )
                )

            new_shots.sort(key=lambda shot: shot.order)
            save_shots(project_id, new_shots)
            estimate = estimate_cost_impl(project_id)
            return StoryboardResult(
                project_id=project_id,
                shots=new_shots,
                total_duration_seconds=sum(shot.duration_seconds for shot in new_shots),
                estimated_cost_usd=estimate.total_usd,
            )
        except ToolError:
            raise
        except (ProjectError, CostError) as exc:
            raise ToolError(str(exc)) from exc

    @mcp.tool
    def estimate_cost(
        project_id: Annotated[str, Field(description="Project ID from list_projects.")],
        shot_id: Annotated[str | None, Field(description="Price one shot. Omit to price the whole project.")] = None,
        duration_seconds: Annotated[
            int, Field(description="Clip length to price when the project has no shots yet. Use 5 or 10.")
        ] = 5,
        include_keyframe: Annotated[bool, Field(description="Include one keyframe per shot.")] = True,
        include_animation: Annotated[bool, Field(description="Include image-to-video for each shot.")] = True,
        include_voice: Annotated[bool, Field(description="Include a voice track line.")] = False,
        voice_characters: Annotated[
            int, Field(description="Number of narration characters to price when include_voice is true.")
        ] = 0,
        include_music: Annotated[bool, Field(description="Include one music track.")] = False,
        mode: Annotated[
            VideoMode | None,
            Field(description="Price a different mode than the project mode: draft, standard or high."),
        ] = None,
    ) -> CostEstimate:
        """Estimate the cost in USD of a shot or a whole project before spending money.

        Uses the prices in models.toml for the project mode (draft, standard or high) and counts money already spent plus estimates reserved by pending jobs.
        This tool submits nothing. If within_budget is false, reduce the scope or create a project with a higher limit.
        """
        try:
            return estimate_cost_impl(
                project_id=project_id,
                shot_id=shot_id,
                duration_seconds=float(duration_seconds),
                include_keyframe=include_keyframe,
                include_animation=include_animation,
                include_voice=include_voice,
                voice_characters=voice_characters,
                include_music=include_music,
                mode=mode,
            )
        except (ProjectError, CostError) as exc:
            raise ToolError(str(exc)) from exc

    @mcp.tool(output_schema=KeyframeResult.model_json_schema())
    async def generate_keyframe(
        project_id: Annotated[str, Field(description="Project ID from list_projects.")],
        shot_id: Annotated[str, Field(description="Shot ID, for example 'shot-01'. Reuse it in animate_shot.")],
        prompt: Annotated[str, Field(description="What the first frame shows. Add camera and lighting details.")],
        duration_seconds: Annotated[int, Field(description="Planned clip length: 5 or 10 seconds.")] = 5,
        camera_preset: Annotated[
            CameraPreset | None,
            Field(description="Camera preset for the shot. Omit to keep the storyboard preset, or use static for a locked-off camera."),
        ] = None,
        character_ids: Annotated[
            list[str] | None,
            Field(description="Character IDs whose reference images keep faces and outfits the same."),
        ] = None,
        regenerate: Annotated[
            bool,
            Field(description="Set true to pay for a new keyframe even if this exact input was generated before."),
        ] = False,
    ) -> ToolResult:
        """Generate the first frame of a shot, save it in the project, and return the image to view.

        Uses character reference images when character_ids is set. The shot's camera preset shapes the framing and later the camera move.
        Cost depends on the project mode: $0.15 per image in standard and high, $0.08 in draft.
        The same input is never submitted twice unless regenerate is true; a repeat returns the saved image.
        Next step: review the image with the user, then call animate_shot with the same shot_id.
        """
        try:
            project = get_project(project_id)
            validate_shot_id(shot_id)
            cleaned_prompt = _clean_prompt(prompt)
            duration = _check_duration(duration_seconds)
            existing_shot = get_shot(project_id, shot_id)
            resolved_camera: str = (
                camera_preset
                if camera_preset is not None
                else (existing_shot.camera_preset if existing_shot else "static")
            )
            char_ids = list(character_ids) if character_ids is not None else (
                existing_shot.character_ids if existing_shot else []
            )
            refs = _character_refs(project_id, char_ids)
            models = load_models()
            model_key = model_key_for(project.mode, "keyframe" if refs else "keyframe_text")
            if model_key not in models:
                raise CostError(
                    f"Model key {model_key!r} is missing from models.toml. Restore the default keyframe entries."
                )
            spec = models[model_key]
            resolution = spec.resolution or "1K"
            final_prompt = _compose_prompt(cleaned_prompt, resolved_camera, "keyframe", style=project.style)
            input_hash = jobs.hash_payload(
                {
                    "kind": "keyframe",
                    "endpoint": spec.endpoint,
                    "shot_id": shot_id,
                    "prompt": final_prompt,
                    "aspect_ratio": project.aspect_ratio,
                    "resolution": resolution,
                    "output_format": "png",
                    "num_images": 1,
                    "camera_preset": resolved_camera,
                    "references": [[character_id, digest] for character_id, _, digest in refs],
                }
            )
            provider = get_provider()
            existing_job = jobs.find_existing_job(project_id, "keyframe", input_hash)
            if existing_job is not None and not regenerate:
                job = await _wait_for_job(existing_job.id, provider)
                shot = get_shot(project_id, shot_id)
                if shot is None:
                    raise jobs.JobError(
                        f"Shot {shot_id!r} is missing from the storyboard. Call generate_keyframe with regenerate=True."
                    )
                return _keyframe_tool_result(project_id, shot, job, deduplicated=True, cost_usd=0.0)

            cost_usd = round(Decimal(str(spec.price_usd)), 4)
            jobs.ensure_budget(project, float(cost_usd))
            try:
                uploaded_urls = [await with_retry(lambda p=path: provider.upload(p)) for _, path, _ in refs]
            except Exception as exc:
                raise jobs.JobError(
                    f"Could not upload character reference images: {exc}. "
                    "Check the network and call generate_keyframe again. Nothing was submitted."
                ) from exc

            arguments = {
                "prompt": final_prompt,
                "aspect_ratio": project.aspect_ratio,
                "resolution": resolution,
                "output_format": "png",
                "num_images": 1,
            }
            if refs:
                arguments["image_urls"] = uploaded_urls

            shot = Shot(
                id=shot_id,
                order=existing_shot.order if existing_shot else next_shot_order(project_id),
                prompt=cleaned_prompt,
                camera_preset=resolved_camera,
                character_ids=char_ids,
                first_frame=None,
                clip=None,
                duration_seconds=float(duration),
                status="planned",
            )
            upsert_shot(project_id, shot)
            submitted, _ = await jobs.submit_job(
                project_id=project_id,
                job_type="keyframe",
                target_id=shot_id,
                endpoint=spec.endpoint,
                arguments=arguments,
                input_hash=input_hash,
                estimated_cost_usd=float(cost_usd),
                provider=provider,
                regenerate=True,
                project=project,
            )
            job = await _wait_for_job(submitted.id, provider)
            shot = get_shot(project_id, shot_id)
            if shot is None:
                raise jobs.JobError(
                    f"Shot {shot_id!r} disappeared from the storyboard. Call generate_keyframe with regenerate=True."
                )
            return _keyframe_tool_result(project_id, shot, job, deduplicated=False, cost_usd=float(cost_usd))
        except ToolError:
            raise
        except (ProjectError, CostError, jobs.JobError, ProviderError) as exc:
            raise ToolError(str(exc)) from exc

    @mcp.tool
    async def animate_shot(
        project_id: Annotated[str, Field(description="Project ID from list_projects.")],
        shot_id: Annotated[str, Field(description="Shot ID that already has a keyframe from generate_keyframe.")],
        regenerate: Annotated[
            bool,
            Field(description="Set true to pay for a new clip even if this exact input was animated before."),
        ] = False,
    ) -> AnimateResult:
        """Turn a shot keyframe into a video clip. Returns a job_id at once; it does not wait.

        Cost is $0.35 for a 5-second clip and $0.70 for 10 seconds with the default model.
        If the same input was submitted before, the old job is returned and no new paid request is made.
        Next step: call get_job with job_id about every 5 to 10 seconds until status is completed.
        """
        try:
            project = get_project(project_id)
            validate_shot_id(shot_id)
            shot = get_shot(project_id, shot_id)
            if shot is None:
                raise InvalidProjectInput(
                    f"Shot {shot_id!r} was not found in project {project_id!r}. "
                    "Call generate_keyframe with that shot_id first."
                )
            if not shot.first_frame:
                raise InvalidProjectInput(
                    f"Shot {shot_id!r} has no keyframe yet. Call generate_keyframe with that shot_id first."
                )
            keyframe_path = resolve_inside(project_id, shot.first_frame)
            if not keyframe_path.is_file():
                raise ProjectError(
                    f"Keyframe file {shot.first_frame!r} for shot {shot_id!r} is missing. "
                    "Call generate_keyframe with regenerate=True first."
                )
            duration = _check_duration(shot.duration_seconds)
            cleaned_prompt = _clean_prompt(shot.prompt)
            models = load_models()
            video_key = model_key_for(project.mode, "video")
            if video_key not in models:
                raise CostError(
                    f"Model key {video_key!r} is missing from models.toml. Restore the default video entries."
                )
            spec = models[video_key]
            motion_prompt = _compose_prompt(cleaned_prompt, shot.camera_preset, "motion")
            keyframe_digest = _file_digest(keyframe_path)
            input_hash = jobs.hash_payload(
                {
                    "kind": "animate",
                    "endpoint": spec.endpoint,
                    "shot_id": shot_id,
                    "prompt": motion_prompt,
                    "duration": str(duration),
                    "negative_prompt": DEFAULT_NEGATIVE_PROMPT,
                    "image_field": spec.image_field,
                    "options": spec.options,
                    "keyframe": keyframe_digest,
                }
            )
            provider = get_provider()
            existing_job = jobs.find_existing_job(project_id, "animate", input_hash)
            if existing_job is not None and not regenerate:
                return AnimateResult(
                    project_id=project_id,
                    job=existing_job,
                    deduplicated=True,
                    cost_usd=0.0,
                    next_step=(
                        f"Job {existing_job.id} was already submitted for these inputs and cost $0.00 now. "
                        f"Call get_job with job_id {existing_job.id!r} to track it. "
                        "Set regenerate=True only if you want to pay for a new clip."
                    ),
                )

            cost_usd = float(Decimal(str(spec.price_usd)) * Decimal(duration))
            cost_usd = round(cost_usd, 4)
            jobs.ensure_budget(project, cost_usd)
            try:
                image_url = await with_retry(lambda: provider.upload(keyframe_path))
            except Exception as exc:
                raise jobs.JobError(
                    f"Could not upload the keyframe for shot {shot_id!r}: {exc}. "
                    "Check the network and call animate_shot again. Nothing was submitted."
                ) from exc
            arguments: dict[str, object] = {
                "prompt": motion_prompt,
                spec.image_field: image_url,
                "duration": str(duration),
                "negative_prompt": DEFAULT_NEGATIVE_PROMPT,
            }
            arguments.update(spec.options)
            job, _ = await jobs.submit_job(
                project_id=project_id,
                job_type="animate",
                target_id=shot_id,
                endpoint=spec.endpoint,
                arguments=arguments,
                input_hash=input_hash,
                estimated_cost_usd=cost_usd,
                provider=provider,
                regenerate=True,
                project=project,
            )
            return AnimateResult(
                project_id=project_id,
                job=job,
                deduplicated=False,
                cost_usd=cost_usd,
                next_step=(
                    f"Job {job.id} is {job.status}. Call get_job with job_id {job.id!r} every 5 to 10 seconds. "
                    "Do not submit it again; get_job downloads the clip when it is ready."
                ),
            )
        except ToolError:
            raise
        except (ProjectError, CostError, jobs.JobError, ProviderError) as exc:
            raise ToolError(str(exc)) from exc

    @mcp.tool
    async def get_job(
        job_id: Annotated[str, Field(description="Job ID returned by animate_shot or generate_keyframe.")],
    ) -> Job:
        """Check one job and update it. Downloads the output file when the provider is done.

        Call this after a server restart with the saved job_id to resume a pending job using its saved provider request id.
        If the job is pending, call again later. If status is completed, output_path points to the saved file.
        """
        try:
            provider = get_provider()
            return await jobs.get_job(job_id, provider)
        except (ProjectError, jobs.JobError, ProviderError) as exc:
            raise ToolError(str(exc)) from exc

    @mcp.tool
    async def cancel_job(
        job_id: Annotated[str, Field(description="Job ID returned by animate_shot or generate_keyframe.")],
    ) -> Job:
        """Stop a pending job at the provider and release its reserved budget.

        If the clip is already running, the provider may still finish and charge it. Check with get_job.
        A completed job cannot be cancelled; use its output file or submit a new job with regenerate=True.
        """
        try:
            provider = get_provider()
            return await jobs.cancel_job(job_id, provider)
        except (ProjectError, jobs.JobError, ProviderError) as exc:
            raise ToolError(str(exc)) from exc

    @mcp.tool
    def compose_video(
        project_id: Annotated[str, Field(description="Project ID from list_projects.")],
        output_name: Annotated[
            str,
            Field(description="Name for the export files without folder or extension, for example 'final'."),
        ] = "final",
        burn_subtitles: Annotated[
            bool,
            Field(description="Burn subtitle text into the video. The SRT file is written either way."),
        ] = True,
        voice_volume: Annotated[float, Field(description="Voice volume, 1.0 is normal.", ge=0)] = 1.0,
        music_volume: Annotated[float, Field(description="Music volume, 0.25 is quiet background.", ge=0)] = 0.25,
    ) -> ComposeResult:
        """Join all shot clips in order, mix voice and music, add subtitles, and export the MP4 and SRT.

        Output size follows the project aspect ratio: 9:16 gives 1080x1920. Every shot needs a clip from animate_shot and get_job.
        Voice comes from generate_voice and is placed at each shot's start; music comes from add_music when present.
        Subtitles come from the voice text of each shot. FFmpeg runs locally, so this step costs $0.00.
        Next step: review the exported video and SRT with the user.
        """
        try:
            return compose_project(
                project_id=project_id,
                output_name=output_name,
                burn_subtitles=burn_subtitles,
                voice_volume=float(voice_volume),
                music_volume=float(music_volume),
            )
        except (ComposeError, ProjectError) as exc:
            raise ToolError(str(exc)) from exc
