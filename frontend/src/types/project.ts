export interface LanguageStat {
  language: string;
  file_count: number;
}

export interface ProjectSummary {
  id: string;
  name: string;
  repo_path: string;
  detected_languages: LanguageStat[];
  important_files: string[];
  file_count: number;
  read_only: boolean;
  inspection_note: string;
  created_at: string;
  updated_at: string;
}

export interface TreeNode {
  name: string;
  path: string;
  type: "directory" | "file";
  size_bytes: number | null;
  language: string | null;
  children: TreeNode[] | null;
}

export interface RepositoryTree {
  project_id: string;
  repo_path: string;
  root: TreeNode;
  total_files: number;
  total_directories: number;
  truncated: boolean;
  excluded_dirs_applied: string[];
}

export interface SnippetLine {
  line_number: number;
  content: string;
  is_match: boolean;
}

export interface SearchMatch {
  file_path: string;
  line_number: number;
  line_text: string;
  language: string | null;
  snippet: SnippetLine[];
}

export interface RepositorySearchResult {
  project_id: string;
  query: string;
  total_matches: number;
  truncated: boolean;
  files_scanned: number;
  files_skipped: number;
  matches: SearchMatch[];
}

export interface FileExcerpt {
  project_id: string;
  file_path: string;
  language: string | null;
  size_bytes: number;
  total_lines: number;
  start_line: number;
  end_line: number;
  lines: SnippetLine[];
  truncated: boolean;
}
