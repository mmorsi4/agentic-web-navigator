import { useRef, useEffect } from 'react';
import type { ModelOutputEntry } from '../useNavigator';

interface Props {
  entries: ModelOutputEntry[];
}

export default function ModelOutputPanel({ entries }: Props) {
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [entries.length]);

  if (entries.length === 0) return null;

  return (
    <div className="model-output-panel">
      <h3>Model Output</h3>
      <div className="model-output-scroll">
        {entries.map((entry, i) => {
          let parsed: string;
          try {
            parsed = JSON.stringify(JSON.parse(entry.raw), null, 2);
          } catch {
            parsed = entry.raw;
          }

          return (
            <div key={i} className="model-output-entry">
              <div className="model-output-header">
                <span className="model-output-agent">{entry.agent}</span>
                <span className="model-output-time">
                  {new Date(entry.timestamp).toLocaleTimeString()}
                </span>
              </div>
              <pre className="model-output-json">{parsed}</pre>
            </div>
          );
        })}
        <div ref={bottomRef} />
      </div>
    </div>
  );
}
