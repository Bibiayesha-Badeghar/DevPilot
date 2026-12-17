# DevPilot Architecture

## High-Level System Diagram

```text
+-----------------------------------------------------------------------+
|                    Frontend (React + TypeScript)                      |
|  ProjectWorkspace | RepositoryExplorer | InvestigationWorkspace       |
|  TimelineList | EvidencePanel | PatchReview | TestRunner | Report     |
+-----------------------------------+-----------------------------------+
                                    | HTTP / JSON (/api/*)
+-----------------------------------v-----------------------------------+
|                         FastAPI Application                           |
|  api/routes/health.py | projects.py | investigations.py               |
+--------+--------------------------+-------------------------+---------+
         |                          |                         |
         v                          v                         v
+-------------------+    +---------------------+    +-------------------+
| Security Layer    |    | Agent Orchestration |    | Patch & Verify    |
| - path_guard.py   |    | - orchestrator.py   |    | - patch_service   |
| - filters.py      |    | - bug_investigator  |    | - patch_generator |
|                   |    | - evidence_collector|    | - test_runner     |
+--------+----------+    | - tools/repo_tools  |    | - verification_   |
         |               +----------+----------+    |   reporter        |
         |                          |               +---------+---------+
         |                          v                         |
         |               +---------------------+              |
         |               | LLM Abstraction     |              |
         |               | - GeminiProvider    |              |
         |               | - OpenAICompatible  |              |
         |               | - AnthropicProvider |              |
         |               | - Deterministic     |              |
         |               +---------------------+              |
         |                          |                         |
         +--------------------------+-------------------------+
                                    |
                                    v
                     +-----------------------------+
                     | SQLite (SQLAlchemy 2.0)     |
                     | projects, investigations,   |
                     | timeline_events,            |
                     | evidence_records,           |
                     | proposed_patches,           |
                     | patch_backups,              |
                     | test_executions,            |
                     | investigation_reports       |
                     +-----------------------------+
```

## Backend Module Responsibilities

- **`app/core/`**: Typed environment configuration (`config.py`) and structured JSON logging (`logging.py`).
- **`app/db/`**: SQLAlchemy engine, session factory, idempotent SQLite column migration, and initialization (`database.py`).
- **`app/models/`**: SQLAlchemy ORM models for projects, investigations, timeline events, evidence records, patches/backups, test executions, and reports.
- **`app/schemas/`**: Pydantic v2 request/response validation contracts.
- **`app/security/`**: Canonical path boundary enforcement (`path_guard.py`) and secret/binary/directory exclusion & redaction filters (`filters.py`).
- **`app/services/`**:
  - `project_service.py`: Project registration, duplicate detection, and overview refresh.
  - `repository_service.py`: Read-only summary scanning, directory tree generation, and bounded file previews.
  - `search_service.py`: Read-only source search with line-numbered contextual snippets.
  - `investigation_service.py`: Investigation queueing, history queries, and dynamic verification status computation.
  - `patch_service.py`: Unified diff persistence, SHA-256 pre-write check, backup creation, apply, reject, and rollback.
  - `test_runner.py`: Controlled `pytest` discovery and execution with JUnit XML parsing.
  - `llm/`: Provider-agnostic REST clients and deterministic fallback.
- **`app/tools/`**: Explicit tool contracts (`base.py`) and allowlisted `ToolRegistry` (`repo_tools.py`).
- **`app/agents/`**: `BugInvestigator`, `EvidenceCollector`, `InvestigationOrchestrator`, `PatchGenerator`, and `VerificationReporter`.
