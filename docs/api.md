# DevPilot REST API Reference

Base URL: `http://127.0.0.1:8000` (OpenAPI interactive docs at `/docs`).

## System

- `GET /api/health`
  - Verifies SQLite connectivity (`SELECT 1`) and returns backend status, `llm_configured`, and `analysis_mode` (`deterministic_limited` or `llm_assisted`).

## Projects & Repository Explorer

- `POST /api/projects`
  - Body: `{ "repo_path": "D:\\abs\\path", "name": "Optional Name" }`
  - Validates absolute directory path, performs read-only summary scan, persists `Project`, returns `201 Created` (`400`/`403` invalid/inaccessible, `409` duplicate).
- `GET /api/projects`
  - Lists all registered projects ordered newest first.
- `GET /api/projects/{project_id}`
  - Refreshes and returns project overview, detected languages, important files, and read-only note (`404` if missing).
- `GET /api/projects/{project_id}/files`
  - Returns exclusion-filtered hierarchical `TreeNode` directory tree.
- `GET /api/projects/{project_id}/search?q=...&limit=50&context_lines=2&case_sensitive=false`
  - Searches non-secret text files and returns matching paths, 1-based line numbers, and redacted contextual snippets.
- `GET /api/projects/{project_id}/file?path=...&start_line=1&end_line=200`
  - Reads a bounded line-numbered text excerpt after path traversal, secret, binary (`415`), and size-limit (`413`) checks.

## Investigations, Timeline & Evidence

- `POST /api/investigations`
  - Body: `{ "project_id": "...", "bug_report": "...", "title": "...", "expected_behavior": "..." }`
  - Creates a `pending` investigation, writes `investigation_created` timeline event, schedules background orchestration, returns `201 Created`.
- `GET /api/investigations?project_id=...`
  - Lists investigation history (optionally filtered by `project_id`).
- `GET /api/investigations/{investigation_id}`
  - Returns live investigation progress, status, confirmed facts, unverified hypothesis, confidence level/explanation, missing information, relevant files, and `hypothesis_verified`.
- `GET /api/investigations/{investigation_id}/timeline`
  - Returns chronological `TimelineEvent` records ordered by `sequence_number`.
- `GET /api/investigations/{investigation_id}/evidence`
  - Returns `EvidenceRecord` items separated into `confirmed_fact` and `observed_evidence`.
- `GET /api/investigations/{investigation_id}/git-history?limit=12`
  - Returns bounded read-only Git commit history touching localized `relevant_files` (`git_available: false` cleanly for non-Git directories).

## Patch Review, Approval & Rollback

- `GET /api/investigations/{investigation_id}/patch`
  - Returns latest `ProposedPatch` (`pending_approval`, `approved_applied`, `rejected`, `rolled_back`, or `not_available`), unified diff, original/proposed code, evidence, risks, and `backup_available`.
- `POST /api/investigations/{investigation_id}/patch/generate`
  - Regenerates a proposed patch (`409` if an applied patch has not been rolled back).
- `POST /api/investigations/{investigation_id}/approve`
  - Body (optional): `{ "note": "..." }`
  - Verifies target file SHA-256 matches baseline (`409` on external edit), saves `PatchBackup`, applies change to disk, records `patch_applied`.
- `POST /api/investigations/{investigation_id}/reject`
  - Marks patch `rejected` without touching repository files.
- `POST /api/investigations/{investigation_id}/rollback`
  - Restores exact `backup_content` from `PatchBackup` and marks patch `rolled_back`.

## Verification & Final Report

- `GET /api/investigations/{investigation_id}/tests`
  - Lists discovered `.py` test files and past `TestExecution` runs.
- `POST /api/investigations/{investigation_id}/run-tests`
  - Body (optional): `{ "test_paths": ["tests/test_calculator.py"] }`
  - Runs allowlisted `python -m pytest`, captures stdout/stderr/exit code/duration/counts, records `tests_executed` & `verification_recorded` timeline events.
- `GET /api/investigations/{investigation_id}/report`
  - Compiles, persists, and returns the 11-section `InvestigationReportResponse`.
