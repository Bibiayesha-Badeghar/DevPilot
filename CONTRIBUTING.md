# Contributing to DevPilot

Thank you for your interest in improving **DevPilot**.

## Development Principles

1. **Preserve Epistemic Honesty**: Never present static inferences or unverified hypotheses as confirmed facts. Always record failures, uncertainties, and incomplete evidence transparently.
2. **Keep Tool Boundaries Strict**: Investigation tools must remain read-only, respect `resolve_safe_repo_path`, and run strictly through `ToolRegistry`.
3. **Human Approval Before Disk Writes**: Any patch generation feature must produce reviewable diffs without modifying target repositories until explicitly approved.
4. **No Fabricated Test Results**: Verification statuses (`verified_fixed`, `fix_failed`, `failure_reproduced`, `unverified`) must reflect actual `pytest` execution outcomes.

## Local Setup

1. Copy `.env.example` to `.env` if needed (no API key is required for deterministic mode).
2. Create the Python virtual environment in `backend/.venv` and install `backend/requirements.txt`.
3. Install frontend dependencies with `npm --prefix frontend install`.

## Running Checks Before Submitting

```powershell
# Backend tests (use isolated tmp_path fixtures; never mutate user repositories)
backend\.venv\Scripts\python.exe -m pytest backend\tests -v

# Frontend unit tests, TypeScript check, and production build
npm --prefix frontend test
npm --prefix frontend run typecheck
npm --prefix frontend run build
```

Ensure `.env`, local SQLite databases (`backend/data/*.db`), and cache artifacts are not committed.
