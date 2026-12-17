# Engineering Design Decisions

1. **Epistemic Discipline as First-Class Schema Fields**
   - Rather than returning a free-form markdown blob from an agent, `Investigation` and `InvestigationReportResponse` explicitly separate `confirmed_facts`, `observed_evidence`, `hypothesis`, `hypothesis_verified`, `confidence_level`, and `missing_information`. Only a passing post-patch `pytest` execution sets `hypothesis_verified = True`.

2. **Provider-Agnostic LLM Layer with Explicit Deterministic Fallback**
   - Using `httpx` REST adapters for OpenAI-compatible, Gemini, and Anthropic endpoints avoids heavy vendor SDK lock-in. When no API key is configured—or when an API call returns a transient capacity error such as HTTP `503` after bounded retry—DevPilot transitions cleanly to `deterministic_limited` mode and records that transition in the timeline rather than faking AI output.

3. **SQLite + Idempotent Schema Migration**
   - SQLite provides zero-configuration persistence across projects, timelines, evidence, patches, backups, and test runs. A lightweight `PRAGMA table_info` migration step inside `init_db()` ensures existing local `devpilot.db` files upgrade safely across phases.

4. **Content-Snapshot Backups Alongside Optional Git Metadata**
   - Relying solely on `git checkout` fails when a local folder is not a Git repository or has uncommitted changes. Storing exact pre-patch content in `PatchBackup` (alongside optional `git rev-parse HEAD` metadata) guarantees deterministic one-click rollback for any local folder.

5. **JUnit XML Parsing for `pytest` Counts**
   - Passing `--junitxml` to a temporary directory allows exact extraction of `total`, `passed`, `failed`, `skipped`, and `errors` counts without brittle stdout regex scraping.
