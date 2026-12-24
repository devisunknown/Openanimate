from __future__ import annotations

import logging
import re
import tempfile
import unicodedata
from decimal import Decimal
from pathlib import Path
from typing import Annotated

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.tools import ToolResult
from fastmcp.utilities.types import Image
from mcp.types import TextContent
from PIL import Image as PILImage
from pydantic import Field

from openanimate import jobs
from openanimate.config import load_models
from openanimate.costs import CostError, model_spec
from openanimate.models import Character, CharacterResult, Job, SvgCharacterResult
from openanimate.projects import (
    InvalidProjectInput,
    ProjectError,
    get_character,
    get_project,
    project_dir,
    save_character,
    validate_character_id,
)
from openanimate.providers import get_provider
from openanimate.providers.base import ProviderError
from openanimate.svg import SvgError, render_svg_to_png, validate_svg
from openanimate.tools.shots import _wait_for_job

logger = logging.getLogger(__name__)

MAX_NAME_CHARS = 80
MAX_DESCRIPTION_CHARS = 1000
MAX_PROMPT_CHARS = 2500
MAX_REFERENCES = 4


def _slugify(name: str) -> str:
    normalized = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", normalized.lower()).strip("-")
    slug = slug[:24].strip("-")
    return slug or "character"


def _resolve_character_id(project_id: str, name: str, description: str) -> str:
    base = _slugify(name)
    for index in range(1, 100):
        candidate = base if index == 1 else f"{base}-{index}"
        existing = get_character(project_id, candidate)
        if existing is None:
            return candidate
        if existing.name == name and existing.description == description:
            return candidate
    raise InvalidProjectInput(
        "Could not pick a free character id for this name. Pass character_id explicitly, for example 'hero-2'."
    )


def _validate_text(value: str, label: str, max_chars: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise InvalidProjectInput(f"{label} must not be empty. Describe the character in plain words.")
    cleaned = value.strip()
    if len(cleaned) > max_chars:
        raise InvalidProjectInput(f"{label} is too long ({len(cleaned)} characters). Keep it at or below {max_chars} characters.")
    return cleaned


def _character_prompt(name: str, description: str, style: str) -> str:
    prompt = (
        f"Character reference image of {name}. {description} "
        "Clear front view showing the full face, hair and outfit. "
        "Plain neutral background, even soft studio lighting, no text. "
        f"Visual style: {style}."
    )
    if len(prompt) > MAX_PROMPT_CHARS:
        raise InvalidProjectInput(
            f"Character description is too long for the image model ({len(prompt)} characters). "
            f"Shorten it so the full prompt stays at or below {MAX_PROMPT_CHARS} characters."
        )
    return prompt


def _character_tool_result(
    project_id: str,
    character: Character,
    job: Job,
    deduplicated: bool,
    cost_usd: float,
) -> ToolResult:
    if job.status == "failed":
        raise ToolError(
            f"Character job {job.id} failed: {job.error or 'unknown provider error'}. "
            "Call create_character with regenerate=True to submit a new paid job."
        )
    if job.status == "cancelled":
        raise ToolError(f"Character job {job.id} was cancelled. Call create_character again to start a new one.")
    if job.status != "completed":
        raise ToolError(
            f"Character job {job.id} is {job.status}. Call get_job with job_id {job.id!r} to check it later."
        )
    if not character.reference_images:
        raise ToolError(
            f"Character job {job.id} completed but no reference images were saved. "
            f"Call get_job with job_id {job.id!r} to refresh it, or create_character with regenerate=True."
        )
    base = project_dir(project_id)
    image_paths = [str(base / relative) for relative in character.reference_images]
    missing = [path for path in image_paths if not Path(path).is_file()]
    if missing:
        raise ToolError(
            f"Reference image files are missing: {missing}. "
            f"Call get_job with job_id {job.id!r} to refresh them, or create_character with regenerate=True."
        )
    result = CharacterResult(
        project_id=project_id,
        character=character,
        job=job,
        image_paths=image_paths,
        deduplicated=deduplicated,
        cost_usd=cost_usd,
    )
    message = (
        f"Character {character.id!r} has {len(image_paths)} reference image(s): {', '.join(image_paths)}. "
        "Review them with the user. Next: call save_storyboard with "
        f"character_ids ['{character.id}'], then generate_keyframe for each shot."
    )
    return ToolResult(
        content=[Image(path=path) for path in image_paths] + [TextContent(type="text", text=message)],
        structured_content=result.model_dump(mode="json"),
    )


def _svg_tool_result(result: SvgCharacterResult, character_id: str) -> ToolResult:
    if result.has_transparency:
        transparency_note = "The transparent layer lets the background show through."
    else:
        transparency_note = (
            "The drawing has no transparent areas, so it shows as a rectangle over other layers. "
            "Remove the background shape from the SVG to let the scene show through."
        )
    message = (
        f"Character {character_id!r} was imported from SVG {Path(result.svg_path).name}. "
        f"Reference image: {result.image_path}. Edit layer: {result.transparent_image_path}. "
        f"{transparency_note} Cost: $0.00. "
        "Review it with the user. Next: call save_storyboard with "
        f"character_ids ['{character_id}'], then generate_keyframe for each shot. "
        "Use the edit layer in a Remotion image layer so the character matches the background."
    )
    return ToolResult(
        content=[Image(path=result.image_path), TextContent(type="text", text=message)],
        structured_content=result.model_dump(mode="json"),
    )


def register(mcp: FastMCP) -> None:
    @mcp.tool(output_schema=CharacterResult.model_json_schema())
    async def create_character(
        project_id: Annotated[str, Field(description="Project ID from list_projects.")],
        name: Annotated[str, Field(description="Character name, for example 'Mira'.")],
        description: Annotated[
            str,
            Field(description="What the character looks like: age, face, hair, clothes and colors."),
        ],
        character_id: Annotated[
            str | None,
            Field(description="Optional ID such as 'mira'. Leave empty to build one from the name."),
        ] = None,
        num_references: Annotated[
            int,
            Field(description="How many reference images to generate, from 1 to 4."),
        ] = 1,
        regenerate: Annotated[
            bool,
            Field(description="Set true to pay for new reference images even if this exact input was generated before."),
        ] = False,
    ) -> ToolResult:
        """Generate and save reference images for a character, and return the images to view.

        Cost per image depends on the project mode: $0.15 in standard and high mode, $0.08 in draft mode.
        The same input is never submitted twice unless regenerate is true; a repeat returns the saved images.
        Review the images with the user. Next step: pass the returned character_id in save_storyboard and generate_keyframe.
        """
        try:
            project = get_project(project_id)
            clean_name = _validate_text(name, "Name", MAX_NAME_CHARS)
            clean_description = _validate_text(description, "Description", MAX_DESCRIPTION_CHARS)
            if not isinstance(num_references, int) or num_references < 1 or num_references > MAX_REFERENCES:
                raise InvalidProjectInput(
                    f"num_references must be between 1 and {MAX_REFERENCES}. Use 1 for one reference image."
                )
            if character_id is not None:
                resolved_id = validate_character_id(character_id)
            else:
                resolved_id = _resolve_character_id(project_id, clean_name, clean_description)

            _, spec = model_spec(load_models(), project.mode, "character")
            resolution = spec.resolution or "1K"
            prompt = _character_prompt(clean_name, clean_description, project.style)
            input_hash = jobs.hash_payload(
                {
                    "kind": "character",
                    "endpoint": spec.endpoint,
                    "character_id": resolved_id,
                    "name": clean_name,
                    "description": clean_description,
                    "style": project.style,
                    "aspect_ratio": project.aspect_ratio,
                    "resolution": resolution,
                    "output_format": "png",
                    "num_images": num_references,
                }
            )
            provider = get_provider()
            existing_job = jobs.find_existing_job(project_id, "character", input_hash)
            if existing_job is not None and not regenerate:
                job = await _wait_for_job(existing_job.id, provider)
                character = get_character(project_id, resolved_id)
                if character is None:
                    raise jobs.JobError(
                        f"Character {resolved_id!r} record is missing. Call create_character with regenerate=True."
                    )
                return _character_tool_result(project_id, character, job, deduplicated=True, cost_usd=0.0)

            cost_usd = round(Decimal(str(spec.price_usd)) * num_references, 4)
            jobs.ensure_budget(project, float(cost_usd))
            character = Character(
                id=resolved_id,
                name=clean_name,
                description=clean_description,
                reference_images=[],
            )
            save_character(project_id, character)
            arguments = {
                "prompt": prompt,
                "aspect_ratio": project.aspect_ratio,
                "resolution": resolution,
                "output_format": "png",
                "num_images": num_references,
            }
            submitted, _ = await jobs.submit_job(
                project_id=project_id,
                job_type="character",
                target_id=resolved_id,
                endpoint=spec.endpoint,
                arguments=arguments,
                input_hash=input_hash,
                estimated_cost_usd=float(cost_usd),
                provider=provider,
                regenerate=True,
                project=project,
            )
            job = await _wait_for_job(submitted.id, provider)
            character = get_character(project_id, resolved_id)
            if character is None:
                raise jobs.JobError(
                    f"Character {resolved_id!r} record is missing. Call create_character with regenerate=True."
                )
            return _character_tool_result(project_id, character, job, deduplicated=False, cost_usd=float(cost_usd))
        except ToolError:
            raise
        except (ProjectError, CostError, jobs.JobError, ProviderError) as exc:
            raise ToolError(str(exc)) from exc

    @mcp.tool(output_schema=SvgCharacterResult.model_json_schema())
    def import_character_svg(
        project_id: Annotated[str, Field(description="Project ID from list_projects.")],
        name: Annotated[str, Field(description="Character name, for example 'Luna'.")],
        svg_path: Annotated[
            str,
            Field(description="Path to a local SVG file with the character drawing."),
        ],
        description: Annotated[
            str,
            Field(description="What the character looks like. Optional for an imported drawing."),
        ] = "",
        character_id: Annotated[
            str | None,
            Field(description="Optional ID such as 'luna'. Leave empty to build one from the name."),
        ] = None,
    ) -> ToolResult:
        """Import a local SVG drawing as a character reference image. Costs $0.00 and calls no image model.

        The tool checks the SVG, copies it into the project folder, and renders two PNGs with resvg: a white-background reference image for the image model and a transparent PNG for editing over any background. It returns the reference PNG to view.
        Next step: pass the returned character_id in save_storyboard and generate_keyframe, or add the transparent PNG in a Remotion image layer.
        """
        try:
            get_project(project_id)
            clean_name = _validate_text(name, "Name", MAX_NAME_CHARS)
            clean_description = description.strip() if isinstance(description, str) else ""
            if len(clean_description) > MAX_DESCRIPTION_CHARS:
                raise InvalidProjectInput(
                    f"Description is too long ({len(clean_description)} characters). Keep it at or below {MAX_DESCRIPTION_CHARS} characters."
                )
            if not isinstance(svg_path, str) or not svg_path.strip():
                raise InvalidProjectInput("svg_path must not be empty. Pass the path to a local SVG file.")
            source = Path(svg_path).expanduser()
            if not source.is_file():
                raise InvalidProjectInput(
                    f"SVG file {str(source)!r} was not found. Check the path and pass a local .svg file."
                )
            if source.suffix.lower() != ".svg":
                raise InvalidProjectInput(
                    f"File {source.name!r} is not an SVG file. Pass a file that ends with .svg."
                )
            if character_id is not None:
                resolved_id = validate_character_id(character_id)
            else:
                resolved_id = _resolve_character_id(project_id, clean_name, clean_description)
            data = source.read_bytes()
            validate_svg(data, source.name)
            with tempfile.TemporaryDirectory(prefix="openanimate-svg-") as tmp:
                staged_png = Path(tmp) / "reference.png"
                staged_alpha = Path(tmp) / "transparent.png"
                render_svg_to_png(source, staged_png, staged_alpha)
                png_bytes = staged_png.read_bytes()
                alpha_bytes = staged_alpha.read_bytes()
                with PILImage.open(staged_alpha) as alpha_image:
                    has_transparency = alpha_image.getchannel("A").getextrema()[0] < 255
            base = project_dir(project_id)
            svg_rel = f"characters/{resolved_id}.svg"
            image_rel = f"characters/{resolved_id}.png"
            alpha_rel = f"characters/{resolved_id}_alpha.png"
            svg_target = base / svg_rel
            image_target = base / image_rel
            alpha_target = base / alpha_rel
            svg_target.parent.mkdir(parents=True, exist_ok=True)
            svg_target.write_bytes(data)
            image_target.write_bytes(png_bytes)
            alpha_target.write_bytes(alpha_bytes)
            character = save_character(
                project_id,
                Character(
                    id=resolved_id,
                    name=clean_name,
                    description=clean_description,
                    reference_images=[image_rel],
                    transparent_image=alpha_rel,
                ),
            )
            result = SvgCharacterResult(
                project_id=project_id,
                character=character,
                svg_path=str(svg_target),
                image_path=str(image_target),
                transparent_image_path=str(alpha_target),
                has_transparency=has_transparency,
            )
            return _svg_tool_result(result, resolved_id)
        except ToolError:
            raise
        except (ProjectError, SvgError, OSError) as exc:
            raise ToolError(str(exc)) from exc
