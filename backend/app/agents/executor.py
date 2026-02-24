"""
Executor Agent — Dual Provider (Groq / Gemini)
================================================
Supports both Groq (Llama 3.2 Vision) and Gemini (2.x Flash) for
visual grounding. Provider selected via AI_PROVIDER env var.

NO DOM access — purely visual grounding via screenshot + coordinate grid.
Includes rate-limit retry with exponential backoff.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import re

from app.config import settings
from app.models import Action, ActionType, Coordinates, PlanStep

logger = logging.getLogger(__name__)

# ── Rate-limit retry config ─────────────────────────────────────────────
MAX_RETRIES = 5
BASE_DELAY = 4.0  # seconds


# ── System prompt (shared by both providers) ─────────────────────────────

EXECUTOR_SYSTEM_PROMPT = """\
You are the **Executor** of a UI-Navigator agent.

The screenshot you receive has a COORDINATE GRID overlaid:
• **Top ruler** — a dark strip along the top edge with yellow tick marks
  every 50 px and white number labels every 100 px (100, 200, 300 …).
  These are **X pixel coordinates** (horizontal axis).
• **Left ruler** — same scheme along the left edge.
  These are **Y pixel coordinates** (vertical axis).
• **Subtle grid lines** cross the image at 100 px intervals.

HOW TO ESTIMATE COORDINATES:
1. Locate the UI element you want to interact with.
2. Look at the nearest ruler tick marks/numbers above and to the left.
3. Interpolate to estimate the element's CENTER coordinates.
4. IMPORTANT: Your coordinates in the "action" JSON MUST match your
   reasoning. If your reasoning says ~(640, 400), output those exact
   numbers or very close to them.

COORDINATE SYSTEM: (0,0) = top-left.  X→right, Y→down.

ACTION TYPES:
  click  double_click  right_click  type  key  scroll  hover  drag
  wait  navigate  step_complete  done  fail

OUTPUT — valid JSON only, no markdown fences:
{
  "reasoning": "<what you see, which element, ruler readings>",
  "action": {
    "type": "<action_type>",
    "coordinates": {"x": <int>, "y": <int>},
    "text": "<string>",
    "direction": "up|down|left|right",
    "amount": <int>,
    "drag_to": {"x": <int>, "y": <int>},
    "duration_ms": <int>,
    "description": "<human-readable description>"
  }
}

CRITICAL RULES:
• Output EXACTLY ONE action per response.
• The coordinates in "action" MUST be consistent with your "reasoning".
  Double-check before outputting.
• For click/double_click/right_click/hover — ALWAYS include coordinates.
• "step_complete" = this step done. "done" = ENTIRE goal done. "fail" = stuck.
• If page loading, use wait ~1000ms.
• For navigate, put URL in "text".
"""


class ExecutorAgent:
    """Stateful executor with dual Groq/Gemini backend."""

    def __init__(self):
        self._provider = settings.AI_PROVIDER.lower()
        self._history_messages: list[dict] = []  # Groq chat messages
        self._history_gemini = []  # Gemini Content objects

        if self._provider == "groq":
            from groq import Groq
            self._groq = Groq(api_key=settings.GROQ_API_KEY)
        else:
            from google import genai
            self._gemini = genai.Client(api_key=settings.GEMINI_API_KEY)

    def reset(self):
        self._history_messages = []
        self._history_gemini = []

    async def decide_action(
        self,
        screenshot_b64: str,
        current_step: PlanStep,
        plan_context: str = "",
        viewport_width: int = 1280,
        viewport_height: int = 720,
    ) -> tuple[Action, str]:
        """Decide the next action given a grid-annotated screenshot."""

        step_prompt = (
            f"VIEWPORT SIZE: {viewport_width}×{viewport_height} pixels\n\n"
            f"PLAN CONTEXT:\n{plan_context}\n\n"
            f"CURRENT STEP (step {current_step.step_number}): "
            f"{current_step.description}\n\n"
            "Analyse the screenshot with its coordinate grid. Use the rulers "
            "to estimate coordinates precisely. Output the action as JSON.\n"
            "REMEMBER: your coordinates MUST match your reasoning."
        )

        if self._provider == "groq":
            raw = await self._call_groq(screenshot_b64, step_prompt)
        else:
            raw = await self._call_gemini(screenshot_b64, step_prompt)

        logger.info("Executor raw: %s", raw)

        data = _sanitize_json(raw)
        reasoning = data.get("reasoning", "")
        act_data = data.get("action", data)

        action = _parse_action(act_data, viewport_width, viewport_height)
        action = _cross_check_reasoning_coords(action, reasoning, viewport_width, viewport_height)

        return action, reasoning

    # ── Groq backend ─────────────────────────────────────────────────────

    async def _call_groq(self, screenshot_b64: str, prompt: str) -> str:
        image_url = f"data:image/png;base64,{screenshot_b64}"

        user_msg = {
            "role": "user",
            "content": [
                {
                    "type": "image_url",
                    "image_url": {"url": image_url},
                },
                {"type": "text", "text": prompt},
            ],
        }

        messages = [
            {"role": "system", "content": EXECUTOR_SYSTEM_PROMPT},
            *self._history_messages,
            user_msg,
        ]

        raw = await self._groq_with_retry(messages)

        # Save text-only history to keep context small
        self._history_messages.append(
            {"role": "user", "content": f"[Screenshot] {prompt}"}
        )
        self._history_messages.append(
            {"role": "assistant", "content": raw}
        )

        # Trim history
        max_items = settings.MAX_CONVERSATION_TURNS * 2
        if len(self._history_messages) > max_items:
            self._history_messages = self._history_messages[-max_items:]

        return raw

    async def _groq_with_retry(self, messages: list[dict]) -> str:
        last_err = None
        for attempt in range(MAX_RETRIES + 1):
            try:
                response = await asyncio.to_thread(
                    self._groq.chat.completions.create,
                    model=settings.GROQ_MODEL,
                    messages=messages,
                    temperature=0.1,
                    max_completion_tokens=1024,
                    response_format={"type": "json_object"},
                )
                return response.choices[0].message.content.strip()
            except Exception as e:
                last_err = e
                err_str = str(e).lower()
                if "429" in err_str or "rate" in err_str or "quota" in err_str:
                    delay = _parse_retry_delay(str(e), BASE_DELAY * (2 ** attempt))
                    logger.warning(
                        "Rate limited (attempt %d/%d), waiting %.1fs: %s",
                        attempt + 1, MAX_RETRIES + 1, delay, e,
                    )
                    await asyncio.sleep(delay)
                else:
                    raise
        raise last_err  # type: ignore[misc]

    # ── Gemini backend ───────────────────────────────────────────────────

    async def _call_gemini(self, screenshot_b64: str, prompt: str) -> str:
        from google.genai import types

        img_bytes = base64.b64decode(screenshot_b64)
        img_part = types.Part.from_bytes(data=img_bytes, mime_type="image/png")

        user_content = types.Content(
            role="user",
            parts=[img_part, types.Part.from_text(text=prompt)],
        )

        all_contents = list(self._history_gemini) + [user_content]

        raw = await self._gemini_with_retry(all_contents)

        # Save text-only history
        self._history_gemini.append(types.Content(
            role="user",
            parts=[types.Part.from_text(text=f"[Screenshot] {prompt}")],
        ))
        self._history_gemini.append(types.Content(
            role="model",
            parts=[types.Part.from_text(text=raw)],
        ))

        max_items = settings.MAX_CONVERSATION_TURNS * 2
        if len(self._history_gemini) > max_items:
            self._history_gemini = self._history_gemini[-max_items:]

        return raw

    async def _gemini_with_retry(self, contents) -> str:
        from google.genai import types

        last_err = None
        for attempt in range(MAX_RETRIES + 1):
            try:
                response = self._gemini.models.generate_content(
                    model=settings.GEMINI_MODEL,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        system_instruction=EXECUTOR_SYSTEM_PROMPT,
                        max_output_tokens=1024,
                        temperature=0.1,
                        response_mime_type="application/json",
                    ),
                )
                return response.text.strip()
            except Exception as e:
                last_err = e
                err_str = str(e).lower()
                if "429" in err_str or "rate" in err_str or "quota" in err_str or "resource" in err_str:
                    delay = _parse_retry_delay(str(e), BASE_DELAY * (2 ** attempt))
                    logger.warning(
                        "Rate limited (attempt %d/%d), waiting %.1fs: %s",
                        attempt + 1, MAX_RETRIES + 1, delay, e,
                    )
                    await asyncio.sleep(delay)
                else:
                    raise
        raise last_err  # type: ignore[misc]


# ── Helpers ──────────────────────────────────────────────────────────────

def _parse_retry_delay(err_str: str, fallback: float) -> float:
    """Extract retryDelay from error message if present, else use fallback."""
    m = re.search(r"(?:retry\s*(?:in|Delay)['\"]?\s*[:=]?\s*['\"]?)(\d+(?:\.\d+)?)\s*s", err_str, re.IGNORECASE)
    if m:
        return float(m.group(1)) + 1.0  # add 1s buffer
    return fallback


def _sanitize_json(raw: str) -> dict:
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        cleaned = re.sub(r",\s*([}\]])", r"\1", raw)
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
        return json.loads(cleaned)


def _parse_action(
    data: dict,
    viewport_width: int = 1280,
    viewport_height: int = 720,
) -> Action:
    action_type = ActionType(data["type"])

    coords = None
    if data.get("coordinates"):
        raw_x = int(data["coordinates"]["x"])
        raw_y = int(data["coordinates"]["y"])
        cx = max(0, min(raw_x, viewport_width - 1))
        cy = max(0, min(raw_y, viewport_height - 1))
        coords = Coordinates(x=cx, y=cy)

    drag_to = None
    if data.get("drag_to"):
        dx = max(0, min(int(data["drag_to"]["x"]), viewport_width - 1))
        dy = max(0, min(int(data["drag_to"]["y"]), viewport_height - 1))
        if dx != 0 or dy != 0:
            drag_to = Coordinates(x=dx, y=dy)

    return Action(
        type=action_type,
        coordinates=coords,
        text=data.get("text") or None,
        direction=data.get("direction") or None,
        amount=data.get("amount") or None,
        drag_to=drag_to,
        duration_ms=data.get("duration_ms") or None,
        description=data.get("description", ""),
    )


def _cross_check_reasoning_coords(
    action: Action,
    reasoning: str,
    viewport_width: int,
    viewport_height: int,
) -> Action:
    """
    If reasoning mentions coords that differ significantly from the JSON
    output, prefer the reasoning coords. Safety net for vision model drift.
    """
    if not action.coordinates:
        return action

    patterns = [
        r"\(x\s*[=:≈~]\s*(\d+)\s*,\s*y\s*[=:≈~]\s*(\d+)\)",
        r"approximately\s*\((\d+)\s*,\s*(\d+)\)",
        r"around\s*\((\d+)\s*,\s*(\d+)\)",
        r"at\s*\((\d+)\s*,\s*(\d+)\)",
        r"x\s*[=:≈~]\s*(\d+)\s*(?:and|,)\s*y\s*[=:≈~]\s*(\d+)",
    ]

    reasoning_x, reasoning_y = None, None
    for pattern in patterns:
        m = re.search(pattern, reasoning, re.IGNORECASE)
        if m:
            reasoning_x = int(m.group(1))
            reasoning_y = int(m.group(2))
            break

    if reasoning_x is not None and reasoning_y is not None:
        json_x = action.coordinates.x
        json_y = action.coordinates.y
        drift = abs(reasoning_x - json_x) + abs(reasoning_y - json_y)

        if drift > 80:
            logger.warning(
                "COORD MISMATCH: reasoning=(%d,%d) vs json=(%d,%d) drift=%d → using reasoning",
                reasoning_x, reasoning_y, json_x, json_y, drift,
            )
            rx = max(0, min(reasoning_x, viewport_width - 1))
            ry = max(0, min(reasoning_y, viewport_height - 1))
            action.coordinates = Coordinates(x=rx, y=ry)

    return action
