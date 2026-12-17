import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  AlertTriangle,
  Code2,
  Eye,
  FileCheck2,
  FolderGit2,
  FolderPlus,
  Loader2,
  RefreshCw,
  Search,
  Shield,
} from "lucide-react";
import { DirectoryTree } from "../components/DirectoryTree";
import { SearchResultsPanel } from "../components/SearchResultsPanel";
import { StatusBadge } from "../components/StatusBadge";
import {
  getProjectFiles,
  getProjectOverview,
  listProjects,
  readProjectFile,
  registerProject,
  searchProjectCode,
} from "../services/api";
import type {
  FileExcerpt,
  ProjectSummary,
  RepositorySearchResult,
  RepositoryTree,
} from "../types/project";

export function RepositoryExplorer() {
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [projectsLoading, setProjectsLoading] = useState<boolean>(true);
  const [projectsError, setProjectsError] = useState<string | null>(null);

  const [repoPathInput, setRepoPathInput] = useState<string>("");
  const [repoNameInput, setRepoNameInput] = useState<string>("");
  const [registering, setRegistering] = useState<boolean>(false);
  const [registerError, setRegisterError] = useState<string | null>(null);
  const [registerSuccess, setRegisterSuccess] = useState<string | null>(null);

  const [selectedProjectId, setSelectedProjectId] = useState<string | null>(null);
  const [activeProject, setActiveProject] = useState<ProjectSummary | null>(null);
  const [tree, setTree] = useState<RepositoryTree | null>(null);
  const [inspectionLoading, setInspectionLoading] = useState<boolean>(false);
  const [inspectionError, setInspectionError] = useState<string | null>(null);

  const [searchQuery, setSearchQuery] = useState<string>("");
  const [searchResult, setSearchResult] = useState<RepositorySearchResult | null>(null);
  const [searchLoading, setSearchLoading] = useState<boolean>(false);
  const [searchError, setSearchError] = useState<string | null>(null);

  const [selectedFilePath, setSelectedFilePath] = useState<string | null>(null);
  const [fileExcerpt, setFileExcerpt] = useState<FileExcerpt | null>(null);
  const [fileLoading, setFileLoading] = useState<boolean>(false);
  const [fileError, setFileError] = useState<string | null>(null);

  const loadProjects = useCallback(async (signal?: AbortSignal) => {
    setProjectsLoading(true);
    setProjectsError(null);
    try {
      const items = await listProjects(signal);
      setProjects(items);
      setSelectedProjectId((current) => {
        if (current && items.some((p) => p.id === current)) {
          return current;
        }
        return items[0]?.id ?? null;
      });
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        return;
      }
      setProjectsError(
        err instanceof Error ? err.message : "Failed to load registered repositories."
      );
    } finally {
      setProjectsLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadProjects(controller.signal);
    return () => controller.abort();
  }, [loadProjects]);

  const loadSelectedRepository = useCallback(
    async (projectId: string, signal?: AbortSignal) => {
      setInspectionLoading(true);
      setInspectionError(null);
      setSearchResult(null);
      setSearchError(null);
      setSelectedFilePath(null);
      setFileExcerpt(null);
      setFileError(null);

      try {
        const [overview, treeData] = await Promise.all([
          getProjectOverview(projectId, signal),
          getProjectFiles(projectId, signal),
        ]);
        setActiveProject(overview);
        setTree(treeData);
        setProjects((prev) =>
          prev.map((item) => (item.id === overview.id ? overview : item))
        );
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") {
          return;
        }
        setActiveProject(null);
        setTree(null);
        setInspectionError(
          err instanceof Error ? err.message : "Failed to inspect repository."
        );
      } finally {
        setInspectionLoading(false);
      }
    },
    []
  );

  useEffect(() => {
    if (!selectedProjectId) {
      setActiveProject(null);
      setTree(null);
      return;
    }
    const controller = new AbortController();
    void loadSelectedRepository(selectedProjectId, controller.signal);
    return () => controller.abort();
  }, [selectedProjectId, loadSelectedRepository]);

  const handleRegisterSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const trimmedPath = repoPathInput.trim();
    if (!trimmedPath) {
      setRegisterError("Enter an absolute local repository directory path.");
      setRegisterSuccess(null);
      return;
    }

    setRegistering(true);
    setRegisterError(null);
    setRegisterSuccess(null);

    try {
      const created = await registerProject(trimmedPath, repoNameInput);
      setProjects((prev) => [created, ...prev.filter((item) => item.id !== created.id)]);
      setSelectedProjectId(created.id);
      setRepoPathInput("");
      setRepoNameInput("");
      setRegisterSuccess(`Registered "${created.name}" (${created.file_count} inspectable files).`);
    } catch (err) {
      setRegisterError(
        err instanceof Error ? err.message : "Failed to register repository."
      );
    } finally {
      setRegistering(false);
    }
  };

  const handleSearchSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!selectedProjectId) return;
    const trimmedQuery = searchQuery.trim();
    if (!trimmedQuery) {
      setSearchError("Enter a search term.");
      return;
    }

    setSearchLoading(true);
    setSearchError(null);
    try {
      const response = await searchProjectCode(selectedProjectId, trimmedQuery);
      setSearchResult(response);
    } catch (err) {
      setSearchResult(null);
      setSearchError(
        err instanceof Error ? err.message : "Source code search failed."
      );
    } finally {
      setSearchLoading(false);
    }
  };

  const handleClearSearch = () => {
    setSearchQuery("");
    setSearchResult(null);
    setSearchError(null);
  };

  const handleSelectFile = async (filePath: string) => {
    if (!selectedProjectId) return;
    setSelectedFilePath(filePath);
    setFileLoading(true);
    setFileError(null);
    try {
      const excerpt = await readProjectFile(selectedProjectId, filePath);
      setFileExcerpt(excerpt);
    } catch (err) {
      setFileExcerpt(null);
      setFileError(
        err instanceof Error ? err.message : "Unable to read file preview."
      );
    } finally {
      setFileLoading(false);
    }
  };

  return (
    <div className="space-y-4">
      <section
        aria-labelledby="register-repo-heading"
        className="rounded-xl border border-edge bg-surface p-4"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5">
            <h2 id="register-repo-heading" className="text-sm font-semibold text-fg">
              Register Local Repository
            </h2>
            <p className="text-xs text-fg-secondary">
              Provide an absolute folder path for read-only structural and source inspection.
            </p>
          </div>
          <StatusBadge tone="neutral">
            <Shield className="h-3.5 w-3.5 text-fg-secondary" aria-hidden="true" />
            Read-only · No code execution
          </StatusBadge>
        </div>

        <form
          onSubmit={(e) => void handleRegisterSubmit(e)}
          className="mt-3 grid grid-cols-1 gap-2.5 md:grid-cols-[1fr_200px_auto]"
        >
          <div>
            <label htmlFor="repo-path-input" className="sr-only">
              Absolute repository folder path
            </label>
            <input
              id="repo-path-input"
              type="text"
              value={repoPathInput}
              onChange={(e) => setRepoPathInput(e.target.value)}
              placeholder="e.g. D:\path\to\local\repository"
              className="dp-focus w-full rounded-lg border border-input-edge bg-input px-3 py-1.5 font-mono text-xs text-fg placeholder:text-fg-muted"
            />
          </div>
          <div>
            <label htmlFor="repo-name-input" className="sr-only">
              Optional project name
            </label>
            <input
              id="repo-name-input"
              type="text"
              value={repoNameInput}
              onChange={(e) => setRepoNameInput(e.target.value)}
              placeholder="Project name (optional)"
              className="dp-focus w-full rounded-lg border border-input-edge bg-input px-3 py-1.5 text-xs text-fg placeholder:text-fg-muted"
            />
          </div>
          <button
            type="submit"
            disabled={registering}
            className="dp-focus inline-flex items-center justify-center gap-2 rounded-lg bg-btn-primary px-4 py-1.5 text-xs font-semibold text-btn-primary-fg transition-colors hover:bg-btn-primary-hover disabled:cursor-not-allowed disabled:bg-disabled disabled:text-disabled-fg"
          >
            {registering ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <FolderPlus className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            {registering ? "Registering..." : "Add Repository"}
          </button>
        </form>

        {registerError && (
          <div
            role="alert"
            className="mt-3 flex items-start gap-2 rounded-lg border border-status-danger-edge bg-status-danger-bg p-2.5 text-xs text-status-danger-fg"
          >
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            <span>{registerError}</span>
          </div>
        )}

        {registerSuccess && (
          <div
            role="status"
            className="mt-3 rounded-lg border border-status-success-edge bg-status-success-bg p-2.5 text-xs text-status-success-fg"
          >
            {registerSuccess}
          </div>
        )}
      </section>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[260px_1fr] lg:items-start">
        <div className="min-w-0 space-y-4">
          <section
            aria-labelledby="registered-repos-heading"
            className="rounded-xl border border-edge bg-surface p-4"
          >
            <div className="flex items-center justify-between">
              <h2
                id="registered-repos-heading"
                className="text-[11px] font-semibold uppercase tracking-wider text-fg-muted"
              >
                Registered Repositories
              </h2>
              <button
                type="button"
                onClick={() => void loadProjects()}
                disabled={projectsLoading}
                title="Refresh repository list"
                aria-label="Refresh repository list"
                className="dp-focus rounded p-1 text-fg-muted transition-colors hover:bg-hover hover:text-fg disabled:opacity-50"
              >
                <RefreshCw
                  className={`h-3.5 w-3.5 ${projectsLoading ? "animate-spin" : ""}`}
                  aria-hidden="true"
                />
              </button>
            </div>

            {projectsLoading && projects.length === 0 ? (
              <p className="mt-3 text-xs text-fg-muted">Loading repositories…</p>
            ) : projectsError ? (
              <div
                role="alert"
                className="mt-3 space-y-1.5 rounded-lg border border-status-danger-edge bg-status-danger-bg p-3 text-xs text-status-danger-fg"
              >
                <p className="font-medium">Unable to load repositories</p>
                <p className="opacity-90">{projectsError}</p>
              </div>
            ) : projects.length === 0 ? (
              <div className="mt-3 rounded-lg border border-dashed border-edge-strong bg-surface-secondary p-3.5 text-xs text-fg-secondary">
                No repositories registered yet. Add an absolute local path above to begin inspecting code.
              </div>
            ) : (
              <ul className="mt-3 max-h-[240px] space-y-2 overflow-y-auto pr-0.5">
                {projects.map((project) => {
                  const isSelected = project.id === selectedProjectId;
                  const primaryLang = project.detected_languages[0]?.language;
                  return (
                    <li key={project.id}>
                      <button
                        type="button"
                        onClick={() => setSelectedProjectId(project.id)}
                        className={`dp-focus w-full rounded-lg border p-2.5 text-left transition-colors ${
                          isSelected
                            ? "border-edge-strong bg-active"
                            : "border-edge bg-surface-secondary hover:bg-hover"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="flex items-center gap-2 truncate text-xs font-semibold text-fg">
                            <FolderGit2
                              className="h-3.5 w-3.5 shrink-0 text-fg-secondary"
                              aria-hidden="true"
                            />
                            <span className="truncate">{project.name}</span>
                          </span>
                          <span className="shrink-0 font-mono text-[11px] text-fg-muted">
                            {project.file_count} files
                          </span>
                        </div>
                        <p className="mt-1 truncate font-mono text-[11px] text-fg-muted">
                          {project.repo_path}
                        </p>
                        {primaryLang && (
                          <p className="mt-1 text-[11px] text-fg-muted">
                            Primary:{" "}
                            <span className="text-fg-secondary">{primaryLang}</span>
                          </p>
                        )}
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </section>

          {activeProject && !inspectionLoading && !inspectionError && (
            <section
              aria-labelledby="repo-overview-heading"
              className="space-y-3.5 rounded-xl border border-edge bg-surface p-4"
            >
              <div className="min-w-0">
                <h2 id="repo-overview-heading" className="truncate text-sm font-semibold text-fg">
                  {activeProject.name}
                </h2>
                <p className="mt-0.5 truncate font-mono text-[11px] text-fg-muted">
                  {activeProject.repo_path}
                </p>
                <div className="mt-2">
                  <StatusBadge tone="neutral">
                    <Code2 className="h-3.5 w-3.5 text-fg-secondary" aria-hidden="true" />
                    {activeProject.file_count} inspectable files
                  </StatusBadge>
                </div>
              </div>

              <p className="rounded-lg border border-edge bg-surface-secondary px-2.5 py-2 text-[11px] leading-4 text-fg-secondary">
                {activeProject.inspection_note}
              </p>

              <div>
                <h3 className="text-[11px] font-semibold uppercase tracking-wider text-fg-muted">
                  Detected Languages
                </h3>
                {activeProject.detected_languages.length === 0 ? (
                  <p className="mt-1.5 text-xs text-fg-muted">
                    No known source extensions detected.
                  </p>
                ) : (
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {activeProject.detected_languages.map((item) => (
                      <span
                        key={item.language}
                        className="inline-flex items-center gap-1.5 rounded-md border border-edge bg-surface-secondary px-2 py-0.5 text-[11px] text-fg"
                      >
                        <span>{item.language}</span>
                        <span className="font-mono text-fg-muted">
                          {item.file_count}
                        </span>
                      </span>
                    ))}
                  </div>
                )}
              </div>

              <div>
                <h3 className="text-[11px] font-semibold uppercase tracking-wider text-fg-muted">
                  Important Project Files
                </h3>
                {activeProject.important_files.length === 0 ? (
                  <p className="mt-1.5 text-xs text-fg-muted">
                    No standard manifest or README files detected.
                  </p>
                ) : (
                  <ul className="mt-2 flex flex-wrap gap-1.5">
                    {activeProject.important_files.map((file) => (
                      <li key={file}>
                        <button
                          type="button"
                          onClick={() => void handleSelectFile(file)}
                          className="dp-focus inline-flex items-center gap-1 rounded-md border border-edge bg-surface-secondary px-2 py-1 font-mono text-[11px] text-fg transition-colors hover:border-edge-strong hover:bg-hover"
                        >
                          <FileCheck2 className="h-3 w-3 text-fg-secondary" aria-hidden="true" />
                          {file}
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </section>
          )}
        </div>

        <div className="min-w-0">
          {!selectedProjectId && (
            <div className="rounded-xl border border-dashed border-edge-strong bg-surface p-8 text-center text-sm text-fg-secondary">
              Select or register a local repository to inspect its structure and search source code.
            </div>
          )}

          {selectedProjectId && inspectionLoading && (
            <div className="rounded-xl border border-edge bg-surface p-6 text-sm text-fg-secondary">
              Inspecting repository structure…
            </div>
          )}

          {selectedProjectId && inspectionError && (
            <div
              role="alert"
              className="rounded-xl border border-status-danger-edge bg-status-danger-bg p-5 text-sm text-status-danger-fg"
            >
              {inspectionError}
            </div>
          )}

          {activeProject && !inspectionLoading && !inspectionError && (
            <div className="grid grid-cols-1 gap-4 xl:grid-cols-[360px_1fr] xl:items-start">
              <div className="min-w-0 space-y-4">
                <section
                  aria-labelledby="dir-tree-heading"
                  className="rounded-xl border border-edge bg-surface p-4"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 id="dir-tree-heading" className="text-sm font-semibold text-fg">
                      Directory Tree
                    </h3>
                    {tree && (
                      <span className="font-mono text-[11px] text-fg-muted">
                        {tree.total_directories} dirs · {tree.total_files} files
                        {tree.truncated ? " (truncated)" : ""}
                      </span>
                    )}
                  </div>
                  <div className="mt-2.5 max-h-[250px] overflow-y-auto rounded-lg border border-edge bg-surface-secondary p-2">
                    {tree ? (
                      <DirectoryTree
                        root={tree.root}
                        selectedFilePath={selectedFilePath}
                        onSelectFile={(path) => void handleSelectFile(path)}
                      />
                    ) : null}
                  </div>
                </section>

                <section
                  aria-labelledby="code-search-heading"
                  className="rounded-xl border border-edge bg-surface p-4"
                >
                  <h3 id="code-search-heading" className="text-sm font-semibold text-fg">
                    Source Code Search
                  </h3>
                  <form
                    onSubmit={(e) => void handleSearchSubmit(e)}
                    className="mt-2.5 flex gap-2"
                  >
                    <label htmlFor="code-search-input" className="sr-only">
                      Search source code
                    </label>
                    <input
                      id="code-search-input"
                      type="text"
                      value={searchQuery}
                      onChange={(e) => setSearchQuery(e.target.value)}
                      placeholder="Search symbols, functions, or keywords…"
                      className="dp-focus min-w-0 flex-1 rounded-lg border border-input-edge bg-input px-2.5 py-1.5 text-xs text-fg placeholder:text-fg-muted"
                    />
                    <button
                      type="submit"
                      disabled={searchLoading}
                      className="dp-focus inline-flex shrink-0 items-center gap-1.5 rounded-lg bg-btn-primary px-3 py-1.5 text-xs font-semibold text-btn-primary-fg transition-colors hover:bg-btn-primary-hover disabled:cursor-not-allowed disabled:bg-disabled disabled:text-disabled-fg"
                    >
                      <Search className="h-3.5 w-3.5" aria-hidden="true" />
                      {searchLoading ? "Searching..." : "Search"}
                    </button>
                    {searchResult && (
                      <button
                        type="button"
                        onClick={handleClearSearch}
                        className="dp-focus shrink-0 rounded-lg border border-edge bg-btn-secondary px-2.5 py-1.5 text-xs text-btn-secondary-fg hover:bg-btn-secondary-hover"
                      >
                        Clear
                      </button>
                    )}
                  </form>

                  <div className="mt-3 max-h-[270px] overflow-y-auto">
                    <SearchResultsPanel
                      result={searchResult}
                      loading={searchLoading}
                      error={searchError}
                      onSelectFile={(path) => void handleSelectFile(path)}
                    />
                  </div>
                </section>
              </div>

              <section
                aria-labelledby="file-preview-heading"
                className="flex min-h-[420px] min-w-0 flex-col overflow-hidden rounded-xl border border-edge bg-surface p-4 xl:min-h-[600px]"
              >
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-edge pb-3">
                  <h3
                    id="file-preview-heading"
                    className="flex min-w-0 items-center gap-2 font-mono text-sm font-semibold text-fg"
                  >
                    <Eye className="h-4 w-4 shrink-0 text-fg-secondary" aria-hidden="true" />
                    <span className="truncate">{selectedFilePath ?? "File Source Preview"}</span>
                  </h3>
                  {fileExcerpt && (
                    <span className="shrink-0 font-mono text-xs text-fg-muted">
                      Lines {fileExcerpt.start_line}–{fileExcerpt.end_line} of{" "}
                      {fileExcerpt.total_lines}
                      {fileExcerpt.language ? ` · ${fileExcerpt.language}` : ""}
                    </span>
                  )}
                </div>

                {fileLoading ? (
                  <p className="mt-4 text-xs text-fg-muted">Reading file excerpt…</p>
                ) : fileError ? (
                  <div
                    role="alert"
                    className="mt-4 rounded-lg border border-status-danger-edge bg-status-danger-bg p-3 text-xs text-status-danger-fg"
                  >
                    {fileError}
                  </div>
                ) : fileExcerpt ? (
                  <pre className="mt-3 max-h-[540px] w-full flex-1 overflow-auto rounded-lg border border-edge bg-code p-3 text-xs leading-5">
                    {fileExcerpt.lines.map((line) => (
                      <div key={line.line_number} className="flex gap-3 px-1">
                        <span className="w-10 shrink-0 select-none text-right font-mono text-[11px] text-code-gutter">
                          {line.line_number}
                        </span>
                        <code className="font-mono whitespace-pre text-fg">
                          {line.content}
                        </code>
                      </div>
                    ))}
                  </pre>
                ) : (
                  <div className="mt-3 flex flex-1 flex-col items-center justify-center rounded-lg border border-dashed border-edge-strong bg-surface-secondary p-6 text-center text-xs text-fg-secondary">
                    <Code2 className="mb-2 h-6 w-6 text-fg-muted" aria-hidden="true" />
                    <p className="font-medium text-fg">No file selected</p>
                    <p className="mt-1 max-w-sm text-fg-muted">
                      Click any file in the Directory Tree, Important Project Files, or Search Results to inspect its lines side-by-side here.
                    </p>
                  </div>
                )}
              </section>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
