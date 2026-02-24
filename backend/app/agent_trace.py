"""
Agent Trace Logger — Markdown with Images
==========================================
Writes every agent call (input prompt, screenshots, raw output) to a
Markdown file with inline images so you can observe the full pipeline.

File  : ``backend/agent_trace.md``
Images: ``backend/trace_images/``

Open ``agent_trace.md`` in VS Code preview (Ctrl+Shift+V) and it
auto-refreshes as the session runs.
"""

from __future__ import annotations

import base64
import json
import logging
import shutil
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)

# Paths
_TRACE_DIR = Path(__file__).parent.parent          # backend/
_LOG_PATH = _TRACE_DIR / "agent_trace.md"
_IMG_DIR = _TRACE_DIR / "trace_images"

_img_counter = 0  # monotonic counter for unique filenames


def _ts() -> str:
    return datetime.now().strftime("%H:%M:%S.%f")[:-3]


def _next_id() -> int:
    global _img_counter
    _img_counter += 1
    return _img_counter


def clear() -> None:
    """Wipe the log and image folder at session start."""
    global _img_counter
    _img_counter = 0

    try:
        if _IMG_DIR.exists():
            shutil.rmtree(_IMG_DIR)
        _IMG_DIR.mkdir(parents=True, exist_ok=True)

        _LOG_PATH.write_text(
            f"# UI-Navigator Agent Trace\n\n"
            f"**Session started:** {datetime.now().isoformat()}\n\n"
            f"---\n\n",
            encoding="utf-8",
        )
    except Exception as e:
        logger.warning("Could not clear trace log: %s", e)


def _save_image(b64_data: str, label: str) -> str:
    """Save a base64 PNG to disk and return its relative markdown path."""
    idx = _next_id()
    fname = f"{idx:04d}_{label}.png"
    fpath = _IMG_DIR / fname
    try:
        raw = b64_data
        if raw.startswith("data:"):
            raw = raw.split(",", 1)[1]
        fpath.write_bytes(base64.b64decode(raw))
        # Return path relative to the .md file
        return f"trace_images/{fname}"
    except Exception as e:
        logger.warning("Could not save trace image: %s", e)
        return ""


def log(
    agent: str,
    action: str,
    *,
    input_text: str = "",
    output_text: str = "",
    extra: dict | None = None,
    screenshots: dict[str, str] | None = None,
) -> None:
    """
    Append an entry to the Markdown trace log.

    Parameters
    ----------
    agent : str
        Which agent — "planner", "executor", "zoom_refine", "goal_check", …
    action : str
        What it did — "create_plan", "decide_action", "refine_coords", …
    input_text : str
        The prompt / input sent to the model.
    output_text : str
        The raw model response.
    extra : dict | None
        Additional structured data (coordinates, step info, etc.).
    screenshots : dict[str, str] | None
        Mapping of ``label → base64_png``.  Each image is saved to disk
        and embedded in the markdown.  Example labels:
        "page_screenshot", "gridded_input", "zoom_crop".
    """
    lines: list[str] = []

    # Header
    lines.append(f"## `[{_ts()}]` **{agent.upper()}** → {action}\n")

    # ── Screenshots ──────────────────────────────────────────────
    if screenshots:
        for label, b64 in screenshots.items():
            if not b64:
                continue
            rel = _save_image(b64, f"{agent}_{label}")
            if rel:
                nice = label.replace("_", " ").title()
                lines.append(f"**{nice}:**\n")
                lines.append(f"![{nice}]({rel})\n")

    # ── Input prompt ─────────────────────────────────────────────
    if input_text:
        lines.append("<details><summary><b>Input Prompt</b></summary>\n")
        lines.append(f"```\n{input_text}\n```\n")
        lines.append("</details>\n")

    # ── Output ───────────────────────────────────────────────────
    if output_text:
        lines.append("**Output:**\n")
        # Pretty-print JSON if possible
        try:
            parsed = json.loads(output_text)
            pretty = json.dumps(parsed, indent=2, ensure_ascii=False)
            lines.append(f"```json\n{pretty}\n```\n")
        except (json.JSONDecodeError, TypeError):
            lines.append(f"```\n{output_text}\n```\n")

    # ── Extra metadata ───────────────────────────────────────────
    if extra:
        lines.append("<details><summary><b>Extra</b></summary>\n")
        lines.append(f"```json\n{json.dumps(extra, indent=2, default=str, ensure_ascii=False)}\n```\n")
        lines.append("</details>\n")

    lines.append("---\n\n")

    text = "\n".join(lines)

    try:
        with open(_LOG_PATH, "a", encoding="utf-8") as f:
            f.write(text)
    except Exception as e:
        logger.warning("Could not write trace log: %s", e)
