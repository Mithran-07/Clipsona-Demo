"""Caption overlays as full-frame transparent PNGs (no ffmpeg drawtext needed)."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from ..schemas import Caption, CaptionStyle

FALLBACK_FONTS = [
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "/Library/Fonts/Arial Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]


def _font(path: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in [path, *FALLBACK_FONTS]:
        try:
            return ImageFont.truetype(candidate, size)
        except (OSError, ValueError):
            continue
    return ImageFont.load_default(size=size)


def _wrap(draw: ImageDraw.ImageDraw, text: str, font, max_w: int) -> list[str]:
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if draw.textlength(trial, font=font) <= max_w or not line:
            line = trial
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines


def render_caption_png(caption: Caption, style: CaptionStyle | None, width: int, height: int,
                       font_path: str, dst: Path) -> Path:
    s = (style.style if style else "short bold").lower()
    position = style.position if style else "center"
    bold = any(k in s for k in ("bold", "big", "large", "caps", "punchy"))
    size = int(width * (0.095 if bold else 0.07))
    text = caption.text.upper() if ("caps" in s or "upper" in s) else caption.text

    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    font = _font(font_path, size)
    lines = _wrap(draw, text, font, int(width * 0.84))
    line_h = int(size * 1.18)
    block_h = line_h * len(lines)
    center_y = {"top": 0.2, "center": 0.5, "bottom": 0.78}.get(position, 0.5) * height
    y = int(center_y - block_h / 2)
    stroke = max(3, size // 12)
    for ln in lines:
        w = draw.textlength(ln, font=font)
        draw.text(((width - w) / 2, y), ln, font=font, fill=(255, 255, 255, 255),
                  stroke_width=stroke, stroke_fill=(0, 0, 0, 255))
        y += line_h
    dst.parent.mkdir(parents=True, exist_ok=True)
    img.save(dst)
    return dst
