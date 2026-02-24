import { useState, useCallback } from 'react';
import { useNavigator } from './useNavigator';
import PlanPanel from './components/PlanPanel';
import ActionLog from './components/ActionLog';
import CursorOverlay from './components/CursorOverlay';
import ModelOutputPanel from './components/ModelOutputPanel';

export default function App() {
  const [goal, setGoal] = useState('');
  const [url, setUrl] = useState('');
  const { state, startSession, stopSession, reset, isRunning } = useNavigator();

  const handleStart = useCallback(() => {
    if (!goal.trim()) return;
    let finalUrl = url.trim() || 'https://www.google.com';
    if (!finalUrl.startsWith('http://') && !finalUrl.startsWith('https://')) {
      finalUrl = 'https://' + finalUrl;
    }
    setUrl(finalUrl);
    startSession(finalUrl, goal);
  }, [goal, url, startSession]);

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter') handleStart();
  };

  return (
    <div className="app">
      {/* Header */}
      <header className="header">
        <h1>
          <span>☸️</span> UI Navigator
        </h1>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <span
            style={{
              width: 8,
              height: 8,
              borderRadius: '50%',
              display: 'inline-block',
              background: !state.connected
                ? 'var(--error)'
                : isRunning
                ? 'var(--success)'
                : state.status === 'done'
                ? 'var(--success)'
                : state.status === 'error'
                ? 'var(--error)'
                : 'var(--text-muted)',
              animation: isRunning ? 'statusPulse 1.5s ease-in-out infinite' : 'none',
            }}
          />
          <span style={{ fontSize: 12, color: 'var(--text-secondary)', textTransform: 'capitalize' }}>
            {!state.connected ? 'Disconnected' : state.status}
          </span>
          {state.turn > 0 && (
            <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>
              Turn {state.turn}
            </span>
          )}
        </div>
      </header>

      {/* Sidebar */}
      <aside className="sidebar">
        <div className="goal-section">
          <label style={{ fontSize: 11, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 4, display: 'block' }}>
            Target URL <span style={{ fontWeight: 'normal', opacity: 0.6 }}>(optional — agent decides if empty)</span>
          </label>
          <input
            className="goal-input"
            type="text"
            placeholder="Leave empty for agent to decide, or enter a URL"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            onKeyDown={handleKeyDown}
            disabled={isRunning}
            style={{ marginBottom: 10 }}
          />
          <label style={{ fontSize: 11, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 4, display: 'block' }}>
            Goal
          </label>
          <input
            className="goal-input"
            type="text"
            placeholder="Search for 'OpenAI GPT-5 release date'"
            value={goal}
            onChange={(e) => setGoal(e.target.value)}
            onKeyDown={handleKeyDown}
            disabled={isRunning}
          />
          <div style={{ marginTop: 10, display: 'flex', gap: 6 }}>
            <button
              className="btn btn-primary"
              onClick={handleStart}
              disabled={!goal.trim() || isRunning || !state.connected}
              style={{ flex: 1 }}
            >
              {isRunning ? 'Running...' : 'Navigate'}
            </button>
            {isRunning && (
              <button className="btn btn-danger btn-small" onClick={stopSession}>
                Stop
              </button>
            )}
            {(state.status === 'done' || state.status === 'error' || state.status === 'stopped') && (
              <button className="btn btn-secondary btn-small" onClick={reset}>
                Reset
              </button>
            )}
          </div>
        </div>

        <PlanPanel plan={state.plan} />

        {state.reasoning && (
          <div className="reasoning-section">
            <h3>Reasoning</h3>
            <p className="reasoning-text">{state.reasoning}</p>
          </div>
        )}

        <ActionLog entries={state.actionLog} />
        <ModelOutputPanel entries={state.modelOutputLog} />
      </aside>

      {/* Main Panel — shows streamed screenshots */}
      <main className="main-panel">
        <div className="viewport-container">
          {state.screenshot ? (
            <>
              <img
                src={`data:image/png;base64,${state.screenshot}`}
                alt="Browser view"
                style={{
                  width: '100%',
                  height: '100%',
                  objectFit: 'contain',
                  background: '#fff',
                }}
              />
              <CursorOverlay
                position={state.cursorPosition}
                action={state.currentAction}
                visible={isRunning && !!state.cursorPosition}
              />
            </>
          ) : (
            <div className="viewport-placeholder">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5">
                <rect x="3" y="3" width="18" height="18" rx="2" />
                <path d="M3 9h18" />
                <circle cx="7" cy="6" r="0.5" fill="currentColor" />
                <circle cx="9.5" cy="6" r="0.5" fill="currentColor" />
                <circle cx="12" cy="6" r="0.5" fill="currentColor" />
              </svg>
              <span>Enter a URL and goal, then click Navigate</span>
              {!state.connected && (
                <span style={{ color: 'var(--error)', fontSize: 13 }}>
                  ⚠ Backend not connected. Start the server on port 8000.
                </span>
              )}
            </div>
          )}
        </div>

        <div className="status-bar">
          <span
            className={`status-dot ${isRunning ? 'active' : ''} ${state.status === 'error' ? 'error' : ''}`}
          />
          <span>{state.statusMessage || (state.status === 'idle' ? 'Ready — enter a URL and goal to start' : '')}</span>
        </div>
      </main>
    </div>
  );
}
