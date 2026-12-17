import { FileText, Search } from "lucide-react";
import type { RepositorySearchResult } from "../types/project";

interface SearchResultsPanelProps {
  result: RepositorySearchResult | null;
  loading: boolean;
  error: string | null;
  onSelectFile?: (filePath: string) => void;
}

export function SearchResultsPanel({
  result,
  loading,
  error,
  onSelectFile,
}: SearchResultsPanelProps) {
  if (loading) {
    return (
      <div className="rounded-lg border border-edge bg-surface-secondary p-4 text-xs text-fg-secondary">
        Searching repository source files…
      </div>
    );
  }

  if (error) {
    return (
      <div
        role="alert"
        className="rounded-lg border border-status-danger-edge bg-status-danger-bg p-4 text-xs text-status-danger-fg"
      >
        {error}
      </div>
    );
  }

  if (!result) {
    return (
      <div className="flex flex-col items-center justify-center rounded-lg border border-dashed border-edge-strong bg-surface-secondary p-6 text-center text-xs text-fg-secondary">
        <Search className="mb-2 h-5 w-5 text-fg-muted" aria-hidden="true" />
        <p>Enter a function name, symbol, or keyword to search source files.</p>
      </div>
    );
  }

  if (result.matches.length === 0) {
    return (
      <div className="rounded-lg border border-edge bg-surface-secondary p-4 text-xs text-fg-secondary">
        No matches found for{" "}
        <code className="rounded bg-code px-1.5 py-0.5 font-mono text-fg">
          {result.query}
        </code>{" "}
        ({result.files_scanned} files scanned, {result.files_skipped} skipped).
      </div>
    );
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-fg-secondary">
        <span>
          <strong className="text-fg">{result.total_matches}</strong> match
          {result.total_matches === 1 ? "" : "es"} across {result.files_scanned}{" "}
          scanned files
          {result.files_skipped > 0 ? ` (${result.files_skipped} skipped)` : ""}
        </span>
        {result.truncated && (
          <span className="rounded border border-status-warning-edge bg-status-warning-bg px-2 py-0.5 text-[11px] font-medium text-status-warning-fg">
            Result limit reached
          </span>
        )}
      </div>

      <ul className="space-y-3">
        {result.matches.map((match, idx) => (
          <li
            key={`${match.file_path}:${match.line_number}:${idx}`}
            className="overflow-hidden rounded-lg border border-edge bg-code"
          >
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-edge bg-code-header px-3 py-2 text-xs">
              <button
                type="button"
                onClick={() => onSelectFile?.(match.file_path)}
                className="dp-focus inline-flex items-center gap-1.5 font-mono font-medium text-fg hover:underline"
              >
                <FileText className="h-3.5 w-3.5 text-fg-secondary" aria-hidden="true" />
                {match.file_path}
              </button>
              <span className="font-mono text-[11px] text-fg-muted">
                Line {match.line_number}
                {match.language ? ` · ${match.language}` : ""}
              </span>
            </div>

            <pre className="overflow-x-auto p-3 text-xs leading-5">
              {match.snippet.map((line) => (
                <div
                  key={line.line_number}
                  className={`flex gap-3 rounded px-1.5 ${
                    line.is_match
                      ? "bg-code-match font-medium text-fg"
                      : "text-fg-secondary"
                  }`}
                >
                  <span className="w-8 shrink-0 select-none text-right font-mono text-[11px] text-code-gutter">
                    {line.line_number}
                  </span>
                  <code className="font-mono whitespace-pre">{line.content}</code>
                </div>
              ))}
            </pre>
          </li>
        ))}
      </ul>
    </div>
  );
}
