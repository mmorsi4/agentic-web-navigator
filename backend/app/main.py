"""
UI Navigator — FastAPI Backend
===============================
Provides a WebSocket API for the frontend to drive browser navigation sessions.
The backend controls a real Chromium browser via Playwright, takes screenshots,
sends them to Gemini for analysis, and executes actions — streaming all updates
back to the frontend in real-time.

Also provides a simple REST health endpoint.
"""

from __future__ import annotations
import asyncio
import json
import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from app.orchestrator import Orchestrator

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
logger = logging.getLogger(__name__)

orchestrator = Orchestrator()


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("UI Navigator backend starting up")
    yield
    logger.info("UI Navigator backend shutting down")


app = FastAPI(
    title="UI Navigator",
    description="Universal screen navigator powered by Gemini multimodal",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# REST
# ---------------------------------------------------------------------------

@app.get("/api/health")
async def health():
    return {"status": "ok", "service": "ui-navigator"}


# ---------------------------------------------------------------------------
# WebSocket — the primary interface
# ---------------------------------------------------------------------------

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """
    WebSocket protocol:

    Client → Server:
      {"type": "start", "url": "https://...", "goal": "...",
       "viewport_width": 1280, "viewport_height": 720}
      {"type": "stop"}

    Server → Client:
      {"type": "status",     "status": "...", "message": "..."}
      {"type": "screenshot", "screenshot": "<base64 PNG>"}
      {"type": "plan",       "plan": {...}}
      {"type": "action",     "action": {...}, "reasoning": "...", "turn": N, "plan": {...}}
    """
    await websocket.accept()
    logger.info("WebSocket connected")
    session_task: asyncio.Task | None = None
    session_id: str | None = None

    async def send_json(data: dict) -> None:
        """Send JSON message to frontend, silently skip if connection is closed."""
        try:
            await websocket.send_text(json.dumps(data))
        except Exception:
            pass  # Connection may have closed

    try:
        while True:
            raw = await websocket.receive_text()
            msg = json.loads(raw)
            msg_type = msg.get("type")

            if msg_type == "start":
                # Cancel any running session
                if session_task and not session_task.done():
                    if session_id:
                        orchestrator.cancel_session(session_id)
                    session_task.cancel()
                    try:
                        await session_task
                    except (asyncio.CancelledError, Exception):
                        pass

                session_id = uuid.uuid4().hex[:12]

                session_task = asyncio.create_task(
                    orchestrator.run_session(
                        session_id=session_id,
                        url=msg["url"],
                        goal=msg["goal"],
                        send=send_json,
                        viewport_width=msg.get("viewport_width", 1280),
                        viewport_height=msg.get("viewport_height", 720),
                    )
                )

            elif msg_type == "stop":
                if session_task and not session_task.done():
                    if session_id:
                        orchestrator.cancel_session(session_id)
                    session_task.cancel()
                    try:
                        await session_task
                    except (asyncio.CancelledError, Exception):
                        pass
                await send_json({"type": "status", "status": "stopped", "message": "Session stopped"})

            else:
                await send_json({"error": f"Unknown message type: {msg_type}"})

    except WebSocketDisconnect:
        logger.info("WebSocket disconnected")
    except Exception as e:
        logger.error("WebSocket error: %s", e, exc_info=True)
    finally:
        # Clean up running session
        if session_task and not session_task.done():
            if session_id:
                orchestrator.cancel_session(session_id)
            session_task.cancel()
            try:
                await session_task
            except (asyncio.CancelledError, Exception):
                pass
