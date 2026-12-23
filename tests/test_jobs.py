from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from openanimate import costs, db, jobs, projects
from openanimate.models import Job, Shot
from openanimate.providers.mock import MockProvider

IMAGE_ENDPOINT = "fal-ai/nano-banana-pro"
VIDEO_ENDPOINT = "fal-ai/kling-video/v2.5-turbo/pro/image-to-video"


def _project(limit: float = 10.0) -> str:
    return projects.create_project(title="Jobs Test", style="ink", spending_limit_usd=limit).id


def _add_shot(project_id: str, shot_id: str = "shot-01", first_frame: str | None = None) -> None:
    projects.upsert_shot(
        project_id,
        Shot(
            id=shot_id,
            order=1,
            prompt="A fox walks in a garden",
            duration_seconds=5,
            first_frame=first_frame,
        ),
    )


def _job_count() -> int:
    conn = db.connect()
    try:
        return conn.execute("SELECT COUNT(*) AS total FROM jobs").fetchone()["total"]
    finally:
        conn.close()


async def test_submit_persists_request_id_and_reserves_budget() -> None:
    project_id = _project()
    provider = MockProvider(polls_until_complete=100)
    job, created = await jobs.submit_job(
        project_id=project_id,
        job_type="keyframe",
        target_id="shot-01",
        endpoint=IMAGE_ENDPOINT,
        arguments={"prompt": "a fox"},
        input_hash=jobs.hash_payload({"prompt": "a fox"}),
        estimated_cost_usd=0.15,
        provider=provider,
    )
    assert created is True
    assert job.status == "submitted"
    assert job.provider_request_id is not None
    assert job.provider_request_id in provider.requests
    stored = jobs.load_job(job.id)
    assert stored.provider_request_id == job.provider_request_id
    assert jobs.budget_state(project_id) == (0.0, 0.15)

    duplicate, duplicate_created = await jobs.submit_job(
        project_id=project_id,
        job_type="keyframe",
        target_id="shot-01",
        endpoint=IMAGE_ENDPOINT,
        arguments={"prompt": "a fox"},
        input_hash=jobs.hash_payload({"prompt": "a fox"}),
        estimated_cost_usd=0.15,
        provider=provider,
    )
    assert duplicate_created is False
    assert duplicate.id == job.id
    assert len(provider.requests) == 1

    regenerated, regenerated_created = await jobs.submit_job(
        project_id=project_id,
        job_type="keyframe",
        target_id="shot-01",
        endpoint=IMAGE_ENDPOINT,
        arguments={"prompt": "a fox"},
        input_hash=jobs.hash_payload({"prompt": "a fox"}),
        estimated_cost_usd=0.15,
        provider=provider,
        regenerate=True,
    )
    assert regenerated_created is True
    assert regenerated.id != job.id
    assert len(provider.requests) == 2
    assert jobs.budget_state(project_id) == (0.0, 0.3)


async def test_budget_refusal_blocks_before_submit() -> None:
    project_id = _project(limit=0.3)
    provider = MockProvider()
    first, _ = await jobs.submit_job(
        project_id=project_id,
        job_type="keyframe",
        target_id="shot-01",
        endpoint=IMAGE_ENDPOINT,
        arguments={"prompt": "a fox"},
        input_hash="hash-keyframe",
        estimated_cost_usd=0.15,
        provider=provider,
    )
    with pytest.raises(jobs.BudgetExceeded, match="Nothing was submitted"):
        await jobs.submit_job(
            project_id=project_id,
            job_type="animate",
            target_id="shot-01",
            endpoint=VIDEO_ENDPOINT,
            arguments={"prompt": "a fox"},
            input_hash="hash-video",
            estimated_cost_usd=0.35,
            provider=provider,
        )
    assert len(provider.requests) == 1
    assert _job_count() == 1
    assert jobs.budget_state(project_id) == (0.0, 0.15)
    assert first.id != ""


async def test_refresh_completes_downloads_updates_shot_and_records_spending() -> None:
    project_id = _project()
    _add_shot(project_id)
    provider = MockProvider()

    keyframe_job, _ = await jobs.submit_job(
        project_id=project_id,
        job_type="keyframe",
        target_id="shot-01",
        endpoint=IMAGE_ENDPOINT,
        arguments={"prompt": "a fox"},
        input_hash="hash-keyframe",
        estimated_cost_usd=0.15,
        provider=provider,
    )
    completed = await jobs.get_job(keyframe_job.id, provider)
    assert completed.status == "completed"
    assert completed.output_path is not None
    assert Path(completed.output_path).is_file()
    assert Path(completed.output_path).read_bytes().startswith(b"\x89PNG")
    shot = projects.get_shot(project_id, "shot-01")
    assert shot is not None
    assert shot.first_frame == "shots/shot-01_keyframe.png"
    assert shot.status == "keyframe_ready"
    assert jobs.budget_state(project_id) == (0.15, 0.0)

    again = await jobs.get_job(keyframe_job.id, provider)
    assert again.status == "completed"
    assert jobs.budget_state(project_id) == (0.15, 0.0)

    animate_job, _ = await jobs.submit_job(
        project_id=project_id,
        job_type="animate",
        target_id="shot-01",
        endpoint=VIDEO_ENDPOINT,
        arguments={"prompt": "a fox"},
        input_hash="hash-video",
        estimated_cost_usd=0.35,
        provider=provider,
    )
    finished = await jobs.get_job(animate_job.id, provider)
    assert finished.status == "completed"
    assert Path(finished.output_path).read_bytes() == b"openanimate-mock-video"
    shot = projects.get_shot(project_id, "shot-01")
    assert shot is not None
    assert shot.clip == "shots/shot-01_clip.mp4"
    assert shot.status == "animated"
    spent, reserved = jobs.budget_state(project_id)
    assert spent == 0.5
    assert reserved == 0.0
    estimate = costs.estimate_cost(project_id)
    assert estimate.spent_usd == 0.5
    assert estimate.remaining_usd == 9.5


async def test_pending_job_resumes_after_restart() -> None:
    project_id = _project()
    _add_shot(project_id, first_frame="shots/shot-01_keyframe.png")
    project_path = projects.resolve_inside(project_id, "shots/shot-01_keyframe.png")
    project_path.write_bytes(b"fake keyframe")
    store: dict = {}
    provider_before = MockProvider(store=store, polls_until_complete=1000)
    job, _ = await jobs.submit_job(
        project_id=project_id,
        job_type="animate",
        target_id="shot-01",
        endpoint=VIDEO_ENDPOINT,
        arguments={"prompt": "a fox"},
        input_hash="hash-video",
        estimated_cost_usd=0.35,
        provider=provider_before,
    )
    request_id = job.provider_request_id
    assert request_id is not None

    provider_after = MockProvider(store=store)
    resumed = await jobs.get_job(job.id, provider_after)
    assert resumed.status == "in_progress"
    assert resumed.provider_request_id == request_id
    assert Path(project_path).exists()
    assert not projects.resolve_inside(project_id, "shots/shot-01_clip.mp4").exists()

    store[request_id]["status"] = "completed"
    finished = await jobs.get_job(job.id, provider_after)
    assert finished.status == "completed"
    assert Path(finished.output_path).read_bytes() == b"openanimate-mock-video"
    assert len(store) == 1
    assert jobs.budget_state(project_id) == (0.35, 0.0)
    shot = projects.get_shot(project_id, "shot-01")
    assert shot is not None
    assert shot.status == "animated"


async def test_cancel_job_releases_reserved_budget_and_completed_job_refuses_cancel() -> None:
    project_id = _project(limit=0.5)
    provider = MockProvider(polls_until_complete=100)
    job, _ = await jobs.submit_job(
        project_id=project_id,
        job_type="animate",
        target_id="shot-01",
        endpoint=VIDEO_ENDPOINT,
        arguments={"prompt": "a fox"},
        input_hash="hash-video",
        estimated_cost_usd=0.35,
        provider=provider,
    )
    cancelled = await jobs.cancel_job(job.id, provider)
    assert cancelled.status == "cancelled"
    assert jobs.budget_state(project_id) == (0.0, 0.0)
    again = await jobs.cancel_job(job.id, provider)
    assert again.status == "cancelled"

    completed_provider = MockProvider()
    done, _ = await jobs.submit_job(
        project_id=project_id,
        job_type="keyframe",
        target_id="shot-01",
        endpoint=IMAGE_ENDPOINT,
        arguments={"prompt": "done"},
        input_hash="hash-done",
        estimated_cost_usd=0.15,
        provider=completed_provider,
    )
    await jobs.get_job(done.id, completed_provider)
    with pytest.raises(jobs.JobError, match="already completed"):
        await jobs.cancel_job(done.id, completed_provider)


async def test_failed_job_is_marked_failed_without_spending() -> None:
    project_id = _project()
    provider = MockProvider(polls_until_complete=100)
    job, _ = await jobs.submit_job(
        project_id=project_id,
        job_type="animate",
        target_id="shot-01",
        endpoint=VIDEO_ENDPOINT,
        arguments={"prompt": "a fox"},
        input_hash="hash-video",
        estimated_cost_usd=0.35,
        provider=provider,
    )
    provider.fail(job.provider_request_id, "content policy blocked this request")
    failed = await jobs.get_job(job.id, provider)
    assert failed.status == "failed"
    assert failed.error is not None
    assert "content policy" in failed.error
    assert jobs.budget_state(project_id) == (0.0, 0.0)


async def test_transient_status_errors_are_retried_without_new_submit(monkeypatch) -> None:
    project_id = _project()
    provider = MockProvider(polls_until_complete=100)
    job, _ = await jobs.submit_job(
        project_id=project_id,
        job_type="keyframe",
        target_id="shot-01",
        endpoint=IMAGE_ENDPOINT,
        arguments={"prompt": "a fox"},
        input_hash="hash-keyframe",
        estimated_cost_usd=0.15,
        provider=provider,
    )
    provider.complete(job.provider_request_id)
    real_status = provider.status
    calls = {"status": 0}

    async def flaky_status(endpoint: str, request_id: str):
        calls["status"] += 1
        if calls["status"] <= 2:
            raise httpx.ConnectError("temporary network failure")
        return await real_status(endpoint, request_id)

    provider.status = flaky_status  # type: ignore[method-assign]
    completed = await jobs.get_job(job.id, provider)
    assert completed.status == "completed"
    assert calls["status"] == 3
    assert len(provider.requests) == 1


async def test_submit_is_not_retried_on_transient_error() -> None:
    project_id = _project()
    provider = MockProvider()
    calls = {"submit": 0}

    async def failing_submit(endpoint: str, arguments: dict):
        calls["submit"] += 1
        raise httpx.ConnectError("network dropped during submit")

    provider.submit = failing_submit  # type: ignore[method-assign]
    with pytest.raises(jobs.JobError, match="did not retry the submit"):
        await jobs.submit_job(
            project_id=project_id,
            job_type="keyframe",
            target_id="shot-01",
            endpoint=IMAGE_ENDPOINT,
            arguments={"prompt": "a fox"},
            input_hash="hash-keyframe",
            estimated_cost_usd=0.15,
            provider=provider,
        )
    assert calls["submit"] == 1
    assert _job_count() == 1
    stored = jobs.load_job(jobs.find_existing_job(project_id, "keyframe", "hash-keyframe").id)
    assert isinstance(stored, Job)
    assert stored.status == "failed"
    assert stored.error is not None
    assert "Check the fal dashboard" in stored.error
    assert jobs.budget_state(project_id) == (0.0, 0.0)


async def test_queued_job_without_request_id_is_marked_failed() -> None:
    project_id = _project()
    job = await _insert_stuck_job(project_id)
    provider = MockProvider()
    result = await jobs.get_job(job.id, provider)
    assert result.status == "failed"
    assert result.error is not None
    assert "nothing was charged" in result.error.lower()
    assert jobs.budget_state(project_id) == (0.0, 0.0)


async def _insert_stuck_job(project_id: str) -> Job:
    conn = db.connect()
    try:
        now = "2026-01-01T00:00:00+00:00"
        conn.execute(
            """
            INSERT INTO jobs (
                id, project_id, type, provider_request_id, input_hash, status,
                estimated_cost_usd, output_path, error, endpoint, target_id, created_at, updated_at
            ) VALUES (?, ?, ?, NULL, ?, 'queued', ?, NULL, NULL, ?, ?, ?, ?)
            """,
            ("job_stuck", project_id, "animate", "hash-stuck", 0.35, VIDEO_ENDPOINT, "shot-01", now, now),
        )
        conn.commit()
    finally:
        conn.close()
    return jobs.load_job("job_stuck")
