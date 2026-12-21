import { useEffect, useState } from "react";
import {
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  FileCode2,
  Loader2,
  Pause,
  Play,
  RotateCcw,
  SkipBack,
  SkipForward,
  XCircle,
} from "lucide-react";
import type { TimelineEvent, TimelineStatus } from "../types/investigation";
import { StatusBadge } from "./StatusBadge";

interface TimelineListProps {
  events: TimelineEvent[];
  activeIndex?: number | null;
  onActiveIndexChange?: (index: number | null) => void;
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

export function classifyTimelineStage(eventType: string): string {
  if (
    eventType.includes("created") ||
    eventType.includes("parsed") ||
    eventType.includes("started")
  ) {
    return "Bug Intake";
  }
  if (
    eventType.includes("repo") ||
    eventType.includes("search") ||
    eventType.includes("relevant_files")
  ) {
    return "Localization";
  }
  if (
    eventType.includes("inspected") ||
    eventType.includes("traced") ||
    eventType.includes("coverage")
  ) {
    return "Static Trace";
  }
  if (
    eventType.includes("hypothesis") ||
    eventType.includes("insufficient")
  ) {
    return "Root-Cause Assessment";
  }
  if (eventType.includes("patch")) {
    return "Patch Workflow";
  }
  if (eventType.includes("test") || eventType.includes("verification") || eventType.includes("report")) {
    return "Verification & Report";
  }
  return "Workflow Step";
}

export function TimelineList({
  events,
  activeIndex: controlledIndex,
  onActiveIndexChange,
}: TimelineListProps) {
  const [expandedIds, setExpandedIds] = useState<Record<string, boolean>>({});
  const [internalIndex, setInternalIndex] = useState<number | null>(null);
  const [isPlaying, setIsPlaying] = useState<boolean>(false);

  const activeIndex =
    controlledIndex !== undefined ? controlledIndex : internalIndex;

  const updateActiveIndex = (next: number | null) => {
    if (controlledIndex === undefined) {
      setInternalIndex(next);
    }
    onActiveIndexChange?.(next);
  };

  useEffect(() => {
    if (events.length === 0) {
      setIsPlaying(false);
      updateActiveIndex(null);
      return;
    }
    if (activeIndex !== null && activeIndex >= events.length) {
      updateActiveIndex(events.length - 1);
    }
  }, [events.length]);

  useEffect(() => {
    if (!isPlaying || events.length === 0) return;

    const timer = window.setInterval(() => {
      const current = activeIndex ?? -1;
      if (current >= events.length - 1) {
        setIsPlaying(false);
        return;
      }
      const next = current + 1;
      updateActiveIndex(next);
      const nextEvent = events[next];
      if (nextEvent) {
        setExpandedIds((prev) => ({ ...prev, [nextEvent.id]: true }));
      }
    }, 1400);

    return () => window.clearInterval(timer);
  }, [isPlaying, activeIndex, events]);

  const toggleEvent = (id: string) => {
    setExpandedIds((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const handleJump = (index: number) => {
    if (events.length === 0) return;
    const bounded = Math.max(0, Math.min(index, events.length - 1));
    setIsPlaying(false);
    updateActiveIndex(bounded);
    const target = events[bounded];
    if (target) {
      setExpandedIds((prev) => ({ ...prev, [target.id]: true }));
    }
  };

  const handleRewind = () => {
    handleJump(0);
  };

  const handleTogglePlay = () => {
    if (events.length === 0) return;
    if (isPlaying) {
      setIsPlaying(false);
      return;
    }
    if (activeIndex === null || activeIndex >= events.length - 1) {
      updateActiveIndex(0);
      const first = events[0];
      if (first) {
        setExpandedIds((prev) => ({ ...prev, [first.id]: true }));
      }
    }
    setIsPlaying(true);
  };

  if (events.length === 0) {
    return (
      <div className="rounded-lg border border-dashed border-edge-strong bg-surface-secondary p-4 text-xs text-fg-secondary">
        No timeline events recorded yet.
      </div>
    );
  }

  const activeEvent = activeIndex !== null ? events[activeIndex] ?? null : null;

  return (
    <div className="space-y-3">
      <div
        aria-label="Timeline replay controls"
        className="rounded-lg border border-edge bg-surface-secondary p-3 space-y-2.5"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={handleRewind}
              aria-label="Rewind to first step"
              title="Rewind to step #1"
              className="dp-focus inline-flex items-center gap-1 rounded-md border border-edge bg-btn-secondary px-2 py-1 text-[11px] font-medium text-btn-secondary-fg transition-colors hover:bg-btn-secondary-hover"
            >
              <RotateCcw className="h-3 w-3" aria-hidden="true" />
              Rewind
            </button>
            <button
              type="button"
              onClick={() => handleJump((activeIndex ?? 0) - 1)}
              disabled={activeIndex !== null && activeIndex <= 0}
              aria-label="Previous timeline step"
              className="dp-focus rounded-md border border-edge bg-btn-secondary p-1 text-btn-secondary-fg transition-colors hover:bg-btn-secondary-hover disabled:cursor-not-allowed disabled:opacity-40"
            >
              <SkipBack className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
            <button
              type="button"
              onClick={handleTogglePlay}
              aria-label={isPlaying ? "Pause timeline replay" : "Play timeline replay"}
              className="dp-focus inline-flex items-center gap-1 rounded-md bg-btn-primary px-2.5 py-1 text-[11px] font-semibold text-btn-primary-fg transition-colors hover:bg-btn-primary-hover"
            >
              {isPlaying ? (
                <Pause className="h-3 w-3" aria-hidden="true" />
              ) : (
                <Play className="h-3 w-3" aria-hidden="true" />
              )}
              {isPlaying ? "Pause" : "Replay"}
            </button>
            <button
              type="button"
              onClick={() =>
                handleJump(activeIndex === null ? 0 : activeIndex + 1)
              }
              disabled={activeIndex !== null && activeIndex >= events.length - 1}
              aria-label="Next timeline step"
              className="dp-focus rounded-md border border-edge bg-btn-secondary p-1 text-btn-secondary-fg transition-colors hover:bg-btn-secondary-hover disabled:cursor-not-allowed disabled:opacity-40"
            >
              <SkipForward className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          </div>

          <div className="flex items-center gap-2 text-[11px] text-fg-secondary">
            {activeEvent && (
              <span className="rounded border border-edge bg-surface px-1.5 py-0.5 font-medium text-fg">
                {classifyTimelineStage(activeEvent.event_type)}
              </span>
            )}
            <span className="font-mono text-fg-muted">
              {activeIndex !== null
                ? `Step ${activeIndex + 1} / ${events.length}`
                : `${events.length} steps`}
            </span>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <input
            type="range"
            min={0}
            max={Math.max(0, events.length - 1)}
            value={activeIndex ?? 0}
            onChange={(e) => handleJump(Number(e.target.value))}
            aria-label="Scrub investigation replay timeline"
            className="h-1.5 w-full cursor-pointer accent-fg"
          />
          {activeIndex !== null && (
            <button
              type="button"
              onClick={() => {
                setIsPlaying(false);
                updateActiveIndex(null);
              }}
              className="dp-focus shrink-0 rounded px-1.5 py-0.5 text-[11px] text-fg-muted hover:bg-hover hover:text-fg"
            >
              Clear
            </button>
          )}
        </div>
      </div>

      <ol aria-label="Investigation timeline" className="space-y-2.5">
        {events.map((event, index) => {
          const isExpanded = Boolean(expandedIds[event.id]);
          const isActiveStep = activeIndex === index;
          const isFutureInReplay = activeIndex !== null && index > activeIndex;
          const hasDetails = Object.keys(event.details || {}).length > 0;

          return (
            <li
              key={event.id}
              className={`rounded-lg border transition-colors ${
                isActiveStep
                  ? "border-edge-strong bg-active"
                  : isFutureInReplay
                    ? "border-edge bg-surface-secondary opacity-55 hover:opacity-100"
                    : "border-edge bg-surface-secondary hover:border-edge-strong"
              }`}
            >
              <button
                type="button"
                onClick={() => {
                  updateActiveIndex(index);
                  toggleEvent(event.id);
                }}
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
    </div>
  );
}
