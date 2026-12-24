from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from PIL import Image

from openanimate.config import PACKAGE_ROOT

MAX_SVG_BYTES = 2 * 1024 * 1024
RENDER_SIZE = 1024
SVG_RENDERER = PACKAGE_ROOT / "remotion" / "scripts" / "svg-to-png.mjs"
SVG_RENDERER_PACKAGE = PACKAGE_ROOT / "remotion" / "node_modules" / "@resvg" / "resvg-js"
FORBIDDEN_PATTERNS = (
    re.compile(rb"<!ENTITY", re.IGNORECASE),
    re.compile(rb"<script", re.IGNORECASE),
    re.compile(rb"javascript:", re.IGNORECASE),
)


class SvgError(Exception):
    pass


def validate_svg(data: bytes, name: str) -> None:
    if not data:
        raise SvgError(f"SVG file {name!r} is empty. Save the SVG drawing and try again.")
    if len(data) > MAX_SVG_BYTES:
        raise SvgError(
            f"SVG file {name!r} is too large ({len(data)} bytes). Keep it at or below {MAX_SVG_BYTES} bytes."
        )
    for pattern in FORBIDDEN_PATTERNS:
        if pattern.search(data):
            raise SvgError(
                f"SVG file {name!r} contains an ENTITY declaration, a script tag or javascript:. "
                "Remove that part and import the SVG again."
            )
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise SvgError(f"SVG file {name!r} is not valid XML ({exc}). Fix the SVG and try again.") from exc
    tag = root.tag.rsplit("}", 1)[-1].lower()
    if tag != "svg":
        raise SvgError(f"File {name!r} is not an SVG image. The root element must be <svg>.")


def _render_svg_alpha(svg_path: Path, destination: Path, size: int) -> None:
    node = shutil.which("node")
    if node is None:
        raise SvgError(
            "Node.js was not found, so the SVG cannot be rendered with transparency. "
            "Install Node.js 18 or newer, run 'cd remotion && npm ci', then import the SVG again."
        )
    if not SVG_RENDERER.is_file() or not SVG_RENDERER_PACKAGE.exists():
        raise SvgError(
            "The SVG renderer is not installed. Run 'cd remotion && npm ci' in the OpenAnimate folder, "
            "then import the SVG again."
        )
    try:
        result = subprocess.run(
            [node, str(SVG_RENDERER), str(svg_path), str(destination), str(size)],
            capture_output=True,
            text=True,
            timeout=60,
        )
    except subprocess.TimeoutExpired as exc:
        raise SvgError(f"Rendering SVG {svg_path.name!r} took longer than 60 seconds. Simplify the SVG and try again.") from exc
    if result.returncode != 0 or not destination.is_file():
        detail = (result.stderr or result.stdout or "unknown SVG renderer error").strip()[-300:]
        raise SvgError(f"Could not render SVG {svg_path.name!r} to PNG: {detail}. Fix the SVG and try again.")


def render_svg_to_png(
    svg_path: Path,
    png_path: Path,
    transparent_png_path: Path | None = None,
    size: int = RENDER_SIZE,
) -> Path:
    png_path.parent.mkdir(parents=True, exist_ok=True)
    if transparent_png_path is not None:
        transparent_png_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="openanimate-svg-") as tmp:
        rendered = Path(tmp) / "rendered.png"
        _render_svg_alpha(svg_path, rendered, size)
        with Image.open(rendered) as opened:
            image = opened.convert("RGBA")
    bbox = image.getchannel("A").getbbox()
    if bbox is None:
        raise SvgError(
            f"SVG file {svg_path.name!r} has no visible pixels. Check that the drawing has visible shapes, then import it again."
        )
    left, top, right, bottom = bbox
    pad = max(8, int(size * 0.02))
    box = (
        max(0, left - pad),
        max(0, top - pad),
        min(image.width, right + pad),
        min(image.height, bottom + pad),
    )
    image = image.crop(box)
    background = Image.new("RGB", image.size, (255, 255, 255))
    background.paste(image, mask=image.getchannel("A"))
    background.save(png_path, "PNG")
    if transparent_png_path is not None:
        image.save(transparent_png_path, "PNG")
    return png_path
