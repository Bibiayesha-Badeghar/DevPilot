import { useState } from "react";
import { ChevronDown, ChevronRight, FileCode2, Folder, FolderOpen } from "lucide-react";
import type { TreeNode } from "../types/project";

interface DirectoryTreeProps {
  root: TreeNode;
  selectedFilePath: string | null;
  onSelectFile: (filePath: string) => void;
}

interface TreeNodeRowProps {
  node: TreeNode;
  depth: number;
  selectedFilePath: string | null;
  onSelectFile: (filePath: string) => void;
  defaultExpanded?: boolean;
}

function formatSize(sizeBytes: number | null): string {
  if (sizeBytes === null) return "";
  if (sizeBytes < 1024) return `${sizeBytes} B`;
  return `${(sizeBytes / 1024).toFixed(1)} KB`;
}

function TreeNodeRow({
  node,
  depth,
  selectedFilePath,
  onSelectFile,
  defaultExpanded = false,
}: TreeNodeRowProps) {
  const [expanded, setExpanded] = useState<boolean>(defaultExpanded);

  if (node.type === "directory") {
    const children = node.children ?? [];
    return (
      <li>
        <button
          type="button"
          onClick={() => setExpanded((prev) => !prev)}
          aria-expanded={expanded}
          style={{ paddingLeft: `${depth * 14 + 8}px` }}
          className="dp-focus flex w-full items-center gap-2 rounded-md py-1.5 pr-2 text-left text-xs font-medium text-fg transition-colors hover:bg-hover"
        >
          {expanded ? (
            <ChevronDown className="h-3.5 w-3.5 shrink-0 text-fg-muted" aria-hidden="true" />
          ) : (
            <ChevronRight className="h-3.5 w-3.5 shrink-0 text-fg-muted" aria-hidden="true" />
          )}
          {expanded ? (
            <FolderOpen className="h-3.5 w-3.5 shrink-0 text-fg-secondary" aria-hidden="true" />
          ) : (
            <Folder className="h-3.5 w-3.5 shrink-0 text-fg-muted" aria-hidden="true" />
          )}
          <span className="truncate font-mono">{node.name}</span>
          <span className="ml-auto text-[11px] text-fg-muted">{children.length}</span>
        </button>

        {expanded && children.length > 0 && (
          <ul className="space-y-0.5">
            {children.map((child) => (
              <TreeNodeRow
                key={child.path || child.name}
                node={child}
                depth={depth + 1}
                selectedFilePath={selectedFilePath}
                onSelectFile={onSelectFile}
                defaultExpanded={depth < 1 && (child.children?.length ?? 0) <= 60}
              />
            ))}
          </ul>
        )}
      </li>
    );
  }

  const isSelected = selectedFilePath === node.path;

  return (
    <li>
      <button
        type="button"
        onClick={() => onSelectFile(node.path)}
        style={{ paddingLeft: `${depth * 14 + 24}px` }}
        className={`dp-focus flex w-full items-center gap-2 rounded-md border py-1.5 pr-2 text-left text-xs transition-colors ${
          isSelected
            ? "border-edge-strong bg-active font-medium text-fg"
            : "border-transparent text-fg-secondary hover:bg-hover hover:text-fg"
        }`}
      >
        <FileCode2 className="h-3.5 w-3.5 shrink-0 text-fg-muted" aria-hidden="true" />
        <span className="truncate font-mono">{node.name}</span>
        <span className="ml-auto flex shrink-0 items-center gap-2 text-[11px] text-fg-muted">
          {node.language && <span>{node.language}</span>}
          {node.size_bytes !== null && <span>{formatSize(node.size_bytes)}</span>}
        </span>
      </button>
    </li>
  );
}

export function DirectoryTree({
  root,
  selectedFilePath,
  onSelectFile,
}: DirectoryTreeProps) {
  const topChildren = root.children ?? [];

  if (topChildren.length === 0) {
    return (
      <p className="rounded-lg border border-edge bg-surface p-4 text-xs text-fg-secondary">
        No inspectable files found after applying security and cache exclusions.
      </p>
    );
  }

  return (
    <ul aria-label="Repository directory tree" className="space-y-0.5">
      {topChildren.map((child) => (
        <TreeNodeRow
          key={child.path || child.name}
          node={child}
          depth={0}
          selectedFilePath={selectedFilePath}
          onSelectFile={onSelectFile}
          defaultExpanded={(child.children?.length ?? 0) <= 60}
        />
      ))}
    </ul>
  );
}
