"""
Pydantic models shared across the application.
Defines the action schema that the frontend consumes.
"""

from __future__ import annotations
from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Action types the executor can emit
# ---------------------------------------------------------------------------

class ActionType(str, Enum):
    CLICK = "click"
    DOUBLE_CLICK = "double_click"
    RIGHT_CLICK = "right_click"
    TYPE = "type"
    KEY = "key"            # single key / combo  (e.g. "Enter", "Ctrl+A")
    SCROLL = "scroll"
    HOVER = "hover"
    DRAG = "drag"
    WAIT = "wait"
    NAVIGATE = "navigate"  # navigate browser to a URL
    STEP_COMPLETE = "step_complete"  # this step is done, move to next
    DONE = "done"          # the entire GOAL is achieved
    FAIL = "fail"          # signals unrecoverable failure


class Coordinates(BaseModel):
    x: int = Field(..., description="X pixel coordinate from top-left")
    y: int = Field(..., description="Y pixel coordinate from top-left")


class Action(BaseModel):
    """A single atomic action to perform on screen."""
    type: ActionType
    coordinates: Optional[Coordinates] = None
    text: Optional[str] = Field(None, description="Text to type or key combo")
    direction: Optional[str] = Field(
        None, description="Scroll direction: up | down | left | right"
    )
    amount: Optional[int] = Field(None, description="Scroll amount in pixels")
    drag_to: Optional[Coordinates] = Field(
        None, description="End coordinates for drag"
    )
    duration_ms: Optional[int] = Field(
        None, description="Duration for wait action in ms"
    )
    description: str = Field(
        ..., description="Human-readable description of this action"
    )


# ---------------------------------------------------------------------------
# Planner output
# ---------------------------------------------------------------------------

class PlanStep(BaseModel):
    step_number: int
    description: str
    status: str = "pending"   # pending | active | completed | failed


class Plan(BaseModel):
    goal: str
    steps: list[PlanStep]
    current_step: int = 0


# ---------------------------------------------------------------------------
# WebSocket / API message models
# ---------------------------------------------------------------------------

class NavigationRequest(BaseModel):
    """Initial request from frontend."""
    goal: str
    screenshot: str = Field(
        ..., description="Base64 encoded PNG screenshot"
    )
    viewport_width: int = 1280
    viewport_height: int = 720


class ScreenshotUpdate(BaseModel):
    """Subsequent screenshot from frontend after an action."""
    session_id: str
    screenshot: str
    viewport_width: int = 1280
    viewport_height: int = 720


class AgentResponse(BaseModel):
    """Response sent back to the frontend."""
    session_id: str
    action: Action
    plan: Optional[Plan] = None
    reasoning: str = Field(
        "", description="The agent's chain-of-thought reasoning"
    )
    turn: int = 0
    state_changed: bool = True
