# DevPilot — Evidence-Driven Autonomous Software Debugging Agent

[![CI](https://github.com/Bibiayesha-Badeghar/DevPilot/actions/workflows/tests.yml/badge.svg)](https://github.com/Bibiayesha-Badeghar/DevPilot/actions/workflows/tests.yml)

A full-stack software debugging workbench that inspects local code repositories, traces multi-layer execution workflows, verifies evidence through registered static tools and human-approved `pytest` runs, and surfaces explicit epistemic certainty without fabricating root causes.

DevPilot is built as a portfolio-ready engineering showcase of observable AI agent workflows: repository registration, deterministic and LLM-assisted localization, AST relationship tracing, human-in-the-loop patch approval with backups/rollback, automated test execution, and structured reporting in a monochrome Dark/Light developer interface.

---

## Why DevPilot Is Different

Developers often cannot trust autonomous AI debugging tools when they guess fixes, mutate files silently, or claim tests pass without verification. DevPilot enforces **evidence-backed engineering**:

- Distinguishes **Confirmed Facts**, **Observed Evidence**, **Direct Calls vs. Inferred Relationships**, **Unverified Agent Hypotheses**, **Proposed Changes**, **Verified Outcomes**, and **Unresolved Uncertainties**.
- Refuses to invent a root cause when repository evidence is weak or incomplete—reporting **insufficient evidence** alongside what was searched and what remains unknown.
- Never modifies repository files without explicit human **Approve & Apply** confirmation and a SHA-256 pre-write check + SQLite backup.
- Never marks a bug fixed until an allowlisted `pytest` run executes and verifies the outcome.

---

## Features

- **Project Workspace & Repository Explorer**: Register local repositories via absolute path, inspect detected languages and manifests, browse an exclusion-filtered directory tree, search code with redacted contextual snippets, and preview source files side-by-side.
- **Interactive Bug Replay, Rewind & Git History**: Rewind or play back every recorded investigation frame step-by-step (`#1` intake → search → AST trace → hypothesis → patch proposal → approval/rollback → `pytest` verification) with a timeline scrubber, paired with bounded read-only `git log` commit history on localized files.
- **Multi-Stage Investigation & Epistemic Timeline**: Parses bug reports, extracts technical identifiers cleanly (filtering generic instruction filler words), ranks candidate files by architectural role, and persists every step in SQLite with expandable JSON payloads.
- **Read-Only Static AST & Workflow Tracing**: Distinguishes imports, unused imports, direct function calls, class inheritance, route handlers, frontend requests, test-to-implementation links, and unverified assumptions—without claiming runtime dataflow coverage.
- **Provider-Agnostic LLM Layer with Honest Fallback**: Supports Gemini, OpenAI-compatible, and Anthropic REST APIs via `.env`. Without an API key (or on transient error), DevPilot runs in **Deterministic Limited Analysis Mode** and surfaces that mode clearly in the UI.
- **Human-in-the-Loop Patch Review**: Generates unified diffs (`difflib`) with side-by-side `Original / Proposed` inspection, integrity locking via SHA-256, and one-click **Approve & Apply**, **Reject**, and **Rollback**.
- **Controlled `pytest` Test Runner & Final Report**: Discovers `.py` tests, runs allowlisted `python -m pytest` with sanitized environment variables, timeouts, and JUnit XML count parsing, and exports an 11-section structured JSON report.
- **Monochrome Dark, Light & System UI**: Developer-focused black/white/charcoal/neutral-grey design tokens with persistent `Dark` / `Light` / `System` theme switching, no-flash initialization, keyboard focus rings, and responsive wide layouts.

---

## Project Structure

```text
DevPilot/
├── .github/
│   └── workflows/
│       └── tests.yml                       # GitHub Actions CI (backend pytest + frontend Vitest/tsc/build)
├── backend/
│   ├── app/
│   │   ├── agents/                         # Bug investigator, orchestrator, evidence, patch, reporter
│   │   ├── api/routes/                     # FastAPI REST endpoints (/api/health, /projects, /investigations)
│   │   ├── core/                           # Environment settings and structured logging
│   │   ├── db/                             # SQLAlchemy 2.0 + SQLite session setup
│   │   ├── models/                         # ORM models (Project, Investigation, Evidence, Patch, TestExecution)
│   │   ├── schemas/                        # Pydantic v2 request/response contracts
│   │   ├── security/                       # Path traversal guard, file exclusions, secret redaction
│   │   ├── services/                       # Project, repository, search, investigation, patch, pytest runner, LLM
│   │   ├── tools/                          # Registered read-only tool registry (analyzer, search, AST)
│   │   └── main.py                         # FastAPI application entrypoint
│   ├── tests/                              # 53 automated backend pytest tests
│   └── requirements.txt                    # Python dependencies
├── frontend/
│   ├── src/
│   │   ├── components/                     # DirectoryTree, EvidencePanel, TimelineList, PatchReview, TestRunner, ThemeSwitcher
│   │   ├── features/                       # ProjectWorkspace, RepositoryExplorer, InvestigationWorkspace
│   │   ├── hooks/                          # useHealth, useInvestigationLive, useTheme
│   │   ├── pages/                          # FoundationDashboard shell
│   │   ├── services/                       # Typed REST API client
│   │   ├── types/                          # TypeScript domain contracts
│   │   ├── App.tsx                         # Application root
│   │   └── index.css                       # Semantic Dark/Light CSS tokens & Tailwind v4 @theme
│   ├── index.html                          # Synchronous no-flash theme boot script
│   └── package.json                        # React 19, Vite, Vitest, TypeScript config
├── docs/
│   ├── api.md                              # REST API specification
│   ├── architecture.md                     # Module & agent architecture
│   ├── design-decisions.md                 # Engineering trade-offs
│   ├── sample-investigation.md             # End-to-end sample walkthrough
│   └── security.md                         # Security boundaries & threat model
├── sample_repositories/
│   └── checkout_service/                   # Deterministic buggy Python fixture for instant demos
├── .env.example                            # Safe environment template (no secrets)
├── .gitignore                              # Excludes venv, node_modules, SQLite DBs, .env, caches
├── CONTRIBUTING.md                         # Local contribution workflow
└── SECURITY.md                             # Responsible disclosure & security boundaries
```

Generated local files such as `.env`, `backend/.venv/`, `backend/data/*.db`, `frontend/node_modules/`, and `frontend/dist/` are intentionally ignored by Git.

---

## Demo & Screenshots

> Tip: Drag and drop a short `.mp4` screen recording directly into your GitHub `README.md` editor (GitHub hosts it automatically), or capture Light/Dark screenshots under a `screenshots/` folder and link them here:
>
> - Recommended 45-second walkthrough: register `sample_repositories/checkout_service` -> run a bug investigation -> inspect **Timeline & Evidence** -> toggle **Patch Review** (`Original / Proposed`) -> **Approve & Apply** -> run `pytest` verification -> toggle Dark/Light theme.

---

## Architecture

```mermaid
flowchart LR
    UI["Frontend (React + TypeScript + Vite)"] -->|REST + Live Polling| API["FastAPI Backend (/api)"]
    API --> SEC["Security Guard (Path Bounds, Exclusions, Redaction)"]
    API --> ORCH["Investigation Orchestrator & Agents"]
    ORCH --> TOOLS["Registered Tool Registry (Analyzer, Search, AST Inspect)"]
    ORCH --> LLM["LLM Provider Abstraction / Deterministic AST Fallback"]
    API --> PATCH["Patch Service (Diff, SHA-256 Lock, Backup, Rollback)"]
    API --> TEST["Controlled Pytest Runner (Allowlist, Timeout, JUnit XML)"]
    ORCH --> DB["SQLite (SQLAlchemy ORM)"]
    PATCH --> DB
    TEST --> DB
```

See [docs/architecture.md](docs/architecture.md) for the detailed module breakdown.

---

## Technology Stack

| Layer | Tools |
| :--- | :--- |
| **Backend API** | Python 3.13, FastAPI, Uvicorn, Pydantic v2, pydantic-settings |
| **Persistence** | SQLAlchemy 2.0, SQLite |
| **Static Analysis & Agents** | Python AST inspection, registered read-only tools, httpx LLM abstraction |
| **Frontend** | React 19, TypeScript, Vite, Tailwind CSS v4, Lucide Icons |
| **Testing & CI/CD** | pytest (53 tests), Vitest & Testing Library (16 tests), GitHub Actions |

---

## Setup & Running Locally

### 1. Environment Configuration

Copy `.env.example` to `.env` only if you want to customize runtime settings or configure an LLM provider (defaults work out-of-the-box in Deterministic Limited Mode):

```powershell
Copy-Item .env.example .env
```

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `DEVPILOT_DATABASE_URL` | `sqlite:///./data/devpilot.db` | SQLite database path |
| `DEVPILOT_CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Allowed frontend origins |
| `DEVPILOT_LLM_PROVIDER` | *(empty)* | `gemini`, `openai_compatible`, or `anthropic` |
| `DEVPILOT_LLM_API_KEY` | *(empty)* | API key (leave empty for deterministic mode) |
| `DEVPILOT_LLM_MODEL` | *(empty)* | Model name (e.g. `gemini-2.5-flash`, `gpt-4o-mini`) |
| `DEVPILOT_LLM_BASE_URL` | *(empty)* | Optional custom API base URL |

### 2. Backend Setup & Startup

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Interactive OpenAPI documentation runs at `http://127.0.0.1:8000/docs`.

### 3. Frontend Setup & Startup

```powershell
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173` in your browser. Vite proxies `/api/*` requests to `http://127.0.0.1:8000`.

---

## Running Tests

```powershell
# Backend test suite (53 tests: security, repo explorer, localization, regression workflows, git history, LLM fallback, patch & pytest runner)
backend\.venv\Scripts\python.exe -m pytest backend\tests -v

# Frontend unit tests (16 tests across all panels, replay controls, and theme switching)
npm --prefix frontend test

# Frontend TypeScript check & production build
npm --prefix frontend run typecheck
npm --prefix frontend run build
```

---

## API Summary

| Endpoint | Method | Purpose |
| :--- | :--- | :--- |
| `/api/health` | `GET` | SQLite health check and active analysis mode |
| `/api/projects` | `GET`, `POST` | List or register a validated local repository path |
| `/api/projects/{id}/files` | `GET` | Return exclusion-filtered hierarchical directory tree |
| `/api/projects/{id}/search` | `GET` | Search non-secret text files with contextual snippets |
| `/api/projects/{id}/file` | `GET` | Bounded line-numbered source excerpt reader |
| `/api/investigations` | `GET`, `POST` | Start or list bug investigations |
| `/api/investigations/{id}/timeline` | `GET` | Chronological execution timeline events |
| `/api/investigations/{id}/evidence` | `GET` | Confirmed facts and observed code evidence |
| `/api/investigations/{id}/git-history` | `GET` | Bounded read-only Git commit log for localized files |
| `/api/investigations/{id}/patch` | `GET` | Latest proposed patch, unified diff, and backup status |
| `/api/investigations/{id}/approve` | `POST` | Human-gated patch application with SHA-256 verification |
| `/api/investigations/{id}/reject` | `POST` | Reject proposed patch without modifying files |
| `/api/investigations/{id}/rollback` | `POST` | Restore pre-patch backup from SQLite |
| `/api/investigations/{id}/run-tests` | `POST` | Execute allowlisted `pytest` verification run |
| `/api/investigations/{id}/report` | `GET` | Compile 11-section investigation report |

Full endpoint details are documented in [docs/api.md](docs/api.md).

---

## Security & Known Limitations

- **Local Subprocess Execution**: `pytest` executes via `python -m pytest` with `shell=False`, allowlisted `.py` paths, sanitized environment variables, and timeouts—it is **not** a container or OS VM sandbox. Only run tests against trusted repositories. See [docs/security.md](docs/security.md).
- **Deterministic Patch Scope**: Without an LLM API key, automated patch synthesis covers verified AST duplicate-call patterns; other defects honestly report `not_available` instead of guessing edits.
- **Test Runner Language Scope**: Code browsing supports many languages, while automated verification currently runs Python (`pytest`).

---

## Documentation Index

- [Architecture Overview](docs/architecture.md)
- [REST API Reference](docs/api.md)
- [Security Model & Limitations](docs/security.md)
- [Engineering Design Decisions](docs/design-decisions.md)
- [Sample Investigation Walkthrough](docs/sample-investigation.md)
- [Sample Buggy Repository](sample_repositories/checkout_service/README.md)

---

## Skills Demonstrated

- **Agentic & Deterministic Engineering**: Multi-stage bug localization, static Python AST analysis, and strict separation of confirmed evidence vs. unverified hypotheses.
- **Application Security**: Canonical path containment, symlink escape checks, sensitive-file exclusions, API key redaction, and SHA-256 integrity checks before patch writes.
- **Full-Stack Architecture**: FastAPI + Pydantic v2 + SQLAlchemy 2.0/SQLite paired with React 19 + TypeScript + Tailwind CSS v4 semantic design tokens.
- **Testing & CI/CD**: 69 automated backend + frontend tests, TypeScript verification, and GitHub Actions CI workflows.

---

## Future Improvements

1. Ephemeral container/sandbox execution backend for untrusted repository test runs.
2. Multi-file patch proposals and expanded deterministic AST fix patterns.
3. Support for JavaScript/TypeScript test runners (`vitest` / `jest`) and Server-Sent Events (SSE) progress streaming.

---

## Author

**Bibiayesha Badeghar**

- GitHub: [@Bibiayesha-Badeghar](https://github.com/Bibiayesha-Badeghar)
