"""
Planner Agent — Dual Provider (Groq / Gemini)
===============================================
High-level planner that creates, revises, and verifies navigation plans.
Supports both Groq and Gemini backends via AI_PROVIDER env var.

Includes rate-limit retry with exponential backoff.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import re

from app.config import settings
from app.models import Plan, PlanStep

logger = logging.getLogger(__name__)

# ── Rate-limit retry config ─────────────────────────────────────────────
MAX_RETRIES = 5
BASE_DELAY = 4.0  # seconds

# ── System prompt (shared) ──────────────────────────────────────────────

PLANNER_SYSTEM_PROMPT = """\
You are the **Planner** of a UI-Navigator agent that controls a Chromium
browser via visual screenshots (NO DOM access).

Your job is to turn a user's goal into a step-by-step plan, revise plans
when needed, and verify when the goal has been achieved.

PLAN GUIDELINES:
• Each step should be a single logical action (click a button, type text,
  scroll to an element, navigate to a URL, etc.).
• Steps should be sequential and detailed — the Executor is literal.
• Include explicit NAVIGATE steps when the URL is known.
• Include WAIT steps after navigation or page-changing actions.
• Max ~10 steps. You can always add more via revise.
• If the goal involves a website, always start with NAVIGATE to the URL.

AUTO-NAVIGATE:
If the user's goal mentions or implies a specific website/URL, make the
FIRST step a NAVIGATE action to that URL. Examples:
  "Search for cats on Google"  →  Step 1: Navigate to https://www.google.com
  "Go to YouTube"              →  Step 1: Navigate to https://www.youtube.com
  "Find flights on Kayak"      →  Step 1: Navigate to https://www.kayak.com

OUTPUT FORMAT — valid JSON, no fences:
{
  "reasoning": "<brief analysis>",
  "plan": {
    "goal": "<the user goal>",
    "steps": [
      {"step_number": 1, "description": "...", "expected_result": "..."},
      ...
    ]
  }
}
"""


GOAL_CHECK_PROMPT = """\
Look at the current screenshot.

ORIGINAL GOAL: {goal}
STEPS COMPLETED SO FAR: {steps_done}

Has the goal been fully achieved? Respond in JSON:
{{
  "reasoning": "<what you see on screen vs what the goal requires>",
  "goal_achieved": true or false,
  "next_action": "<if not achieved: what should be done next>"
}}
"""


CONTINUE_PROMPT = """\
The goal is NOT yet fully achieved.

ORIGINAL GOAL: {goal}
WHAT HAS BEEN DONE: {steps_done}
REMAINING ISSUE: {remaining}

Provide additional steps to complete the goal. JSON:
{{
  "reasoning": "<analysis>",
  "plan": {{
    "goal": "{goal}",
    "steps": [
      {{"step_number": 1, "description": "...", "expected_result": "..."}}
    ]
  }}
}}
"""


REVISE_PROMPT = """\
The current step FAILED or the Executor is stuck.

ORIGINAL GOAL: {goal}
FAILED STEP: {failed_step}
ERROR / ISSUE: {error}

Look at the screenshot and provide a revised plan. JSON:
{{
  "reasoning": "<analysis of failure and new approach>",
  "plan": {{
    "goal": "{goal}",
    "steps": [
      {{"step_number": 1, "description": "...", "expected_result": "..."}}
    ]
  }}
}}
"""


class PlannerAgent:
    """High-level planner with dual Groq/Gemini backend."""

    def __init__(self):
        self._provider = settings.AI_PROVIDER.lower()

        if self._provider == "groq":
            from groq import Groq
            self._groq = Groq(api_key=settings.GROQ_API_KEY)
        else:
            from google import genai
            self._gemini = genai.Client(api_key=settings.GEMINI_API_KEY)

    # ── Public API ───────────────────────────────────────────────────────

    async def create_plan(
        self,
        goal: str,
        screenshot_b64: str | None = None,
    ) -> tuple[Plan, str]:
        prompt = (
            f"USER GOAL: {goal}\n\n"
            "Create a detailed step-by-step plan. Output JSON only."
        )
        raw = await self._call(prompt, screenshot_b64)
        data = _sanitize_json(raw)
        return _parse_plan(data), data.get("reasoning", "")

    async def revise_plan(
        self,
        goal: str,
        failed_step: str,
        error: str,
        screenshot_b64: str | None = None,
    ) -> tuple[Plan, str]:
        prompt = REVISE_PROMPT.format(
            goal=goal, failed_step=failed_step, error=error
        )
        raw = await self._call(prompt, screenshot_b64)
        data = _sanitize_json(raw)
        return _parse_plan(data), data.get("reasoning", "")

    async def check_goal_achieved(
        self,
        goal: str,
        steps_done: str,
        screenshot_b64: str,
    ) -> tuple[bool, str, str]:
        prompt = GOAL_CHECK_PROMPT.format(goal=goal, steps_done=steps_done)
        raw = await self._call(prompt, screenshot_b64)
        data = _sanitize_json(raw)

        achieved = bool(data.get("goal_achieved", False))
        reasoning = data.get("reasoning", "")
        next_action = data.get("next_action", "")
        return achieved, reasoning, next_action

    async def continue_plan(
        self,
        goal: str,
        steps_done: str,
        remaining: str,
        screenshot_b64: str,
    ) -> tuple[Plan, str]:
        prompt = CONTINUE_PROMPT.format(
            goal=goal, steps_done=steps_done, remaining=remaining
        )
        raw = await self._call(prompt, screenshot_b64)
        data = _sanitize_json(raw)
        return _parse_plan(data), data.get("reasoning", "")

    # ── Internal dispatch ────────────────────────────────────────────────

    async def _call(
        self,
        prompt: str,
        screenshot_b64: str | None = None,
    ) -> str:
        if self._provider == "groq":
            return await self._call_groq(prompt, screenshot_b64)
        else:
            return await self._call_gemini(prompt, screenshot_b64)

    # ── Groq backend ─────────────────────────────────────────────────────

    async def _call_groq(self, prompt: str, screenshot_b64: str | None) -> str:
        content_parts: list[dict] = []

        if screenshot_b64:
            image_url = f"data:image/png;base64,{screenshot_b64}"
            content_parts.append({
                "type": "image_url",
                "image_url": {"url": image_url},
            })

        content_parts.append({"type": "text", "text": prompt})

        messages = [
            {"role": "system", "content": PLANNER_SYSTEM_PROMPT},
            {"role": "user", "content": content_parts},
        ]

        last_err = None
        for attempt in range(MAX_RETRIES + 1):
            try:
                response = await asyncio.to_thread(
                    self._groq.chat.completions.create,
                    model=settings.GROQ_MODEL,
                    messages=messages,
                    temperature=0.2,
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

    async def _call_gemini(self, prompt: str, screenshot_b64: str | None) -> str:
        from google.genai import types

        parts: list[types.Part] = []
        if screenshot_b64:
            img_bytes = base64.b64decode(screenshot_b64)
            parts.append(types.Part.from_bytes(data=img_bytes, mime_type="image/png"))
        parts.append(types.Part.from_text(text=prompt))

        contents = [types.Content(role="user", parts=parts)]

        last_err = None
        for attempt in range(MAX_RETRIES + 1):
            try:
                response = self._gemini.models.generate_content(
                    model=settings.GEMINI_MODEL,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        system_instruction=PLANNER_SYSTEM_PROMPT,
                        max_output_tokens=1024,
                        temperature=0.2,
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
        return float(m.group(1)) + 1.0
    return fallback


def _sanitize_json(raw: str) -> dict:
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        cleaned = re.sub(r",\s*([}\]])", r"\1", raw)
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
        return json.loads(cleaned)


def _parse_plan(data: dict) -> Plan:
    plan_data = data.get("plan", data)
    steps_raw = plan_data.get("steps", [])
    steps = [
        PlanStep(
            step_number=s.get("step_number", i + 1),
            description=s["description"],
            expected_result=s.get("expected_result", ""),
        )
        for i, s in enumerate(steps_raw)
    ]
    return Plan(
        goal=plan_data.get("goal", ""),
        steps=steps,
    )
