import type { ReactNode } from "react";

export function StateBlock({ title, hint, tone = "neutral", action, testId }: { title: string; hint?: string; tone?: "neutral" | "danger"; action?: ReactNode; testId?: string }) {
  return (
    <div className={`ui-state ui-state--${tone}`} data-testid={testId}>
      <div className="ui-state-title">{title}</div>
      {hint && <p>{hint}</p>}
      {action && <div className="ui-state-action">{action}</div>}
    </div>
  );
}
