import type { ReactElement, ReactNode } from "react";
import { CircleAlert, CheckCircle2, Info } from "lucide-react";

export function PageIntro({
  eyebrow,
  title,
  description,
  action,
}: {
  eyebrow: string;
  title: string;
  description: string;
  action?: ReactNode;
}): ReactElement {
  return (
    <header className="page-intro">
      <div className="page-intro__copy">
        <div className="eyebrow">{eyebrow}</div>
        <h1>{title}</h1>
        <p>{description}</p>
      </div>
      {action ? <div className="page-intro__action">{action}</div> : null}
    </header>
  );
}

export function Panel({
  title,
  subtitle,
  action,
  children,
  className = "",
}: {
  title?: string;
  subtitle?: string;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
}): ReactElement {
  return (
    <section className={`surface-panel ${className}`.trim()}>
      {title || subtitle || action ? (
        <header className="surface-panel__header">
          <div>
            {title ? <h2>{title}</h2> : null}
            {subtitle ? <p>{subtitle}</p> : null}
          </div>
          {action ? <div>{action}</div> : null}
        </header>
      ) : null}
      {children}
    </section>
  );
}

export function StatePill({ state }: { state?: string | null }): ReactElement {
  const safeState = (state ?? "unknown").trim() || "unknown";
  const normalized = safeState.toLowerCase().replaceAll("_", "-").replaceAll(" ", "-");
  return (
    <span className={`state-pill state-pill--${normalized}`}>
      {safeState.replaceAll("_", " ")}
    </span>
  );
}

export function MetricTile({
  label,
  value,
  detail,
  tone = "neutral",
}: {
  label: string;
  value: string;
  detail: string;
  tone?: "teal" | "cyan" | "green" | "indigo" | "violet" | "amber" | "coral" | "neutral";
}): ReactElement {
  return (
    <div className={`metric-tile metric-tile--${tone}`}>
      <span className="metric-tile__label">{label}</span>
      <strong className="metric-tile__value">{value}</strong>
      <span className="metric-tile__detail">{detail}</span>
    </div>
  );
}

export function InlineNotice({
  tone = "info",
  children,
  role = "status",
}: {
  tone?: "info" | "warning" | "success" | "danger";
  children: ReactNode;
  role?: "status" | "alert";
}): ReactElement {
  const Icon = tone === "success" ? CheckCircle2 : tone === "info" ? Info : CircleAlert;
  return (
    <div className={`inline-notice inline-notice--${tone}`} role={role}>
      <Icon aria-hidden="true" />
      <div>{children}</div>
    </div>
  );
}
