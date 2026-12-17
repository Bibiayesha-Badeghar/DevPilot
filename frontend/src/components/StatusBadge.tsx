import type { ReactNode } from "react";

interface StatusBadgeProps {
  tone: "success" | "warning" | "error" | "info" | "neutral";
  children: ReactNode;
}

const TONE_CLASSES: Record<StatusBadgeProps["tone"], string> = {
  success:
    "border-status-success-edge bg-status-success-bg text-status-success-fg",
  warning:
    "border-status-warning-edge bg-status-warning-bg text-status-warning-fg",
  error:
    "border-status-danger-edge bg-status-danger-bg text-status-danger-fg",
  info: "border-status-info-edge bg-status-info-bg text-status-info-fg",
  neutral: "border-edge bg-surface-secondary text-fg-secondary",
};

export function StatusBadge({ tone, children }: StatusBadgeProps) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs font-medium ${TONE_CLASSES[tone]}`}
    >
      {children}
    </span>
  );
}
