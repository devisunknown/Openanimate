from __future__ import annotations

import hashlib
import json
import logging
import os
import uuid
from datetime import datetime, timezone
from typing import Any

from openanimate.costs import ACTIVE_JOB_STATUSES, TERMINAL_JOB_STATUSES
from openanimate.db import connect
from openanimate.models import Job, MusicTrack, Project, Shot
from openanimate.projects import (
    ProjectError,
    get_character,
    get_project,
    load_shots,
    project_dir,
    resolve_inside,
    save_character,
    save_music,
    save_shots,
)
from openanimate.providers.base import Provider, ProviderError, with_retry

logger = logging.getLogger(__name__)

KEYFRAME_EXT = "png"
CLIP_EXT = "mp4"


class JobError(Exception):
    pass


class JobNotFound(JobError):
    pass


class BudgetExceeded(JobError):
    pass


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def hash_payload(payload: dict[str, Any]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _row_to_job(row: Any) -> Job:
    return Job(
        id=row["id"],
        project_id=row["project_id"],
        type=row["type"],
        provider_request_id=row["provider_request_id"],
        input_hash=row["input_hash"],
        status=row["status"],
        estimated_cost_usd=row["estimated_cost_usd"],
        output_path=row["output_path"],
        error=row["error"],
        endpoint=row["endpoint"],
        target_id=row["target_id"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def public_job(job: Job) -> Job:
    if not job.output_path or os.path.isabs(job.output_path):
        return job
    absolute_path = str(project_dir(job.project_id) / job.output_path)
    return job.model_copy(update={"output_path": absolute_path})


def _load_row(conn: Any, job_id: str) -> Any:
    row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if row is None:
        raise JobNotFound(
            f"Job {job_id!r} was not found. Use the job_id returned by animate_shot or generate_keyframe."
        )
    return row


def load_job(job_id: str) -> Job:
    conn = connect()
    try:
        return public_job(_row_to_job(_load_row(conn, job_id)))
    finally:
        conn.close()


def _update_job(conn: Any, job_id: str, **fields: Any) -> Job:
    fields["updated_at"] = _now_iso()
    assignments = ", ".join(f"{name} = ?" for name in fields)
    conn.execute(f"UPDATE jobs SET {assignments} WHERE id = ?", (*fields.values(), job_id))
    conn.commit()
    return _row_to_job(_load_row(conn, job_id))


def find_existing_job(project_id: str, job_type: str, input_hash: str) -> Job | None:
    conn = connect()
    try:
        row = conn.execute(
            """
            SELECT * FROM jobs
            WHERE project_id = ? AND type = ? AND input_hash = ?
            ORDER BY created_at DESC, rowid DESC
            LIMIT 1
            """,
            (project_id, job_type, input_hash),
        ).fetchone()
        return public_job(_row_to_job(row)) if row is not None else None
    finally:
        conn.close()


def budget_state(project_id: str) -> tuple[float, float]:
    conn = connect()
    try:
        spent_row = conn.execute(
            "SELECT COALESCE(SUM(amount_usd), 0) AS total FROM spending WHERE project_id = ?",
            (project_id,),
        ).fetchone()
        placeholders = ", ".join("?" for _ in ACTIVE_JOB_STATUSES)
        reserved_row = conn.execute(
            f"SELECT COALESCE(SUM(estimated_cost_usd), 0) AS total FROM jobs WHERE project_id = ? AND status IN ({placeholders})",
            (project_id, *ACTIVE_JOB_STATUSES),
        ).fetchone()
        return round(float(spent_row["total"]), 4), round(float(reserved_row["total"]), 4)
    finally:
        conn.close()


def ensure_budget(project: Project, estimated_cost_usd: float) -> None:
    spent, reserved = budget_state(project.id)
    remaining = project.spending_limit_usd - spent - reserved
    if estimated_cost_usd > remaining + 1e-6:
        raise BudgetExceeded(
            f"Budget refused: this step needs ${estimated_cost_usd:.2f} but project {project.id!r} has "
            f"${max(remaining, 0.0):.2f} left (${spent:.2f} spent + ${reserved:.2f} reserved by pending jobs "
            f"of ${project.spending_limit_usd:.2f} limit). Nothing was submitted. Lower the cost (for example a "
            "shorter clip, or fewer shots), or create a new project with a higher spending_limit_usd."
        )


def _create_job(
    project_id: str,
    job_type: str,
    target_id: str,
    endpoint: str,
    input_hash: str,
    estimated_cost_usd: float,
) -> Job:
    conn = connect()
    try:
        job_id = f"job_{uuid.uuid4().hex[:12]}"
        now = _now_iso()
        conn.execute(
            """
            INSERT INTO jobs (
                id, project_id, type, provider_request_id, input_hash, status,
                estimated_cost_usd, output_path, error, endpoint, target_id, created_at, updated_at
            ) VALUES (?, ?, ?, NULL, ?, 'queued', ?, NULL, NULL, ?, ?, ?, ?)
            """,
            (
                job_id,
                project_id,
                job_type,
                input_hash,
                estimated_cost_usd,
                endpoint,
                target_id,
                now,
                now,
            ),
        )
        conn.commit()
        return _row_to_job(_load_row(conn, job_id))
    finally:
        conn.close()


async def submit_job(
    *,
    project_id: str,
    job_type: str,
    target_id: str,
    endpoint: str,
    arguments: dict[str, Any],
    input_hash: str,
    estimated_cost_usd: float,
    provider: Provider,
    regenerate: bool = False,
    project: Project | None = None,
) -> tuple[Job, bool]:
    if not regenerate:
        existing = find_existing_job(project_id, job_type, input_hash)
        if existing is not None:
            return existing, False

    project_record = project or get_project(project_id)
    ensure_budget(project_record, estimated_cost_usd)
    job = _create_job(project_id, job_type, target_id, endpoint, input_hash, estimated_cost_usd)

    try:
        request_id = await provider.submit(endpoint, arguments)
    except Exception as exc:
        message = (
            f"Submission failed: {exc}. OpenAnimate did not retry the submit to avoid a double charge. "
            "Check the fal dashboard before using regenerate=True to submit again."
        )
        conn = connect()
        try:
            failed = _update_job(conn, job.id, status="failed", error=message)
        finally:
            conn.close()
        logger.error("Job %s submit failed: %s", job.id, exc)
        raise JobError(f"Job {job.id} could not be submitted. {message}") from exc

    conn = connect()
    try:
        submitted = _update_job(conn, job.id, provider_request_id=request_id, status="submitted")
    finally:
        conn.close()
    logger.info("Submitted %s job %s as provider request %s", job_type, job.id, request_id)
    return public_job(submitted), True


def _extract_output_urls(job_type: str, result: dict[str, Any]) -> list[str]:
    try:
        if job_type == "keyframe":
            images = result.get("images") or []
            if images and isinstance(images[0], dict) and images[0].get("url"):
                return [images[0]["url"]]
            return []
        if job_type == "character":
            images = result.get("images") or []
            urls = [item["url"] for item in images if isinstance(item, dict) and item.get("url")]
            return urls
        if job_type == "animate":
            video = result.get("video")
            if isinstance(video, dict) and video.get("url"):
                return [video["url"]]
            return []
        if job_type in ("voice", "music"):
            audio = result.get("audio")
            if isinstance(audio, dict) and audio.get("url"):
                return [audio["url"]]
            return []
    except (AttributeError, TypeError, IndexError, KeyError):
        return []
    return []


def _destination_relative(job_type: str, target_id: str, index: int = 0) -> str:
    if job_type == "keyframe":
        return f"shots/{target_id}_keyframe.png"
    if job_type == "animate":
        return f"shots/{target_id}_clip.mp4"
    if job_type == "character":
        return f"characters/{target_id}_ref_{index + 1}.png"
    if job_type == "voice":
        return f"audio/{target_id}_voice.mp3"
    if job_type == "music":
        return "audio/music.mp3"
    raise JobError(f"Unsupported job type {job_type!r}. Regenerate the job with a supported tool.")


def _apply_job_output(project_id: str, job: Job, output_rels: list[str]) -> None:
    if job.type == "character":
        try:
            character = get_character(project_id, job.target_id or "")
        except ProjectError as exc:
            logger.warning("Could not update character for job %s: %s", job.id, exc)
            return
        if character is None:
            logger.warning("Job %s finished but character %r was not found", job.id, job.target_id)
            return
        try:
            save_character(project_id, character.model_copy(update={"reference_images": list(output_rels)}))
        except (OSError, ProjectError) as exc:
            logger.warning("Could not save character update for job %s: %s", job.id, exc)
        return

    if not output_rels:
        return
    output_rel = output_rels[0]
    if job.type == "music":
        try:
            save_music(project_id, MusicTrack(path=output_rel))
        except (OSError, ProjectError) as exc:
            logger.warning("Could not save music manifest for job %s: %s", job.id, exc)
        return
    try:
        shots = load_shots(project_id)
    except ProjectError as exc:
        logger.warning("Could not update shot for job %s: %s", job.id, exc)
        return
    changed = False
    updated: list[Shot] = []
    for shot in shots:
        if shot.id != job.target_id:
            updated.append(shot)
            continue
        changed = True
        if job.type == "keyframe":
            updated.append(
                shot.model_copy(update={"first_frame": output_rel, "clip": None, "status": "keyframe_ready"})
            )
        elif job.type == "animate":
            updated.append(shot.model_copy(update={"clip": output_rel, "status": "animated"}))
        elif job.type == "voice":
            updated.append(shot.model_copy(update={"voice": output_rel}))
        else:
            updated.append(shot)
    if not changed:
        logger.warning("Job %s finished but shot %r was not found in the storyboard", job.id, job.target_id)
        return
    try:
        save_shots(project_id, updated)
    except (OSError, ProjectError) as exc:
        logger.warning("Could not save shot update for job %s: %s", job.id, exc)


async def refresh_job(job_id: str, provider: Provider) -> Job:
    conn = connect()
    try:
        job = _row_to_job(_load_row(conn, job_id))
        if job.status in TERMINAL_JOB_STATUSES:
            return public_job(job)

        if not job.provider_request_id:
            failed = _update_job(
                conn,
                job_id,
                status="failed",
                error=(
                    "Job stopped before a provider request id was saved, so nothing was charged. "
                    "Call the tool again with regenerate=True if you still want this generation."
                ),
            )
            return public_job(failed)

        if not job.endpoint:
            failed = _update_job(
                conn,
                job_id,
                status="failed",
                error="Job has no saved endpoint. Call the tool again with regenerate=True.",
            )
            return public_job(failed)

        try:
            status = await with_retry(lambda: provider.status(job.endpoint, job.provider_request_id))
        except Exception as exc:
            raise JobError(
                f"Could not check job {job.id} status: {exc}. The job is still {job.status}. "
                f"Call get_job with job_id {job.id!r} again later. No new request was submitted."
            ) from exc

        if status in ("queued", "submitted", "in_progress"):
            if status != job.status:
                job = _update_job(conn, job_id, status=status)
            return public_job(job)

        if status == "cancelled":
            return public_job(_update_job(conn, job_id, status="cancelled"))

        if status == "failed":
            error_message = job.error or "The provider reported that the job failed."
            try:
                await with_retry(lambda: provider.result(job.endpoint, job.provider_request_id))
            except ProviderError as exc:
                error_message = str(exc)
            except Exception:
                pass
            return public_job(_update_job(conn, job_id, status="failed", error=error_message))

        if job.type not in ("keyframe", "animate", "character", "voice", "music"):
            failed = _update_job(
                conn,
                job_id,
                status="failed",
                error=f"Unsupported job type {job.type!r}. Regenerate the job with a supported tool.",
            )
            return public_job(failed)

        if not job.target_id:
            failed = _update_job(
                conn,
                job_id,
                status="failed",
                error="Job has no target shot id. Call the tool again with regenerate=True.",
            )
            return public_job(failed)

        try:
            result = await with_retry(lambda: provider.result(job.endpoint, job.provider_request_id))
        except ProviderError as exc:
            return public_job(_update_job(conn, job_id, status="failed", error=str(exc)))
        except Exception as exc:
            raise JobError(
                f"Could not fetch the result for job {job.id}: {exc}. The job is still in progress from your side. "
                f"Call get_job with job_id {job.id!r} again later. No new request was submitted."
            ) from exc

        output_urls = _extract_output_urls(job.type, result)
        if not output_urls:
            return public_job(
                _update_job(
                    conn,
                    job_id,
                    status="failed",
                    error="The provider result had no output URL. Call the tool again with regenerate=True.",
                )
            )

        output_rels: list[str] = []
        for index, output_url in enumerate(output_urls):
            output_rel = _destination_relative(job.type, job.target_id, index)
            destination = resolve_inside(job.project_id, output_rel)
            try:
                await with_retry(lambda url=output_url, dest=destination: provider.download(url, dest))
            except Exception as exc:
                logger.warning("Download failed for job %s: %s", job.id, exc)
                message = (
                    f"Generation finished, but the file download failed: {exc}. "
                    f"Call get_job with job_id {job.id!r} again to retry the download. Do not submit a new job."
                )
                return public_job(_update_job(conn, job_id, error=message))
            output_rels.append(output_rel)

        completed = _update_job(
            conn,
            job_id,
            status="completed",
            output_path=output_rels[0],
            error=None,
        )
        conn.execute(
            "INSERT INTO spending (project_id, job_id, amount_usd, created_at) VALUES (?, ?, ?, ?)",
            (job.project_id, job.id, job.estimated_cost_usd, _now_iso()),
        )
        conn.commit()
        _apply_job_output(job.project_id, completed, output_rels)
        logger.info("Completed job %s, saved %s", job.id, ", ".join(output_rels))
        return public_job(completed)
    finally:
        conn.close()


async def get_job(job_id: str, provider: Provider) -> Job:
    return await refresh_job(job_id, provider)


async def cancel_job(job_id: str, provider: Provider) -> Job:
    conn = connect()
    try:
        job = _row_to_job(_load_row(conn, job_id))
        if job.status in TERMINAL_JOB_STATUSES:
            if job.status == "completed":
                raise JobError(
                    f"Job {job.id} is already completed and cannot be cancelled. Use its output file, "
                    "or submit a new generation with regenerate=True."
                )
            return public_job(job)
        if job.provider_request_id and job.endpoint:
            try:
                await with_retry(lambda: provider.cancel(job.endpoint, job.provider_request_id))
            except ProviderError as exc:
                raise JobError(
                    f"Could not cancel job {job.id}: {exc}. Call get_job with job_id {job.id!r} to check "
                    "whether it already finished."
                ) from exc
            except Exception as exc:
                raise JobError(
                    f"Could not reach the provider to cancel job {job.id}: {exc}. "
                    f"Call cancel_job with job_id {job.id!r} again later. No new request was submitted."
                ) from exc
        cancelled = _update_job(conn, job_id, status="cancelled")
        logger.info("Cancelled job %s", job_id)
        return public_job(cancelled)
    finally:
        conn.close()
