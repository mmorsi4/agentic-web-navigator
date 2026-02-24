/**
 * Type definitions matching the backend models.
 */

export type ActionType =
  | 'click'
  | 'double_click'
  | 'right_click'
  | 'type'
  | 'key'
  | 'scroll'
  | 'hover'
  | 'drag'
  | 'wait'
  | 'navigate'
  | 'step_complete'
  | 'done'
  | 'fail';

export interface Coordinates {
  x: number;
  y: number;
}

export interface Action {
  type: ActionType;
  coordinates?: Coordinates | null;
  text?: string | null;
  direction?: 'up' | 'down' | 'left' | 'right' | null;
  amount?: number | null;
  drag_to?: Coordinates | null;
  duration_ms?: number | null;
  description: string;
}

export interface PlanStep {
  step_number: number;
  description: string;
  status: 'pending' | 'active' | 'completed' | 'failed';
}

export interface Plan {
  goal: string;
  steps: PlanStep[];
  current_step: number;
}

export type SessionStatus =
  | 'idle'
  | 'starting'
  | 'planning'
  | 'thinking'
  | 'executing'
  | 'waiting'
  | 'replanning'
  | 'done'
  | 'stopped'
  | 'error';

// ── WebSocket Messages ────────────────────────────────────────────

export interface WsStatusMessage {
  type: 'status';
  status: SessionStatus;
  message: string;
}

export interface WsScreenshotMessage {
  type: 'screenshot';
  screenshot: string; // base64 PNG
}

export interface WsPlanMessage {
  type: 'plan';
  plan: Plan;
}

export interface WsActionMessage {
  type: 'action';
  action: Action;
  reasoning: string;
  turn: number;
  plan: Plan;
}

export interface WsModelOutputMessage {
  type: 'model_output';
  agent: string;      // "executor" | "goal_check" | "planner"
  raw: string;         // raw JSON string from the model
}

export type WsMessage =
  | WsStatusMessage
  | WsScreenshotMessage
  | WsPlanMessage
  | WsActionMessage
  | WsModelOutputMessage;
