import type { Plan } from '../types';

interface Props {
  plan: Plan | null;
}

export default function PlanPanel({ plan }: Props) {
  if (!plan) {
    return (
      <div className="plan-section">
        <h3>Plan</h3>
        <p style={{ fontSize: 13, color: 'var(--text-muted)' }}>
          No plan yet. Enter a goal and start navigating.
        </p>
      </div>
    );
  }

  return (
    <div className="plan-section">
      <h3>Plan — {plan.goal}</h3>
      <ul className="plan-steps">
        {plan.steps.map((step, i) => {
          const isActive = i === plan.current_step && step.status !== 'completed';
          const statusClass = isActive ? 'active' : step.status;

          return (
            <li key={step.step_number} className={`plan-step ${statusClass}`}>
              <span className={`step-indicator ${statusClass}`}>
                {step.status === 'completed'
                  ? '✓'
                  : step.status === 'failed'
                  ? '✗'
                  : step.step_number}
              </span>
              <span>{step.description}</span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
