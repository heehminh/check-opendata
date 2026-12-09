# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

This service checks Korail open data for consistency. It collects the Korail public-data catalog, downloads each CSV from data.go.kr, runs validation rules on it, and shows a dashboard of the cells that need fixing. README.md is the user-facing spec, written in Korean: features, all 22 rules, the backup and restore procedure, and the `STORE_FILES` behaviour. Code comments, UI text and commit messages are in Korean too, so keep them in Korean.

## Commands

```powershell
docker compose up -d --build          # db / backend(:8000, /docs) / frontend(nginx :8080) / backup
# Backend tests and lint (app/ and tests/ are bind-mounted, so no rebuild is needed)
docker compose run --rm --no-deps backend sh -c "pytest -q && ruff check app tests"
docker compose run --rm --no-deps backend pytest -q tests/test_validation.py::test_type_mismatch_and_dates   # single test
# Migration after changing a model in app/db/models.py
docker compose run --rm backend alembic revision --autogenerate -m "설명"
# Frontend (vitest + tsc). The dev server proxies /api to localhost:8000
cd frontend; npm test; npm run typecheck; npm run dev
```

Backend tests are pure logic and need no DB. If `backend/.venv` exists, you can run them without Docker from `backend/`: `.venv\Scripts\python.exe -m pytest -q` and `.venv\Scripts\ruff.exe check app tests`. Ruff uses a 120-character line length with rules E, F, I, UP, B and SIM.

## Architecture

**Pipeline:** `sources/` (catalog and download) → `parsing/` (bytes → `Table`) → `validation/` (rules → `IssueRecord`s) → `services/` (writes to the DB) → `api/` → React.

- **`sources/`**: `DataSource` interface in `base.py`. `korail.py` reads the catalog API and `datagokr.py` scrapes the data.go.kr detail page: download flow, the portal's total row count ('전체 행'), and column definitions (type, max length, format mask). The column definitions become `portal_meta`, which the M001 and C001–C004 rules use. `http.py` handles rate limiting and retries. Keep requests spaced out so the portal is not overloaded.
- **`parsing/`**: `PARSERS` registry keyed by extension (csv, dbf). A `Table` is format-agnostic. ZIP is not a parser: `archive.py` extracts the table members (CSV/DBF, with the dbf encoding taken from the sibling `.cpg`), and `review_service` creates one ORIGINAL `DatasetVersion` per member (`member_path`, plus `container_sha256` for the whole ZIP). `version_service.current_originals()` returns every table of the latest download, and `Dataset.error_count`/`warning_count`/`info_count` hold their summed counts for the list view. Row indexes start at 0 and exclude the header, but the UI shows the first data row as row 1.
- **`validation/`**: `engine.validate()` is pure and has no DB access. It runs every rule registered with `@register` (`registry.py`; modules under `rules/` are imported automatically). It caps output at `max_issues_per_rule`, and a rule that throws is recorded in `summary.rule_errors` without stopping the other rules. `ValidationContext` caches `profiles` (column type inference in `profile.py`, shared by many rules) and `column_specs` (the portal definitions matched to the header). Rules can append column-level fix proposals to `ctx.spec_fixes`. A column that mostly violates its spec gets one column-level issue plus a spec fix, not per-cell issues; the thresholds are the `SPEC_*` settings described in README. `IssueRecord.suggestion` is an auto-fix value used to pre-fill edit mode. Set it only when the fix is certain.
- **Dismissals:** a dismissal is stored as a fingerprint of rule + column + row content plus `variant`. It therefore survives revalidation and new versions, and reappears when the row content changes. `variant` must stay stable when one rule reports several problems in the same cell.
- **Versions and file content:** each `Dataset` has `DatasetVersion`s, which are either portal originals or user revisions. Each version has `ValidationRun`s, and each run has `Issue`s. With `STORE_FILES=false` (the default) no files are written. `services/content.py` re-downloads originals and checks that the sha256 matches the reviewed content. It keeps tables in an LRU `TableCache`, where revisions are pinned because they exist only in memory. When content can't be served, it raises `FileContentUnavailable`, which maps to an HTTP status.
- **Jobs:** `services/job_runner.py` runs on a single-worker thread pool, so only one job runs at a time and progress is written to the `jobs` table, which the UI polls. `recover_interrupted_jobs()` runs at startup. `scheduler.py` (APScheduler) runs the daily job from `SCHEDULE_CRON`, plus a catch-up run and a misfire grace window for a PC that was off or asleep.
- **Dataset status flow:** 미검토 → 검토완료 → 재검토필요 when the portal's modified date changes. Separate states are 원본확인필요 (no file on the portal, or the real format differs from the catalog) and 수집오류 (temporary, retried later). Notes written by the system start with `[자동]`.
- **Config:** `core/config.py` uses pydantic-settings, so every threshold, request interval and schedule can be overridden with an environment variable.
- **Frontend:** `api/` holds the client, types and React Query hooks. `features/grid` is the AG Grid view with cell highlighting and editing. `features/issues` is the issue index and issue panel. `features/edit` is edit-mode navigation. `features/notes` is the notes panel. Files over 50,000 rows are shown in 50,000-row segments, and jumping to an issue or note in another segment switches to that segment.

## Environment notes

- On a network with HTTPS inspection, put the root CA in `certs/` (gitignored, see certs/README.md) so Docker builds and portal downloads work.
- Never run `docker compose down -v`: it deletes the DB and file volumes. Backups go to `backups/db/*.dump` (see README for restore).
