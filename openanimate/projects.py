from __future__ import annotations

import json
import logging
import math
import os
import re
import unicodedata
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from openanimate import presets
from openanimate.config import get_home
from openanimate.models import Character, MusicTrack, Project, Shot

logger = logging.getLogger(__name__)

ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
SHOT_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
CHARACTER_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
PROJECT_SUBDIRS = ("characters", "shots", "audio", "exports")
MAX_TITLE_LENGTH = 120


class ProjectError(Exception):
    pass


class ProjectNotFound(ProjectError):
    pass


class InvalidProjectInput(ProjectError):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _slugify(title: str) -> str:
    normalized = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", normalized.lower()).strip("-")
    slug = slug[:32].strip("-")
    return slug or "project"


def base_dir(home: Path | None = None) -> Path:
    return (home or get_home()).expanduser().resolve()


def project_dir(project_id: str, home: Path | None = None) -> Path:
    if not isinstance(project_id, str) or not ID_PATTERN.match(project_id):
        raise InvalidProjectInput(
            f"Invalid project id {project_id!r}. Use IDs from list_projects, for example 'my-short-a1b2c3'."
        )
    base = base_dir(home)
    path = (base / project_id).resolve()
    if path.parent != base:
        raise InvalidProjectInput(
            f"Project id {project_id!r} points outside the OpenAnimate folder. Use list_projects to see valid IDs."
        )
    return path


def validate_shot_id(shot_id: str) -> str:
    if not isinstance(shot_id, str) or not SHOT_ID_PATTERN.match(shot_id):
        raise InvalidProjectInput(
            f"Invalid shot id {shot_id!r}. Use lowercase letters, digits, '-' or '_', for example 'shot-01'."
        )
    return shot_id


def validate_character_id(character_id: str) -> str:
    if not isinstance(character_id, str) or not CHARACTER_ID_PATTERN.match(character_id):
        raise InvalidProjectInput(
            f"Invalid character id {character_id!r}. Use lowercase letters, digits, '-' or '_', for example 'hero'."
        )
    return character_id


def resolve_inside(project_id: str, relative_path: str | Path, home: Path | None = None) -> Path:
    root = project_dir(project_id, home)
    candidate = (root / relative_path).resolve()
    if candidate != root and root not in candidate.parents:
        raise InvalidProjectInput(
            f"Path {relative_path!r} is outside project {project_id!r}. Use a path inside the project folder."
        )
    return candidate


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    tmp_path = path.with_name(path.name + ".tmp")
    tmp_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp_path, path)


def _read_project(project_id: str, home: Path | None = None) -> Project:
    directory = project_dir(project_id, home)
    project_file = directory / "project.json"
    if not project_file.is_file():
        raise ProjectNotFound(
            f"Project {project_id!r} was not found in {base_dir(home)}. "
            "Call list_projects to see valid IDs, or create_project to make a new one."
        )
    try:
        data = json.loads(project_file.read_text(encoding="utf-8"))
        return Project.model_validate(data)
    except (OSError, ValueError) as exc:
        raise ProjectError(
            f"Project {project_id!r} has a broken project.json ({exc}). Restore the file or create a new project."
        ) from exc


def create_project(
    title: str,
    style: str | None = None,
    aspect_ratio: str = "9:16",
    spending_limit_usd: float = 10.0,
    style_preset: str | None = None,
    mode: str = "standard",
    home: Path | None = None,
) -> Project:
    if not isinstance(title, str) or not title.strip():
        raise InvalidProjectInput("Title must not be empty. Give the project a short working title.")
    if len(title.strip()) > MAX_TITLE_LENGTH:
        raise InvalidProjectInput(f"Title is too long. Keep it at or below {MAX_TITLE_LENGTH} characters.")
    try:
        resolved_style = presets.resolve_style(style, style_preset)
    except ValueError as exc:
        raise InvalidProjectInput(str(exc)) from exc
    if not isinstance(spending_limit_usd, (int, float)) or not math.isfinite(spending_limit_usd) or spending_limit_usd <= 0:
        raise InvalidProjectInput("spending_limit_usd must be a positive number, for example 10.0.")

    try:
        project = Project(
            id=f"{_slugify(title)}-{uuid.uuid4().hex[:6]}",
            title=title.strip(),
            style=resolved_style,
            aspect_ratio=aspect_ratio,
            spending_limit_usd=float(spending_limit_usd),
            mode=mode,
            created_at=_now(),
        )
    except ValueError as exc:
        raise InvalidProjectInput(
            f"Invalid project settings ({exc}). aspect_ratio must be one of 9:16, 16:9, 1:1, 4:5; "
            "mode must be one of draft, standard, high."
        ) from exc

    directory = project_dir(project.id, home)
    directory.mkdir(parents=True, exist_ok=False)
    for subdir in PROJECT_SUBDIRS:
        (directory / subdir).mkdir()
    _write_json_atomic(directory / "project.json", project.model_dump(mode="json"))
    logger.info("Created project %s", project.id)
    return project


def get_project(project_id: str, home: Path | None = None) -> Project:
    return _read_project(project_id, home)


def list_projects(home: Path | None = None) -> list[Project]:
    base = base_dir(home)
    if not base.is_dir():
        return []
    projects: list[Project] = []
    for entry in base.iterdir():
        if not entry.is_dir() or not ID_PATTERN.match(entry.name):
            continue
        try:
            projects.append(_read_project(entry.name, home))
        except ProjectError as exc:
            logger.warning("Skipping project folder %s: %s", entry.name, exc)
    projects.sort(key=lambda item: item.created_at, reverse=True)
    return projects


def _storyboard_path(project_id: str, home: Path | None = None) -> Path:
    return project_dir(project_id, home) / "storyboard.json"


def load_shots(project_id: str, home: Path | None = None) -> list[Shot]:
    path = _storyboard_path(project_id, home)
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        shots = [Shot.model_validate(item) for item in data.get("shots", [])]
    except (OSError, ValueError) as exc:
        raise ProjectError(
            f"storyboard.json for project {project_id!r} is broken ({exc}). Restore the file or create a new storyboard."
        ) from exc
    shots.sort(key=lambda item: item.order)
    return shots


def save_shots(project_id: str, shots: list[Shot], home: Path | None = None) -> None:
    ordered = sorted(shots, key=lambda item: item.order)
    _write_json_atomic(
        _storyboard_path(project_id, home),
        {"shots": [shot.model_dump(mode="json") for shot in ordered]},
    )


def get_shot(project_id: str, shot_id: str, home: Path | None = None) -> Shot | None:
    validate_shot_id(shot_id)
    for shot in load_shots(project_id, home):
        if shot.id == shot_id:
            return shot
    return None


def next_shot_order(project_id: str, home: Path | None = None) -> int:
    shots = load_shots(project_id, home)
    return max((shot.order for shot in shots), default=0) + 1


def upsert_shot(project_id: str, shot: Shot, home: Path | None = None) -> Shot:
    shots = load_shots(project_id, home)
    replaced = False
    for index, existing in enumerate(shots):
        if existing.id == shot.id:
            shots[index] = shot
            replaced = True
            break
    if not replaced:
        shots.append(shot)
    save_shots(project_id, shots, home)
    return shot


def get_character(project_id: str, character_id: str, home: Path | None = None) -> Character | None:
    validate_character_id(character_id)
    path = project_dir(project_id, home) / "characters" / f"{character_id}.json"
    if not path.is_file():
        return None
    try:
        return Character.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError) as exc:
        raise ProjectError(
            f"Character {character_id!r} file is broken ({exc}). Recreate the character or remove it from character_ids."
        ) from exc


def save_character(project_id: str, character: Character, home: Path | None = None) -> Character:
    validate_character_id(character.id)
    path = project_dir(project_id, home) / "characters" / f"{character.id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    _write_json_atomic(path, character.model_dump(mode="json"))
    return character


def save_music(project_id: str, track: MusicTrack, home: Path | None = None) -> MusicTrack:
    path = project_dir(project_id, home) / "audio" / "music.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    _write_json_atomic(path, track.model_dump(mode="json"))
    return track


def load_music(project_id: str, home: Path | None = None) -> MusicTrack | None:
    path = project_dir(project_id, home) / "audio" / "music.json"
    if not path.is_file():
        return None
    try:
        return MusicTrack.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError) as exc:
        raise ProjectError(
            f"Music file audio/music.json for project {project_id!r} is broken ({exc}). "
            "Call add_music with regenerate=True to create a new track."
        ) from exc


def list_characters(project_id: str, home: Path | None = None) -> list[Character]:
    directory = project_dir(project_id, home) / "characters"
    if not directory.is_dir():
        return []
    characters: list[Character] = []
    for path in sorted(directory.glob("*.json")):
        if not CHARACTER_ID_PATTERN.match(path.stem):
            continue
        try:
            character = get_character(project_id, path.stem, home)
        except ProjectError as exc:
            logger.warning("Skipping character file %s: %s", path.name, exc)
            continue
        if character is not None:
            characters.append(character)
    return characters
