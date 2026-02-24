import type { ActionLogEntry } from '../useNavigator';

interface Props {
  entries: ActionLogEntry[];
}

export default function ActionLog({ entries }: Props) {
  if (entries.length === 0) return null;

  return (
    <div className="action-log">
      <h3>Action Log</h3>
      {entries
        .slice()
        .reverse()
        .map((entry, i) => (
          <div key={i} className="log-entry">
            <span className="turn">#{entry.turn}</span>
            <span
              style={{
                color:
                  entry.action.type === 'done'
                    ? 'var(--success)'
                    : entry.action.type === 'fail'
                    ? 'var(--error)'
                    : 'var(--accent)',
                fontWeight: 500,
                flexShrink: 0,
                textTransform: 'uppercase',
                fontSize: 11,
                minWidth: 70,
              }}
            >
              {entry.action.type}
            </span>
            <span className="action-desc">{entry.action.description}</span>
          </div>
        ))}
    </div>
  );
}
