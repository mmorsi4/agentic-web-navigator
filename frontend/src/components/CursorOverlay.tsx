import type { Action } from '../types';

interface Props {
  position: { x: number; y: number } | null;
  action: Action | null;
  visible: boolean;
}

export default function CursorOverlay({ position, action, visible }: Props) {
  if (!visible || !position) return null;

  const label = action?.description ?? '';

  return (
    <div className="cursor-overlay">
      {/* Animated cursor dot */}
      <div
        className="cursor-indicator"
        style={{ left: position.x, top: position.y }}
      />

      {/* Click ring animation */}
      {(action?.type === 'click' ||
        action?.type === 'double_click' ||
        action?.type === 'right_click') && (
        <div
          className="cursor-ring"
          key={`ring-${Date.now()}`}
          style={{ left: position.x, top: position.y }}
        />
      )}

      {/* Label tooltip */}
      {label && (
        <div
          style={{
            position: 'absolute',
            left: position.x + 16,
            top: position.y - 8,
            background: 'rgba(15, 17, 23, 0.9)',
            color: '#e4e6f0',
            padding: '4px 10px',
            borderRadius: 6,
            fontSize: 12,
            maxWidth: 250,
            whiteSpace: 'nowrap',
            overflow: 'hidden',
            textOverflow: 'ellipsis',
            border: '1px solid rgba(108, 99, 255, 0.3)',
            pointerEvents: 'none',
          }}
        >
          {label}
        </div>
      )}
    </div>
  );
}
