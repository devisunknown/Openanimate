from __future__ import annotations

STYLE_PRESETS: dict[str, str] = {
    "watercolor": "Soft watercolor storybook illustration, gentle paper texture, warm pastel palette.",
    "cinematic": "Cinematic film still, anamorphic lens, dramatic lighting, rich color grading, shallow depth of field.",
    "anime": "Anime cel-shaded animation, clean line art, vibrant colors, expressive faces.",
    "claymation": "Clay stop-motion look, handmade plasticine textures, soft studio lighting.",
    "pixel": "Retro pixel art animation, crisp pixels, limited palette, 16-bit game look.",
    "3d": "Stylized 3D animated film look, soft global illumination, rounded characters, detailed materials.",
    "noir": "Black and white film noir, high contrast lighting, deep shadows, 1940s mood.",
    "paper": "Layered paper cut-out animation, craft textures, soft shadows, flat colors.",
}

CAMERA_PRESETS: dict[str, dict[str, str]] = {
    "static": {
        "keyframe": "Centered, balanced composition that needs no camera movement.",
        "motion": "Locked-off static camera. No camera movement. Only the subject moves naturally.",
    },
    "dolly": {
        "keyframe": "Composed for a slow push-in toward the subject.",
        "motion": "Slow dolly-in: the camera moves steadily toward the subject and keeps the subject centered.",
    },
    "orbit": {
        "keyframe": "Composed for a gentle orbit around the subject.",
        "motion": "Camera slowly orbits around the subject, showing the face and outfit from changing angles.",
    },
    "pan": {
        "keyframe": "Composed as a wide scene with space to pan across.",
        "motion": "Smooth horizontal pan across the scene from left to right.",
    },
    "crash_zoom": {
        "keyframe": "Composed for a sudden zoom toward a clear focal point.",
        "motion": "Fast crash zoom toward the subject, ending in a tight close-up.",
    },
}

MODES: tuple[str, ...] = ("draft", "standard", "high")

MODE_MODELS: dict[str, dict[str, str]] = {
    "draft": {
        "keyframe": "image.keyframe_draft",
        "keyframe_text": "image.keyframe_text_draft",
        "character": "image.character_draft",
        "video": "video.i2v",
        "voice": "audio.voice_draft",
        "music": "audio.music",
    },
    "standard": {
        "keyframe": "image.keyframe",
        "keyframe_text": "image.keyframe_text",
        "character": "image.character",
        "video": "video.i2v",
        "voice": "audio.voice",
        "music": "audio.music",
    },
    "high": {
        "keyframe": "image.keyframe_high",
        "keyframe_text": "image.keyframe_text_high",
        "character": "image.character_high",
        "video": "video.i2v_high",
        "voice": "audio.voice",
        "music": "audio.music",
    },
}


def resolve_style(style: str | None, style_preset: str | None = None) -> str:
    if style_preset is not None:
        if style_preset not in STYLE_PRESETS:
            raise ValueError(
                f"Unknown style preset {style_preset!r}. Use one of: {', '.join(STYLE_PRESETS)}."
            )
        return STYLE_PRESETS[style_preset]
    if style is None:
        return STYLE_PRESETS["watercolor"]
    cleaned = style.strip()
    if not cleaned:
        raise ValueError("Style must not be empty. Describe the look, for example 'watercolor storybook'.")
    if cleaned in STYLE_PRESETS:
        return STYLE_PRESETS[cleaned]
    return cleaned


def camera_instruction(preset: str, stage: str) -> str:
    if preset not in CAMERA_PRESETS:
        raise ValueError(
            f"Unknown camera preset {preset!r}. Use one of: {', '.join(CAMERA_PRESETS)}."
        )
    if stage not in ("keyframe", "motion"):
        raise ValueError("stage must be 'keyframe' or 'motion'.")
    return CAMERA_PRESETS[preset][stage]


def model_key_for(mode: str, kind: str) -> str:
    if mode not in MODE_MODELS:
        raise ValueError(f"Unknown mode {mode!r}. Use one of: {', '.join(MODES)}.")
    if kind not in MODE_MODELS[mode]:
        raise ValueError(f"Unknown model kind {kind!r}.")
    return MODE_MODELS[mode][kind]
