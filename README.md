# UI Navigator ☸️

**A universal screen navigator powered by Gemini multimodal AI.**

UI Navigator observes your browser screen via screenshots, interprets visual elements using Gemini's vision capabilities, and outputs precise cursor coordinates and keystrokes to accomplish your goals — no DOM access or APIs required.

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                         FRONTEND (React)                            │
│                                                                     │
│  ┌──────────┐  ┌──────────────┐  ┌──────────┐  ┌───────────────┐  │
│  │ Goal     │  │ URL + iframe │  │ Cursor   │  │ Action        │  │
│  │ Input    │  │ Viewport     │  │ Overlay  │  │ Executor      │  │
│  └────┬─────┘  └──────┬───────┘  └──────────┘  └───────┬───────┘  │
│       │        screenshot│                        executes│actions  │
│       │               │                              │             │
│       └───────────────┼──────────────────────────────┘             │
│                       │                                             │
└───────────────────────┼─────────────────────────────────────────────┘
                        │ REST / WebSocket
┌───────────────────────┼─────────────────────────────────────────────┐
│                  BACKEND (FastAPI)                                   │
│                       │                                             │
│  ┌────────────────────▼───────────────────────────────────────────┐ │
│  │                    Orchestrator                                │ │
│  │                                                               │ │
│  │  1. Receive screenshot ──► State Change Detector (SSIM)       │ │
│  │     │                         │                               │ │
│  │     │  changed?               │ no change → wait / retry      │ │
│  │     ▼                         │                               │ │
│  │  2. Planner Agent ──────────► High-level step plan            │ │
│  │     │  (Gemini Vision)        (decompose goal → steps)        │ │
│  │     ▼                                                         │ │
│  │  3. Executor Agent ─────────► Precise action (coords, keys)   │ │
│  │     │  (Gemini Vision)        (ground step → pixel action)    │ │
│  │     ▼                                                         │ │
│  │  4. Return action JSON to frontend                            │ │
│  └───────────────────────────────────────────────────────────────┘ │
│                                                                     │
└─────────────────────────────────────────────────────────────────────┘
```

### Planner / Executor Pattern

Inspired by research like **SeeAct** (Zheng et al., 2024) and **WebVoyager** (He et al., 2024):

| Component | Role | Model Usage |
|-----------|------|-------------|
| **Planner** | Decomposes a user goal into atomic, ordered steps | Gemini Vision — sees screenshot, outputs step list |
| **Executor** | Grounds each step into a precise UI action | Gemini Vision — sees screenshot + current step, outputs coordinates/keystrokes |
| **State Detector** | Determines if the UI changed after an action | SSIM (Structural Similarity Index) — no model call needed |
| **Orchestrator** | Manages the loop: plan → execute → detect → repeat | Coordinates all components, handles re-planning on failure |

### State Change Detection

Instead of sending every screenshot to the model (expensive and slow), we compare consecutive screenshots using **SSIM**:

- **SSIM > threshold (0.95)** → No meaningful change, don't call the model. Wait and retry.
- **SSIM ≤ threshold** → UI has changed, send to executor for next action.
- **Max retries exceeded** → Force-send to model (handles subtle changes).

---

## Action Schema

The executor outputs structured JSON actions that the frontend translates into browser interactions:

```json
{
  "type": "click",
  "coordinates": { "x": 640, "y": 360 },
  "description": "Click the search input field"
}
```

Supported action types:

| Type | Description | Key Fields |
|------|-------------|------------|
| `click` | Left click at coordinates | `coordinates` |
| `double_click` | Double-click at coordinates | `coordinates` |
| `right_click` | Right-click at coordinates | `coordinates` |
| `type` | Type text into focused element | `text` |
| `key` | Press key combo (e.g. `Enter`, `Ctrl+A`) | `text` |
| `scroll` | Scroll in a direction | `direction`, `amount`, `coordinates` |
| `hover` | Move cursor without clicking | `coordinates` |
| `drag` | Drag from coordinates to target | `coordinates`, `drag_to` |
| `wait` | Pause execution | `duration_ms` |
| `done` | Goal achieved | — |
| `fail` | Unrecoverable failure | `description` |

---

## Project Structure

```
ui-navigator/
├── backend/
│   ├── app/
│   │   ├── agents/
│   │   │   ├── planner.py       # Goal → step plan via Gemini
│   │   │   └── executor.py      # Step → precise action via Gemini
│   │   ├── config.py            # Environment configuration
│   │   ├── main.py              # FastAPI server (REST + WebSocket)
│   │   ├── models.py            # Pydantic data models
│   │   ├── orchestrator.py      # Session lifecycle management
│   │   └── state_detector.py    # SSIM-based change detection
│   ├── Dockerfile
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   │   ├── PlanPanel.tsx     # Plan visualization
│   │   │   ├── ActionLog.tsx     # Action history log
│   │   │   └── CursorOverlay.tsx # Visual cursor indicator
│   │   ├── App.tsx              # Main application component
│   │   ├── api.ts               # Backend API client
│   │   ├── actionExecutor.ts    # Translates actions → browser events
│   │   ├── useNavigator.ts      # Core navigation hook
│   │   ├── types.ts             # TypeScript type definitions
│   │   ├── main.tsx             # React entry point
│   │   └── index.css            # Global styles
│   ├── public/
│   │   └── content-script.js    # Injected into target iframe
│   ├── Dockerfile
│   ├── nginx.conf
│   ├── package.json
│   └── vite.config.ts
├── docker-compose.yml
├── deploy.sh                    # Google Cloud Run deployment
└── README.md
```

---

## Getting Started

### Prerequisites

- Python 3.12+
- Node.js 20+
- A [Gemini API key](https://aistudio.google.com/apikey)

### 1. Backend Setup

```bash
cd backend
cp .env.example .env
# Edit .env and add your GEMINI_API_KEY

python -m venv .venv
source .venv/bin/activate  # or .venv\Scripts\activate on Windows
pip install -r requirements.txt

uvicorn app.main:app --reload --port 8000
```

### 2. Frontend Setup

```bash
cd frontend
npm install
npm run dev
```

The frontend runs on `http://localhost:5173` and proxies API calls to the backend at `:8000`.

### 3. Usage

1. Open `http://localhost:5173`
2. Enter a URL in the address bar and click **Go**
3. Type your goal (e.g., *"Search for flights from Cairo to London"*)
4. Click **Navigate** and watch the agent work

---

## Docker Deployment

```bash
# Local
docker compose up --build

# Access at http://localhost:3000
```

## Google Cloud Run Deployment

```bash
chmod +x deploy.sh
./deploy.sh <PROJECT_ID> <REGION> <GEMINI_API_KEY>
```

---

## API Reference

### REST Endpoints

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/api/navigate` | Start a new navigation session |
| `POST` | `/api/navigate/{session_id}/update` | Send updated screenshot |
| `DELETE` | `/api/navigate/{session_id}` | End a session |
| `GET` | `/api/health` | Health check |

### WebSocket

Connect to `/ws/{session_id}` and send JSON messages:

```json
// Start
{"type": "start", "goal": "...", "screenshot": "base64...", "viewport_width": 1280, "viewport_height": 720}

// Update
{"type": "update", "screenshot": "base64...", "viewport_width": 1280, "viewport_height": 720}

// End
{"type": "end"}
```

---

## Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `GEMINI_API_KEY` | — | Your Gemini API key (required) |
| `GEMINI_MODEL` | `gemini-2.5-flash` | Gemini model to use |
| `STATE_CHANGE_THRESHOLD` | `0.95` | SSIM threshold for state change detection |
| `MAX_RETRIES_NO_CHANGE` | `3` | Max wait cycles before forcing model call |
| `MAX_CONVERSATION_TURNS` | `50` | Safety limit on conversation length |

---

## Design Decisions

1. **Why Planner + Executor?** Separating high-level reasoning from low-level grounding reduces hallucination. The planner thinks about *what* to do; the executor focuses on *where exactly* to click.

2. **Why SSIM for state detection?** It's fast (~5ms per comparison), requires no ML model, and is perceptually meaningful — unlike pixel-diff which triggers on anti-aliasing noise.

3. **Why conversation history in the executor?** The model needs context of what it already did to avoid repeating actions and to understand state transitions that aren't visible in a single screenshot.

4. **Why re-planning on failure?** Real UIs are unpredictable. Pop-ups, loading states, and layout shifts can invalidate the original plan. Re-planning recovers gracefully.
