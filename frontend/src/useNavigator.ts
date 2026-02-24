/**
 * useNavigator — WebSocket-based hook for driving navigation sessions.
 *
 * Flow:
 *  1. User enters URL + goal → sends "start" over WebSocket
 *  2. Backend drives the browser, streams back:
 *     - screenshots, plan, actions, status updates
 *  3. Frontend displays everything in real-time
 *  4. User can send "stop" to abort
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import type {
  Action,
  Plan,
  SessionStatus,
  WsMessage,
} from './types';

export interface ActionLogEntry {
  turn: number;
  action: Action;
  reasoning: string;
  timestamp: number;
}

export interface ModelOutputEntry {
  agent: string;
  raw: string;
  timestamp: number;
}

export interface NavigatorState {
  status: SessionStatus;
  statusMessage: string;
  plan: Plan | null;
  currentAction: Action | null;
  cursorPosition: { x: number; y: number } | null;
  reasoning: string;
  screenshot: string | null;  // base64 PNG from backend
  actionLog: ActionLogEntry[];
  modelOutputLog: ModelOutputEntry[];
  turn: number;
  connected: boolean;
}

const INITIAL_STATE: NavigatorState = {
  status: 'idle',
  statusMessage: '',
  plan: null,
  currentAction: null,
  cursorPosition: null,
  reasoning: '',
  screenshot: null,
  actionLog: [],
  modelOutputLog: [],
  turn: 0,
  connected: false,
};

function getWsUrl(): string {
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${proto}//${window.location.host}/ws`;
}

export function useNavigator() {
  const [state, setState] = useState<NavigatorState>(INITIAL_STATE);
  const wsRef = useRef<WebSocket | null>(null);

  const updateState = useCallback(
    (partial: Partial<NavigatorState>) =>
      setState((prev) => ({ ...prev, ...partial })),
    []
  );

  // ── Connect WebSocket ────────────────────────────────────────
  useEffect(() => {
    const ws = new WebSocket(getWsUrl());
    wsRef.current = ws;

    ws.onopen = () => {
      updateState({ connected: true });
    };

    ws.onclose = () => {
      updateState({ connected: false });
    };

    ws.onerror = () => {
      updateState({ connected: false });
    };

    ws.onmessage = (ev) => {
      try {
        const msg: WsMessage = JSON.parse(ev.data);

        switch (msg.type) {
          case 'status':
            updateState({
              status: msg.status as SessionStatus,
              statusMessage: msg.message,
            });
            break;

          case 'screenshot':
            updateState({
              screenshot: msg.screenshot,
            });
            break;

          case 'plan':
            updateState({
              plan: msg.plan,
            });
            break;

          case 'action': {
            const cursorPos = msg.action.coordinates
              ? { x: msg.action.coordinates.x, y: msg.action.coordinates.y }
              : null;

            const entry: ActionLogEntry = {
              turn: msg.turn,
              action: msg.action,
              reasoning: msg.reasoning,
              timestamp: Date.now(),
            };

            setState((prev) => ({
              ...prev,
              currentAction: msg.action,
              cursorPosition: cursorPos,
              reasoning: msg.reasoning,
              turn: msg.turn,
              plan: msg.plan ?? prev.plan,
              actionLog: [...prev.actionLog, entry],
            }));
            break;
          }

          case 'model_output': {
            const moEntry: ModelOutputEntry = {
              agent: msg.agent,
              raw: msg.raw,
              timestamp: Date.now(),
            };
            setState((prev) => ({
              ...prev,
              modelOutputLog: [...prev.modelOutputLog, moEntry],
            }));
            break;
          }
        }
      } catch (err) {
        console.error('Failed to parse WS message:', err);
      }
    };

    return () => {
      ws.close();
    };
  }, [updateState]);

  // ── Start session ────────────────────────────────────────────
  const startSession = useCallback(
    (url: string, goal: string, viewportWidth = 1280, viewportHeight = 720) => {
      if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) {
        updateState({ status: 'error', statusMessage: 'WebSocket not connected' });
        return;
      }

      // Reset state
      setState({
        ...INITIAL_STATE,
        connected: true,
        status: 'starting',
        statusMessage: 'Starting session...',
      });

      wsRef.current.send(
        JSON.stringify({
          type: 'start',
          url,
          goal,
          viewport_width: viewportWidth,
          viewport_height: viewportHeight,
        })
      );
    },
    [updateState]
  );

  // ── Stop session ─────────────────────────────────────────────
  const stopSession = useCallback(() => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: 'stop' }));
    }
  }, []);

  // ── Reset ────────────────────────────────────────────────────
  const reset = useCallback(() => {
    setState((prev) => ({ ...INITIAL_STATE, connected: prev.connected }));
  }, []);

  const isRunning =
    state.status === 'starting' ||
    state.status === 'planning' ||
    state.status === 'thinking' ||
    state.status === 'executing' ||
    state.status === 'waiting' ||
    state.status === 'replanning';

  return {
    state,
    startSession,
    stopSession,
    reset,
    isRunning,
  };
}
