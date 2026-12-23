from __future__ import annotations

import logging
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pydantic import Field

from openanimate import jobs
from openanimate.config import load_models
from openanimate.costs import CostError
from openanimate.models import Job, MusicResult, MusicTrack, VoiceResult
from openanimate.projects import (
    InvalidProjectInput,
    ProjectError,
    get_project,
    get_shot,
    load_music,
    project_dir,
    resolve_inside,
    save_music,
    upsert_shot,
    validate_shot_id,
)
from openanimate.presets import model_key_for
from openanimate.providers import get_provider
from openanimate.providers.base import Provider, ProviderError
from openanimate.tools.shots import _wait_for_job

logger = logging.getLogger(__name__)

MAX_VOICE_CHARS = 2000
DEFAULT_VOICE_ID = "Wise_Woman"
DEFAULT_LYRICS = "[Intro]\n[Instrumental]\n[Outro]"
TERMINAL_STATUSES = ("completed", "failed", "cancelled")
VoiceEmotion = Literal["happy", "sad", "angry", "fearful", "disgusted", "surprised", "neutral"]


def _clean_voice_text(text: str) -> str:
    if not isinstance(text, str) or not text.strip():
        raise InvalidProjectInput("Text must not be empty. Write the narration or dialogue line for this shot.")
    cleaned = text.strip()
    if len(cleaned) > MAX_VOICE_CHARS:
        raise InvalidProjectInput(
            f"Text is too long ({len(cleaned)} characters). Keep it at or below {MAX_VOICE_CHARS} characters per shot."
        )
    return cleaned


def _job_failure_hint(job: Job, tool_name: str) -> str:
    if job.status == "failed":
        return (
            f"Audio job {job.id} failed: {job.error or 'unknown provider error'}. "
            f"Call {tool_name} with regenerate=True to submit a new paid job."
        )
    if job.status == "cancelled":
        return f"Audio job {job.id} was cancelled. Call {tool_name} again to start a new one."
    return f"Audio job {job.id} is {job.status}. Call get_job with job_id {job.id!r} to check it later."


async def _voice_result(
    project_id: str,
    shot_id: str,
    job: Job,
    provider: Provider,
    deduplicated: bool,
    cost_usd: float,
) -> VoiceResult:
    if job.status != "completed":
        raise ToolError(_job_failure_hint(job, "generate_voice"))
    shot = get_shot(project_id, shot_id)
    if shot is None:
        raise ToolError(
            f"Shot {shot_id!r} is missing from the storyboard. Call save_storyboard again, then generate_voice."
        )
    if not shot.voice:
        raise ToolError(
            f"Voice job {job.id} completed but the shot has no voice file. "
            f"Call get_job with job_id {job.id!r} to refresh it, or generate_voice with regenerate=True."
        )
    audio_path = resolve_inside(project_id, shot.voice)
    if not audio_path.is_file():
        raise ToolError(
            f"Voice file {shot.voice!r} for shot {shot_id!r} is missing. "
            f"Call get_job with job_id {job.id!r} to refresh it, or generate_voice with regenerate=True."
        )
    return VoiceResult(
        project_id=project_id,
        shot=shot,
        job=job,
        audio_path=str(audio_path),
        deduplicated=deduplicated,
        cost_usd=cost_usd,
    )


async def _music_result(
    project_id: str,
    job: Job,
    prompt: str,
    deduplicated: bool,
    cost_usd: float,
) -> MusicResult:
    if job.status != "completed":
        raise ToolError(_job_failure_hint(job, "add_music"))
    music = load_music(project_id)
    if music is None or not music.path:
        raise ToolError(
            f"Music job {job.id} completed but no music track is recorded. "
            f"Call get_job with job_id {job.id!r} to refresh it, or add_music with regenerate=True."
        )
    audio_path = resolve_inside(project_id, music.path)
    if not audio_path.is_file():
        raise ToolError(
            f"Music file {music.path!r} is missing. "
            f"Call get_job with job_id {job.id!r} to refresh it, or add_music with regenerate=True."
        )
    if music.prompt != prompt:
        music = save_music(project_id, MusicTrack(path=music.path, prompt=prompt))
    return MusicResult(
        project_id=project_id,
        job=job,
        music=music,
        audio_path=str(audio_path),
        deduplicated=deduplicated,
        cost_usd=cost_usd,
    )


def register(mcp: FastMCP) -> None:
    @mcp.tool
    async def generate_voice(
        project_id: Annotated[str, Field(description="Project ID from list_projects.")],
        shot_id: Annotated[str, Field(description="Shot ID from save_storyboard that this line belongs to.")],
        text: Annotated[
            str,
            Field(description="Narration or dialogue line for this shot. It also becomes the subtitle text."),
        ],
        voice_id: Annotated[
            str,
            Field(description="Voice to use. MiniMax default is 'Wise_Woman'."),
        ] = DEFAULT_VOICE_ID,
        speed: Annotated[
            float,
            Field(description="Speech speed from 0.5 to 2.0.", ge=0.5, le=2.0),
        ] = 1.0,
        emotion: Annotated[
            VoiceEmotion | None,
            Field(description="Optional emotion for the delivery."),
        ] = None,
        regenerate: Annotated[
            bool,
            Field(description="Set true to pay for new audio even if this exact line was generated before."),
        ] = False,
    ) -> VoiceResult:
        """Generate narration or dialogue for one shot with MiniMax Speech and save it as MP3.

        Cost is $0.10 per 1,000 characters in standard and high mode, and $0.06 in draft mode (Speech 2.8 Turbo).
        The line is stored as the shot's subtitle text. The same input is never submitted twice unless regenerate is true.
        Next step: review the audio, add music with add_music, then call compose_video.
        """
        try:
            project = get_project(project_id)
            validate_shot_id(shot_id)
            shot = get_shot(project_id, shot_id)
            if shot is None:
                raise InvalidProjectInput(
                    f"Shot {shot_id!r} was not found in project {project_id!r}. "
                    "Call save_storyboard with that shot_id first."
                )
            cleaned = _clean_voice_text(text)
            clean_voice = voice_id.strip() if isinstance(voice_id, str) else ""
            if not clean_voice:
                raise InvalidProjectInput("voice_id must not be empty. Use the default 'Wise_Woman' or another voice id.")
            if not 0.5 <= float(speed) <= 2.0:
                raise InvalidProjectInput("speed must be between 0.5 and 2.0.")
            models = load_models()
            voice_key = model_key_for(project.mode, "voice")
            if voice_key not in models:
                raise CostError(
                    f"Model key {voice_key!r} is missing from models.toml. Restore the default voice entries."
                )
            spec = models[voice_key]
            voice_setting: dict[str, object] = {"voice_id": clean_voice, "speed": float(speed)}
            if emotion is not None:
                voice_setting["emotion"] = emotion
            arguments = {
                "prompt": cleaned,
                "output_format": "url",
                "voice_setting": voice_setting,
                "audio_setting": {
                    "format": "mp3",
                    "sample_rate": "44100",
                    "bitrate": "128000",
                    "channel": "1",
                },
            }
            input_hash = jobs.hash_payload(
                {
                    "kind": "voice",
                    "endpoint": spec.endpoint,
                    "shot_id": shot_id,
                    "text": cleaned,
                    "voice_setting": voice_setting,
                }
            )
            provider = get_provider()
            existing_job = jobs.find_existing_job(project_id, "voice", input_hash)
            if existing_job is not None and not regenerate:
                job = await _wait_for_job(existing_job.id, provider)
                return await _voice_result(project_id, shot_id, job, provider, deduplicated=True, cost_usd=0.0)

            cost_usd = round(Decimal(str(spec.price_usd)) * Decimal(len(cleaned)) / Decimal(1000), 4)
            jobs.ensure_budget(project, float(cost_usd))
            upsert_shot(project_id, shot.model_copy(update={"voice_text": cleaned, "voice": None}))
            submitted, _ = await jobs.submit_job(
                project_id=project_id,
                job_type="voice",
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
            return await _voice_result(project_id, shot_id, job, provider, deduplicated=False, cost_usd=float(cost_usd))
        except ToolError:
            raise
        except (ProjectError, CostError, jobs.JobError, ProviderError) as exc:
            raise ToolError(str(exc)) from exc

    @mcp.tool
    async def add_music(
        project_id: Annotated[str, Field(description="Project ID from list_projects.")],
        prompt: Annotated[
            str,
            Field(description="Music style, mood and instruments, from 10 to 2000 characters."),
        ],
        lyrics_prompt: Annotated[
            str | None,
            Field(description="Lyrics with [Verse] or [Chorus] tags, or omit for an instrumental track."),
        ] = None,
        regenerate: Annotated[
            bool,
            Field(description="Set true to pay for a new track even if this exact prompt was used before."),
        ] = False,
    ) -> MusicResult:
        """Generate one background music track with MiniMax Music v2 and save it as audio/music.mp3.

        Cost is $0.03 per generation. The model requires lyrics, so when lyrics_prompt is omitted OpenAnimate sends
        a short instrumental tag set. The same prompt is never submitted twice unless regenerate is true.
        Next step: call compose_video to join the clips, mix voice and music, and export the MP4 and SRT.
        """
        try:
            project = get_project(project_id)
            if not isinstance(prompt, str) or len(prompt.strip()) < 10:
                raise InvalidProjectInput(
                    "Music prompt must have at least 10 characters. Describe style, mood and instruments."
                )
            clean_prompt = prompt.strip()
            if len(clean_prompt) > 2000:
                raise InvalidProjectInput(
                    f"Music prompt is too long ({len(clean_prompt)} characters). Keep it at or below 2000 characters."
                )
            lyrics = lyrics_prompt.strip() if isinstance(lyrics_prompt, str) and lyrics_prompt.strip() else DEFAULT_LYRICS
            if len(lyrics) < 10:
                raise InvalidProjectInput("lyrics_prompt must have at least 10 characters. Omit it for an instrumental.")
            if len(lyrics) > 3000:
                raise InvalidProjectInput(
                    f"lyrics_prompt is too long ({len(lyrics)} characters). Keep it at or below 3000 characters."
                )
            models = load_models()
            music_key = model_key_for(project.mode, "music")
            if music_key not in models:
                raise CostError(
                    f"Model key {music_key!r} is missing from models.toml. Restore the default music entry."
                )
            spec = models[music_key]
            arguments = {"prompt": clean_prompt, "lyrics_prompt": lyrics}
            input_hash = jobs.hash_payload(
                {
                    "kind": "music",
                    "endpoint": spec.endpoint,
                    "prompt": clean_prompt,
                    "lyrics_prompt": lyrics,
                }
            )
            provider = get_provider()
            existing_job = jobs.find_existing_job(project_id, "music", input_hash)
            if existing_job is not None and not regenerate:
                job = await _wait_for_job(existing_job.id, provider)
                return await _music_result(project_id, job, clean_prompt, deduplicated=True, cost_usd=0.0)

            cost_usd = round(Decimal(str(spec.price_usd)), 4)
            jobs.ensure_budget(project, float(cost_usd))
            submitted, _ = await jobs.submit_job(
                project_id=project_id,
                job_type="music",
                target_id="music",
                endpoint=spec.endpoint,
                arguments=arguments,
                input_hash=input_hash,
                estimated_cost_usd=float(cost_usd),
                provider=provider,
                regenerate=True,
                project=project,
            )
            job = await _wait_for_job(submitted.id, provider)
            return await _music_result(project_id, job, clean_prompt, deduplicated=False, cost_usd=float(cost_usd))
        except ToolError:
            raise
        except (ProjectError, CostError, jobs.JobError, ProviderError) as exc:
            raise ToolError(str(exc)) from exc
