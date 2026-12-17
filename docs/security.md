# Security Model & Limitations

DevPilot treats all repository paths, file contents, and natural-language bug reports as **untrusted input**.

## Implemented Controls

1. **Workspace Path Boundary Enforcement (`app/security/path_guard.py`)**
   - `validate_repo_root` requires an existing, readable, absolute directory path.
   - `resolve_safe_repo_path` rejects `..`, absolute paths, Windows drive-letter paths, null bytes, and symlinks whose resolved targets escape `repo_root`.
2. **Sensitive File & Directory Exclusions (`app/security/filters.py`)**
   - Excludes `.git`, `node_modules`, `.venv`, `venv`, `__pycache__`, `.pytest_cache`, `dist`, `build`, and similar generated/cache folders.
   - Blocks `.env`, `.env.*`, `*.pem`, `*.key`, `id_rsa*`, `secrets.*`, `*credentials*`, and private key files from tree listing, code search, file previews, and LLM contexts.
   - Applies regex credential redaction (`redact_secrets`) to search snippets and file excerpts.
3. **File Size & Binary Guards**
   - Skips binary files (by extension and null-byte probing) and files larger than `max_file_size_bytes` (default `512 KB`).
4. **Registered Tool Allowlist (`app/tools/base.py`)**
   - Agents can only invoke tools registered in `ToolRegistry` (`analyze_repository`, `search_code`, `inspect_code`). Unregistered tool requests from an LLM are blocked and logged as `tool_call_rejected`.
5. **Human-in-the-Loop Patch Gate & Integrity Checks (`app/services/patch_service.py`)**
   - Generating a patch never modifies disk.
   - `approve_and_apply_patch` verifies the target file's SHA-256 matches `original_sha256` (`409 Conflict` if modified externally) and stores a full `PatchBackup` snapshot before writing.
6. **Controlled Test Runner (`app/services/test_runner.py`)**
   - Uses `shell=False` with fixed `[sys.executable, "-m", "pytest", ...]`.
   - Rejects CLI flag arguments (leading `-`), shell metacharacters, non-`.py` paths, and out-of-bounds paths.
   - Strips `DEVPILOT_*` host variables from the subprocess environment and enforces a strict timeout (`test_timeout_seconds`).

## Explicit Security Limitations

- **Not a Kernel/VM Sandbox**: `python -m pytest` executes Python test and application code from the target repository in a local OS subprocess on the host machine. While environment variables are sanitized, working directory is pinned, and timeouts are enforced, malicious repository code can still perform local Python actions permitted to the user account. Container/VM isolation is recommended before analyzing untrusted third-party repositories.
- **Regex Secret Redaction**: Exclusion lists and regex redaction prevent accidental exposure of standard secrets, but custom or obfuscated secrets inside ordinary source files may not be detected.
- **No Authentication Layer**: The initial local-first prototype assumes single-developer localhost usage without multi-user auth/RBAC.
