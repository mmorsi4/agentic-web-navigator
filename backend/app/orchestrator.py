"""
Session Orchestrator
====================
Manages the lifecycle of a navigation session:
 1. Start browser → navigate to initial URL (or google.com if none)
 2. Take screenshot → invoke Planner → get step plan
 3. Loop: invoke Executor for current step → execute action via Playwright
 4. Handle navigate actions: extract URLs from plan steps or executor output
 5. Take new screenshot → check state change → repeat
 6. After all steps: verify goal is actually achieved; if not, re-plan
 7. End when goal achieved, "done" from executor, or max turns reached

Streams updates to the frontend via an async callback (WebSocket send).
"""

from __future__ import annotations
import asyncio
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Awaitable

from app.agents.planner import PlannerAgent
from app.agents.executor import ExecutorAgent
from app.browser import BrowserController
from app.state_detector import has_state_changed
from app.visual_grounding import draw_coordinate_overlay
from app.models import (
    Action,
    ActionType,
    Coordinates,
    Plan,
    PlanStep,
)
from app.config import settings
from app import agent_trace

logger = logging.getLogger(__name__)

# Type for the callback that streams updates to the frontend
StreamCallback = Callable[[dict[str, Any]], Awaitable[None]]

# Maximum number of times we will extend/re-plan after steps finish
MAX_CONTINUE_ROUNDS = 5

# Regex to extract URLs from step descriptions like "Navigate to https://..."
_URL_RE = re.compile(r"Navigate to (https?://\S+)", re.IGNORECASE)


@dataclass
class Session:
    session_id: str
    goal: str
    url: str
    plan: Plan | None = None
    turn: int = 0
    completed: bool = False
    browser: BrowserController = field(default_factory=BrowserController)
    executor: ExecutorAgent = field(default_factory=ExecutorAgent)
    completed_steps_summary: list[str] = field(default_factory=list)


class Orchestrator:
    """Manages navigation sessions driven by Playwright + Gemini."""

    def __init__(self):
        self.sessions: dict[str, Session] = {}
        self.planner = PlannerAgent()

    async def run_session(
        self,
        session_id: str,
        url: str,
        goal: str,
        send: StreamCallback,
        viewport_width: int = 1280,
        viewport_height: int = 720,
    ) -> None:
        """
        Run a full navigation session. This is the main loop.
        Streams updates via the `send` callback.
        """
        session = Session(
            session_id=session_id,
            goal=goal,
            url=url,
        )
        self.sessions[session_id] = session

        # Clear trace log for this session
        agent_trace.clear()
        agent_trace.log("session", "start", input_text=f"Goal: {goal}\nURL: {url}\nViewport: {viewport_width}x{viewport_height}")

        try:
            # ── 1. Start browser ──────────────────────────────────────
            await send({"type": "status", "status": "starting", "message": "Launching browser..."})
            await session.browser.start(
                url=url,
                width=viewport_width,
                height=viewport_height,
                headless=True,
            )

            # Take initial screenshot
            screenshot = await session.browser.screenshot_b64()
            await send({"type": "screenshot", "screenshot": screenshot})

            # ── 2. Plan ───────────────────────────────────────────────
            await send({"type": "status", "status": "planning", "message": "Creating plan..."})
            agent_trace.log(
                "planner", "create_plan",
                input_text=f"Goal: {goal}",
                screenshots={"page_screenshot": screenshot},
            )
            plan, plan_reasoning = await self.planner.create_plan(goal, screenshot)
            session.plan = plan
            agent_trace.log("planner", "create_plan → result", output_text=plan.model_dump_json(indent=2), extra={"reasoning": plan_reasoning})
            await send({"type": "plan", "plan": plan.model_dump()})
            logger.info("Session %s: plan has %d steps", session_id, len(plan.steps))

            # ── 3. Execute loop (may repeat with continuation plans) ─
            continue_round = 0

            while (
                session.turn < settings.MAX_CONVERSATION_TURNS
                and not session.completed
                and continue_round <= MAX_CONTINUE_ROUNDS
            ):
                # Run through all steps of the current plan
                screenshot = await self._execute_plan(
                    session, plan, screenshot, send, viewport_width, viewport_height
                )

                if session.completed:
                    break

                # ── Goal verification: are we actually done? ──────────
                if plan.current_step >= len(plan.steps):
                    await send({
                        "type": "status",
                        "status": "thinking",
                        "message": "All planned steps done — verifying goal achievement...",
                    })

                    steps_done_str = "\n".join(
                        f"  - {s}" for s in session.completed_steps_summary
                    )
                    agent_trace.log(
                        "goal_check", "check_goal_achieved",
                        input_text=f"Goal: {goal}\nSteps done:\n{steps_done_str}",
                        screenshots={"page_screenshot": screenshot},
                    )
                    achieved, explanation, _next = await self.planner.check_goal_achieved(
                        goal, steps_done_str, screenshot
                    )
                    agent_trace.log("goal_check", "check_goal_achieved → result", output_text=f'{{"achieved": {str(achieved).lower()}, "explanation": "{explanation}"}}')
                    await send({
                        "type": "model_output",
                        "agent": "goal_check",
                        "raw": f'{{"achieved": {str(achieved).lower()}, "explanation": "{explanation}"}}',
                    })

                    if achieved:
                        session.completed = True
                        await send({
                            "type": "status",
                            "status": "done",
                            "message": f"Goal achieved! {explanation}",
                        })
                        break

                    # Not achieved — generate a continuation plan
                    continue_round += 1
                    logger.info(
                        "Goal not achieved (round %d/%d): %s",
                        continue_round, MAX_CONTINUE_ROUNDS, explanation,
                    )

                    await send({
                        "type": "status",
                        "status": "replanning",
                        "message": f"Goal not yet achieved: {explanation}. Creating next steps...",
                    })

                    completed_summary = "\n".join(
                        f"  - {s}" for s in session.completed_steps_summary
                    )
                    agent_trace.log("planner", "continue_plan", input_text=f"Goal: {goal}\nCompleted:\n{completed_summary}")
                    plan, cont_reasoning = await self.planner.continue_plan(
                        goal, completed_summary, explanation, screenshot
                    )
                    agent_trace.log("planner", "continue_plan → result", output_text=plan.model_dump_json(indent=2), extra={"reasoning": cont_reasoning})
                    session.plan = plan
                    session.executor.reset()  # fresh context for new plan
                    await send({"type": "plan", "plan": plan.model_dump()})
                    logger.info(
                        "Continuation plan (round %d): %d steps",
                        continue_round, len(plan.steps),
                    )

            # ── Loop ended ────────────────────────────────────────────
            if not session.completed:
                if session.turn >= settings.MAX_CONVERSATION_TURNS:
                    await send({
                        "type": "status",
                        "status": "error",
                        "message": "Maximum turns reached",
                    })
                elif continue_round > MAX_CONTINUE_ROUNDS:
                    await send({
                        "type": "status",
                        "status": "error",
                        "message": "Maximum re-planning rounds reached",
                    })
                else:
                    await send({
                        "type": "status",
                        "status": "done",
                        "message": "Navigation completed",
                    })

        except asyncio.CancelledError:
            logger.info("Session %s cancelled", session_id)
            await send({"type": "status", "status": "stopped", "message": "Session stopped by user"})
        except Exception as e:
            logger.error("Session %s error: %s", session_id, e, exc_info=True)
            await send({"type": "status", "status": "error", "message": str(e)})
        finally:
            await session.browser.stop()
            if session_id in self.sessions:
                del self.sessions[session_id]

    async def _execute_plan(
        self,
        session: Session,
        plan: Plan,
        screenshot: str,
        send: StreamCallback,
        viewport_width: int,
        viewport_height: int,
    ) -> str:
        """Execute all steps in the current plan. Returns the latest screenshot."""
        prev_screenshot: str | None = None
        no_change_count = 0

        while (
            plan.current_step < len(plan.steps)
            and session.turn < settings.MAX_CONVERSATION_TURNS
            and not session.completed
        ):
            current_step = plan.steps[plan.current_step]
            current_step.status = "active"
            session.turn += 1

            # ── Auto-navigate: if the step says "Navigate to <URL>", do it
            #    directly without asking the executor ──────────────────────
            url_match = _URL_RE.search(current_step.description)
            if url_match:
                nav_url = url_match.group(1).rstrip(".,;)")
                await send({
                    "type": "status",
                    "status": "executing",
                    "message": f"Navigating to {nav_url}",
                })
                await send({
                    "type": "action",
                    "action": {"type": "navigate", "text": nav_url, "description": f"Navigate to {nav_url}"},
                    "reasoning": f"Plan step says to navigate to {nav_url}",
                    "turn": session.turn,
                    "plan": plan.model_dump(),
                })
                try:
                    await session.browser.navigate(nav_url)
                except Exception as nav_e:
                    logger.warning("Navigation error: %s", nav_e)
                await asyncio.sleep(1.5)
                current_step.status = "completed"
                session.completed_steps_summary.append(
                    f"Step {current_step.step_number}: {current_step.description}"
                )
                plan.current_step += 1
                await send({"type": "plan", "plan": plan.model_dump()})
                screenshot = await session.browser.screenshot_b64()
                await send({"type": "screenshot", "screenshot": screenshot})
                prev_screenshot = None
                continue

            # Check state change (skip on first iteration)
            if prev_screenshot is not None:
                changed, score = has_state_changed(prev_screenshot, screenshot)
                if not changed:
                    no_change_count += 1
                    if no_change_count < settings.MAX_RETRIES_NO_CHANGE:
                        await send({
                            "type": "status",
                            "status": "waiting",
                            "message": f"Waiting for UI to update (SSIM={score:.3f}, attempt {no_change_count}/{settings.MAX_RETRIES_NO_CHANGE})",
                        })
                        await asyncio.sleep(0.8)
                        screenshot = await session.browser.screenshot_b64()
                        await send({"type": "screenshot", "screenshot": screenshot})
                        session.turn -= 1  # Don't count wait as a turn
                        continue
                    else:
                        logger.warning("Forcing through after %d no-change retries", no_change_count)
                        no_change_count = 0
                else:
                    no_change_count = 0

            # Build plan context for executor
            plan_context = (
                f"OVERALL GOAL: {session.goal}\n\n"
                + "\n".join(
                    f"{'→' if i == plan.current_step else ' '} "
                    f"Step {s.step_number} [{s.status}]: {s.description}"
                    for i, s in enumerate(plan.steps)
                )
            )

            # ── Visual grounding: draw coordinate grid overlay ────────
            gridded_screenshot = screenshot
            try:
                gridded_screenshot = draw_coordinate_overlay(
                    screenshot,
                    viewport_width=viewport_width,
                    viewport_height=viewport_height,
                )
            except Exception as grid_err:
                logger.warning("Grid overlay failed: %s", grid_err)

            # Get action from executor
            await send({
                "type": "status",
                "status": "thinking",
                "message": f"Step {current_step.step_number}: {current_step.description}",
            })

            agent_trace.log(
                "executor", "decide_action",
                input_text=(
                    f"Step {current_step.step_number}: {current_step.description}\n"
                    f"Turn: {session.turn}"
                ),
                screenshots={
                    "page_screenshot": screenshot,
                    "gridded_input": gridded_screenshot,
                },
                extra={"plan_context": plan_context},
            )
            try:
                action, reasoning = await session.executor.decide_action(
                    screenshot_b64=gridded_screenshot,
                    current_step=current_step,
                    plan_context=plan_context,
                    viewport_width=viewport_width,
                    viewport_height=viewport_height,
                )
            except Exception as e:
                logger.error("Executor error: %s", e, exc_info=True)
                action = Action(type=ActionType.FAIL, description=str(e))
                reasoning = f"Executor error: {e}"

            agent_trace.log(
                "executor", "decide_action → result",
                output_text=action.model_dump_json(indent=2),
                extra={"reasoning": reasoning},
            )

            # Send action + raw model output to frontend
            await send({
                "type": "action",
                "action": action.model_dump(),
                "reasoning": reasoning,
                "turn": session.turn,
                "plan": plan.model_dump(),
            })
            await send({
                "type": "model_output",
                "agent": "executor",
                "raw": f'{{"reasoning": "{reasoning}", "action": {action.model_dump_json()}}}',
            })

            # Handle step_complete — this step is done, advance
            if action.type == ActionType.STEP_COMPLETE:
                current_step.status = "completed"
                session.completed_steps_summary.append(
                    f"Step {current_step.step_number}: {current_step.description}"
                )
                plan.current_step += 1
                await send({"type": "plan", "plan": plan.model_dump()})
                # Take a fresh screenshot before the next step
                screenshot = await session.browser.screenshot_b64()
                await send({"type": "screenshot", "screenshot": screenshot})
                prev_screenshot = None  # reset SSIM baseline for new step
                continue

            # Handle navigate — go to a URL directly
            if action.type == ActionType.NAVIGATE:
                url = action.text or ""
                if url:
                    await send({
                        "type": "status",
                        "status": "executing",
                        "message": f"Navigating to {url}",
                    })
                    await session.browser.execute_action(action)
                    screenshot = await session.browser.screenshot_b64()
                    await send({"type": "screenshot", "screenshot": screenshot})
                    prev_screenshot = None
                continue

            # Handle done — the executor says the ENTIRE goal is achieved
            if action.type == ActionType.DONE:
                current_step.status = "completed"
                session.completed_steps_summary.append(
                    f"Step {current_step.step_number}: {current_step.description}"
                )
                session.completed = True
                await send({"type": "plan", "plan": plan.model_dump()})
                await send({
                    "type": "status",
                    "status": "done",
                    "message": f"Goal achieved! {action.description}",
                })
                break

            if action.type == ActionType.FAIL:
                current_step.status = "failed"
                logger.warning("Step failed, attempting re-plan")
                await send({
                    "type": "status",
                    "status": "replanning",
                    "message": f"Step failed: {action.description}. Re-planning...",
                })
                try:
                    agent_trace.log("planner", "revise_plan", input_text=f"Failure: {action.description}")
                    plan, revise_reasoning = await self.planner.revise_plan(
                        goal=session.goal,
                        failed_step=current_step.description,
                        error=action.description or "Step failed",
                        screenshot_b64=screenshot,
                    )
                    agent_trace.log("planner", "revise_plan → result", output_text=plan.model_dump_json(indent=2), extra={"reasoning": revise_reasoning})
                    session.plan = plan
                    session.executor.reset()
                    await send({"type": "plan", "plan": plan.model_dump()})
                    prev_screenshot = None
                    continue
                except Exception as e:
                    logger.error("Re-planning failed: %s", e)
                    session.completed = True
                    await send({
                        "type": "status",
                        "status": "error",
                        "message": f"Re-planning failed: {e}",
                    })
                    break

            # ── Execute the action via Playwright ─────────────────
            await send({
                "type": "status",
                "status": "executing",
                "message": f"Executing: {action.description}",
            })

            success = await session.browser.execute_action(action)
            agent_trace.log(
                "browser", "execute_action",
                extra={
                    "action_type": action.type.value,
                    "coordinates": action.coordinates.model_dump() if action.coordinates else None,
                    "text": action.text,
                    "success": success,
                },
            )
            if not success:
                logger.warning("Action execution returned failure")

            # Wait for page to settle after action
            settle_time = 1.0
            if action.type == ActionType.WAIT:
                settle_time = 0.1  # Already waited
            elif action.type in (ActionType.CLICK, ActionType.KEY):
                settle_time = 1.5  # Clicks/keys may trigger navigation
            elif action.type == ActionType.TYPE:
                settle_time = 0.5
            await asyncio.sleep(settle_time)

            # Take new screenshot
            prev_screenshot = screenshot
            screenshot = await session.browser.screenshot_b64()
            await send({"type": "screenshot", "screenshot": screenshot})

        return screenshot

    def cancel_session(self, session_id: str) -> bool:
        """Mark a session for cancellation."""
        session = self.sessions.get(session_id)
        if session:
            session.completed = True
            return True
        return False
