from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from PIL import Image

MAX_SVG_BYTES = 2 * 1024 * 1024
RENDER_SIZE = 1024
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


def render_svg_to_png(svg_path: Path, png_path: Path, size: int = RENDER_SIZE) -> Path:
    if shutil.which("qlmanage") is None:
        raise SvgError(
            "qlmanage was not found, so the SVG cannot be rendered here. "
            "SVG import uses macOS QuickLook. Convert the SVG to PNG yourself and use create_character."
        )
    png_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="openanimate-svg-") as tmp:
        tmp_dir = Path(tmp)
        try:
            result = subprocess.run(
                ["qlmanage", "-t", "-s", str(size), "-o", str(tmp_dir), str(svg_path)],
                capture_output=True,
                text=True,
                timeout=60,
            )
        except subprocess.TimeoutExpired as exc:
            raise SvgError(f"Rendering SVG {svg_path.name!r} took longer than 60 seconds. Simplify the SVG and try again.") from exc
        rendered = tmp_dir / (svg_path.name + ".png")
        if result.returncode != 0 or not rendered.is_file():
            detail = (result.stderr or result.stdout or "unknown qlmanage error").strip()[-300:]
            raise SvgError(
                f"Could not render SVG {svg_path.name!r} to PNG: {detail}. "
                "Fix the SVG, or convert it to PNG yourself and use create_character."
            )
        with Image.open(rendered) as opened:
            image = opened.convert("RGBA")
    background = Image.new("RGB", image.size, (255, 255, 255))
    background.paste(image, mask=image.getchannel("A"))
    bbox = image.getchannel("A").getbbox()
    if bbox is not None:
        left, top, right, bottom = bbox
        pad = max(8, int(size * 0.02))
        box = (
            max(0, left - pad),
            max(0, top - pad),
            min(background.width, right + pad),
            min(background.height, bottom + pad),
        )
        background = background.crop(box)
    background.save(png_path, "PNG")
    return png_path
