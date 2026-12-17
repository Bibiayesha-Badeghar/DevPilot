# Security Policy

## Scope & Threat Model

DevPilot inspects local software repositories, processes natural-language bug reports, optionally calls configured third-party LLM APIs, proposes unified diffs, and optionally executes `python -m pytest` tests on developer-selected repositories.

All repository contents, paths, and bug reports are treated as **untrusted input**.

## Implemented Safeguards

- **Path Boundary Enforcement (`backend/app/security/path_guard.py`)**: Blocks relative paths at registration, rejects `..`, null bytes, Windows drive-letter escapes, and symlinks whose resolved targets escape the registered repository root.
- **Exclusion & Secret Filtering (`backend/app/security/filters.py`)**: Excludes `.git`, `node_modules`, `.venv`, build/cache directories, binary files, oversized files (default 512 KB), and common secret files (`.env`, `.env.*`, `*.pem`, `*.key`, `*.p8`, `credentials.*`, `secrets.*`, `.git-credentials`, `_netrc`, `id_rsa`, etc.). Redacts common inline secret/bearer/API-key patterns from search snippets, file previews, and HTTP error messages.
- **Registered Tool Allowlist (`backend/app/tools/base.py`)**: Agents may invoke only registered read-only tools (`analyze_repository`, `search_code`, `inspect_code`). Unregistered tool requests from an LLM are blocked and logged in the investigation timeline.
- **Human-in-the-Loop Patch Gate (`backend/app/services/patch_service.py`)**: Patch generation never writes to disk. Applying a patch requires explicit approval via `/approve`, verifies the file's SHA-256 hash matches `original_sha256` (`409 Conflict` if modified externally), and stores a pre-patch backup snapshot in SQLite (`PatchBackup`).
- **Controlled Subprocess Execution (`backend/app/services/test_runner.py`)**: Executes `[sys.executable, "-m", "pytest", ...]` with `shell=False`, validated `.py` test paths inside `repo_root`, flag/metacharacter rejection, timeout (`test_timeout_seconds`), and sanitized environment variables omitting `DEVPILOT_*` secrets.

## Known Security Boundaries (Read Carefully)

1. **Test Runner Is NOT an OS/Container Sandbox**: Allowlisting `python -m pytest` with `shell=False` and sanitized environment variables reduces command-injection and env-leak risks, **not** malicious repository execution risk. Test files (`test_*.py`, `conftest.py`) and imported code run under your local OS user permissions. Only run tests on repositories you trust or execute DevPilot inside an isolated container/VM.
2. **External LLM Calls**: When `DEVPILOT_LLM_API_KEY` is configured, bug reports, tool outputs, and candidate source excerpts (excluding blocked secret files) are transmitted to the configured LLM provider. Leave `DEVPILOT_LLM_API_KEY` empty to remain strictly offline in Deterministic Limited Mode.
3. **Local-Only Prototype**: DevPilot binds to `127.0.0.1` by default and does not include multi-user authentication or role-based access control. Do not expose the API publicly on untrusted networks without adding authentication and sandboxing.

## Reporting a Vulnerability

If you discover a security vulnerability in DevPilot, please avoid sharing sensitive credentials or exploit payloads publicly. Open a private issue/security advisory or report minimal reproduction steps to the repository maintainer.
