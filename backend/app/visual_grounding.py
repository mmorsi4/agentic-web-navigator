"""
Visual Grounding Module — Pure Vision (No DOM)
===============================================
Provides coordinate aids drawn directly on screenshots so the vision model
can estimate pixel positions accurately WITHOUT any DOM access.

Techniques:
1. **Coordinate Grid Overlay** — Rulers along the top/left edges with tick
   marks every 50 px and labels every 100 px, plus subtle grid lines across
   the screenshot.  The model reads these like a design-tool ruler.

2. **Zoom Refinement** — After the model gives approximate coordinates,
   we crop a region around that point, upscale 3×, and overlay a fine grid
   whose labels show *original viewport* pixel values.  The model then gives
   refined coordinates by reading the labels on the zoomed image.

Inspired by:
  - SeeClick (Cheng et al., 2024) — visual-only coordinate grounding
  - CogAgent (Hong et al., 2023) — high-resolution visual grounding
  - The "zoom-in" prompting technique used in visual grounding research

NO DOM ACCESS — everything is drawn on the screenshot image.
"""

from __future__ import annotations

import base64
import io
import logging
import platform
from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageFont

logger = logging.getLogger(__name__)


# ── Data structures ──────────────────────────────────────────────────────

@dataclass
class ZoomMapping:
    """Maps coordinates between a zoomed crop and the original viewport."""
    crop_left: int
    crop_top: int
    crop_width: int
    crop_height: int
    scale: float
    target_width: int
    target_height: int


# ── 1.  Full-screenshot coordinate grid overlay ─────────────────────────

def draw_coordinate_overlay(
    screenshot_b64: str,
    viewport_width: int = 1280,
    viewport_height: int = 720,
    grid_spacing: int = 100,
) -> str:
    """
    Draw coordinate rulers and grid lines on the screenshot.

    - **Top ruler** (24 px high): tick marks every 50 px, labels every 100 px.
    - **Left ruler** (28 px wide): tick marks every 50 px, labels every 100 px.
    - **Grid lines**: subtle lines across the image at ``grid_spacing`` intervals.
    - **Crosshair markers** at every other major intersection for extra reference.

    Returns a new base64-encoded PNG.  The pixel coordinate system is
    unchanged — (0, 0) is the top-left of the viewport.
    """
    img_bytes = base64.b64decode(screenshot_b64)
    img = Image.open(io.BytesIO(img_bytes)).convert("RGBA")

    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    font_label = _get_font(size=11)
    font_small = _get_font(size=9)

    # Colours
    ruler_bg = (0, 0, 0, 140)
    tick_color = (255, 255, 0, 200)       # yellow — high contrast on dark bg
    label_color = (255, 255, 255, 230)    # white text
    grid_color = (255, 255, 0, 30)        # very subtle yellow
    grid_major_color = (255, 255, 0, 50)  # slightly brighter at 200-px marks
    crosshair_color = (255, 255, 0, 60)

    ruler_h = 24   # top ruler height
    ruler_w = 28   # left ruler width

    # ── Top ruler strip ──────────────────────────────────────────
    draw.rectangle([0, 0, viewport_width, ruler_h], fill=ruler_bg)

    for x in range(0, viewport_width + 1, 50):
        is_major = x % grid_spacing == 0
        tick_len = 12 if is_major else 6
        draw.line(
            [(x, ruler_h - tick_len), (x, ruler_h)],
            fill=tick_color, width=1,
        )
        if is_major and x > 0:
            lbl = str(x)
            try:
                bbox = draw.textbbox((0, 0), lbl, font=font_small)
                tw = bbox[2] - bbox[0]
            except Exception:
                tw = len(lbl) * 6
            draw.text((x - tw // 2, 2), lbl, fill=label_color, font=font_small)

    # ── Left ruler strip ─────────────────────────────────────────
    draw.rectangle([0, ruler_h, ruler_w, viewport_height], fill=ruler_bg)

    for y in range(0, viewport_height + 1, 50):
        is_major = y % grid_spacing == 0
        tick_len = 10 if is_major else 5
        draw.line(
            [(ruler_w - tick_len, y), (ruler_w, y)],
            fill=tick_color, width=1,
        )
        if is_major and y > 0:
            draw.text((2, y - 6), str(y), fill=label_color, font=font_small)

    # ── Grid lines ───────────────────────────────────────────────
    for x in range(grid_spacing, viewport_width, grid_spacing):
        color = grid_major_color if x % (grid_spacing * 2) == 0 else grid_color
        draw.line([(x, ruler_h), (x, viewport_height)], fill=color, width=1)

    for y in range(grid_spacing, viewport_height, grid_spacing):
        color = grid_major_color if y % (grid_spacing * 2) == 0 else grid_color
        draw.line([(ruler_w, y), (viewport_width, y)], fill=color, width=1)

    # ── Crosshair markers at every-other major intersection ──────
    for x in range(grid_spacing * 2, viewport_width, grid_spacing * 2):
        for y in range(grid_spacing * 2, viewport_height, grid_spacing * 2):
            sz = 4
            draw.line([(x - sz, y), (x + sz, y)], fill=crosshair_color, width=1)
            draw.line([(x, y - sz), (x, y + sz)], fill=crosshair_color, width=1)

    # Composite and encode
    result = Image.alpha_composite(img, overlay).convert("RGB")
    buf = io.BytesIO()
    result.save(buf, format="PNG", optimize=True)
    return base64.b64encode(buf.getvalue()).decode("utf-8")


# ── 2.  Zoom-crop for coordinate refinement ─────────────────────────────

def create_zoom_crop(
    screenshot_b64: str,
    center_x: int,
    center_y: int,
    crop_size: int = 300,
    target_size: int = 900,
    viewport_width: int = 1280,
    viewport_height: int = 720,
) -> tuple[str, ZoomMapping]:
    """
    Crop a region around *(center_x, center_y)*, upscale it, and overlay a
    fine grid whose labels show **original viewport pixel** coordinates.

    The model reads those labels and outputs refined coordinates directly
    in the original viewport coordinate space — no mapping step needed.

    A red crosshair marks the initial (approximate) click position.

    Returns ``(zoomed_b64, mapping)``.
    """
    img_bytes = base64.b64decode(screenshot_b64)
    img = Image.open(io.BytesIO(img_bytes)).convert("RGB")

    # ── Compute crop bounds (clamp to viewport) ─────────────────
    half = crop_size // 2
    left = max(0, center_x - half)
    top = max(0, center_y - half)
    right = min(viewport_width, left + crop_size)
    bottom = min(viewport_height, top + crop_size)

    # Re-adjust if clamped to edge
    if right - left < crop_size:
        left = max(0, right - crop_size)
    if bottom - top < crop_size:
        top = max(0, bottom - crop_size)

    actual_w = right - left
    actual_h = bottom - top

    # ── Crop & upscale ───────────────────────────────────────────
    cropped = img.crop((left, top, right, bottom))
    scale = target_size / max(actual_w, actual_h)
    new_w = int(actual_w * scale)
    new_h = int(actual_h * scale)
    zoomed = cropped.resize((new_w, new_h), Image.LANCZOS)

    draw = ImageDraw.Draw(zoomed)
    font = _get_font(size=11)
    font_small = _get_font(size=9)

    # Colours (solid — no alpha on RGB image)
    grid_line_color = (200, 200, 0)       # muted yellow
    grid_fine_color = (160, 160, 0)       # even more subtle
    label_color = (255, 255, 255)
    label_bg = (0, 0, 0)
    crosshair_color = (255, 0, 0)

    # ── Fine grid — aligned to multiples of 20 original pixels ───
    # Grid lines at every 20 orig-px; labels at every 50 orig-px.
    fine_step = 20  # original pixels between grid lines

    # Align starts to multiples of fine_step
    x_start = ((left // fine_step) + 1) * fine_step
    y_start = ((top // fine_step) + 1) * fine_step

    for orig_x in range(x_start, right, fine_step):
        x_z = int((orig_x - left) * scale)
        is_label = orig_x % 50 == 0
        color = grid_line_color if is_label else grid_fine_color
        draw.line([(x_z, 0), (x_z, new_h)], fill=color, width=(1 if not is_label else 2))

        if is_label:
            lbl = str(orig_x)
            try:
                bbox = draw.textbbox((0, 0), lbl, font=font_small)
                tw = bbox[2] - bbox[0]
                th = bbox[3] - bbox[1]
            except Exception:
                tw, th = len(lbl) * 6, 10
            # Background for readability
            draw.rectangle([x_z + 1, 1, x_z + tw + 4, th + 4], fill=label_bg)
            draw.text((x_z + 2, 2), lbl, fill=label_color, font=font_small)

    for orig_y in range(y_start, bottom, fine_step):
        y_z = int((orig_y - top) * scale)
        is_label = orig_y % 50 == 0
        color = grid_line_color if is_label else grid_fine_color
        draw.line([(0, y_z), (new_w, y_z)], fill=color, width=(1 if not is_label else 2))

        if is_label:
            lbl = str(orig_y)
            try:
                bbox = draw.textbbox((0, 0), lbl, font=font_small)
                tw = bbox[2] - bbox[0]
                th = bbox[3] - bbox[1]
            except Exception:
                tw, th = len(lbl) * 6, 10
            draw.rectangle([1, y_z + 1, tw + 4, y_z + th + 4], fill=label_bg)
            draw.text((2, y_z + 2), lbl, fill=label_color, font=font_small)

    # ── Red crosshair at the approximate target ──────────────────
    ax_z = int((center_x - left) * scale)
    ay_z = int((center_y - top) * scale)
    ch = 20
    draw.line([(ax_z - ch, ay_z), (ax_z + ch, ay_z)], fill=crosshair_color, width=2)
    draw.line([(ax_z, ay_z - ch), (ax_z, ay_z + ch)], fill=crosshair_color, width=2)

    # ── Red border + info banner ─────────────────────────────────
    draw.rectangle([0, 0, new_w - 1, new_h - 1], outline=crosshair_color, width=3)
    info = f"ZOOM  x:[{left}..{right}]  y:[{top}..{bottom}]"
    draw.rectangle([0, new_h - 20, len(info) * 7 + 4, new_h], fill=label_bg)
    draw.text((3, new_h - 18), info, fill=(255, 255, 0), font=font_small)

    mapping = ZoomMapping(
        crop_left=left,
        crop_top=top,
        crop_width=actual_w,
        crop_height=actual_h,
        scale=scale,
        target_width=new_w,
        target_height=new_h,
    )

    buf = io.BytesIO()
    zoomed.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("utf-8"), mapping


def map_zoomed_to_original(
    zoomed_x: int,
    zoomed_y: int,
    mapping: ZoomMapping,
) -> tuple[int, int]:
    """Fallback utility: map zoomed-image pixel coords → original viewport."""
    return (
        mapping.crop_left + int(zoomed_x / mapping.scale),
        mapping.crop_top + int(zoomed_y / mapping.scale),
    )


# ── Font helper ──────────────────────────────────────────────────────────

def _get_font(size: int = 11) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load a clear monospace font, falling back to PIL default."""
    if platform.system() == "Windows":
        paths = [
            "C:/Windows/Fonts/consola.ttf",
            "C:/Windows/Fonts/arial.ttf",
            "C:/Windows/Fonts/segoeui.ttf",
        ]
    else:
        paths = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
        ]

    for p in paths:
        try:
            return ImageFont.truetype(p, size)
        except (OSError, IOError):
            continue

    return ImageFont.load_default()
