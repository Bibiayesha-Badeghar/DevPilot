import { useState } from "react";
import {
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  FileCode2,
  Loader2,
  XCircle,
} from "lucide-react";
import type { TimelineEvent, TimelineStatus } from "../types/investigation";
import { StatusBadge } from "./StatusBadge";

interface TimelineListProps {
  events: TimelineEvent[];
}

function getStatusIcon(status: TimelineStatus) {
  switch (status) {
    case "completed":
      return (
        <CheckCircle2
          className="h-4 w-4 text-status-success-fg"
          aria-hidden="true"
        />
      );
    case "failed":
      return (
        <XCircle className="h-4 w-4 text-status-danger-fg" aria-hidden="true" />
      );
    case "running":
      return (
        <Loader2
          className="h-4 w-4 animate-spin text-status-info-fg"
          aria-hidden="true"
        />
      );
    default:
      return <Clock className="h-4 w-4 text-fg-muted" aria-hidden="true" />;
  }
}

function getStatusTone(
  status: TimelineStatus
): "success" | "error" | "warning" | "neutral" {
  switch (status) {
    case "completed":
      return "success";
    case "failed":
      return "error";
    case "running":
      return "warning";
    default:
      return "neutral";
  }
}

export function TimelineList({ events }: TimelineListProps) {
  const [expandedIds, setExpandedIds] = useState<Record<string, boolean>>({});

  const toggleEvent = (id: string) => {
    setExpandedIds((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  if (events.length === 0) {
    return (
      <div className="rounded-lg border border-dashed border-edge-strong bg-surface-secondary p-4 text-xs text-fg-secondary">
        No timeline events recorded yet.
      </div>
    );
  }

  return (
    <ol aria-label="Investigation timeline" className="space-y-2.5">
      {events.map((event) => {
        const isExpanded = Boolean(expandedIds[event.id]);
        const hasDetails = Object.keys(event.details || {}).length > 0;

        return (
          <li
            key={event.id}
            className="rounded-lg border border-edge bg-surface-secondary transition-colors hover:border-edge-strong"
          >
            <button
              type="button"
              onClick={() => toggleEvent(event.id)}
              aria-expanded={isExpanded}
              className="dp-focus flex w-full items-start gap-2.5 rounded-lg p-3 text-left"
            >
              <span className="mt-0.5 shrink-0">{getStatusIcon(event.status)}</span>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center justify-between gap-1.5">
                  <div className="flex min-w-0 flex-wrap items-center gap-1.5">
                    <span className="font-mono text-[11px] text-fg-muted">
                      #{event.sequence_number}
                    </span>
                    <span className="max-w-full break-all rounded border border-edge bg-surface px-1.5 py-0.5 font-mono text-[11px] text-fg">
                      {event.event_type}
                    </span>
                    <StatusBadge tone={getStatusTone(event.status)}>
                      {event.status}
                    </StatusBadge>
                  </div>
                  <span className="font-mono text-[11px] text-fg-muted">
                    {new Date(event.created_at).toLocaleTimeString()}
                  </span>
                </div>

                <p className="mt-1.5 break-words text-xs text-fg">{event.description}</p>

                {event.file_path && (
                  <p className="mt-1 flex min-w-0 items-center gap-1 font-mono text-[11px] text-fg-secondary">
                    <FileCode2 className="h-3 w-3 shrink-0 text-fg-muted" aria-hidden="true" />
                    <span className="truncate">{event.file_path}</span>
                  </p>
                )}
              </div>
              <span className="mt-0.5 shrink-0 text-fg-muted">
                {isExpanded ? (
                  <ChevronDown className="h-4 w-4" aria-hidden="true" />
                ) : (
                  <ChevronRight className="h-4 w-4" aria-hidden="true" />
                )}
              </span>
            </button>

            {isExpanded && (
              <div className="border-t border-edge bg-code px-3.5 py-3 text-xs">
                <div className="mb-2 flex flex-wrap gap-4 font-mono text-[11px] text-fg-muted">
                  <span>Event ID: {event.id}</span>
                  <span>Timestamp: {event.created_at}</span>
                </div>
                {hasDetails ? (
                  <pre className="max-h-60 overflow-auto rounded-md border border-edge bg-surface p-2.5 font-mono text-[11px] leading-5 text-fg-secondary">
                    {JSON.stringify(event.details, null, 2)}
                  </pre>
                ) : (
                  <p className="text-[11px] text-fg-muted">
                    No additional payload details.
                  </p>
                )}
              </div>
            )}
          </li>
        );
      })}
    </ol>
  );
}
