# Phase 2 verification

Run on 2026-12-09 against the development stack (PostgreSQL 16 in Docker).

| Requirement | How it was checked | Result |
|-------------|--------------------|--------|
| SQLAlchemy models for 15 entities | All models map; schema builds on PostgreSQL and SQLite | Pass |
| Alembic migration | `8c04204fb64e` applied to the live database; `alembic check` reports no difference from the models | Pass |
| Migration keeps existing data | Scratch database seeded with Phase 1 rows → upgrade: names, industry, status, websites (primary/verified flags → `website_type`/`verification_status`) and audit JSON preserved; downgrade restores the old columns and values; upgrade again succeeds | Pass |
| Foreign keys and cascades | Model tests: deleting a company row removes its websites, jobs, documents, research, qualifications, opportunities and contacts; deleting a user clears links only | Pass |
| Constraints | Tests: active domain unique (soft-deleted ignored), one domain per company, `icp_score` 0–100, website contacts need a source document, single active ICP, unique ICP version, unique user email | Pass |
| Pagination, filtering, sorting | API tests for every filter, sort order, page boundaries and limits | Pass |
| Duplicate detection, no automatic merging | Same domain → 409 with existing id (including secondary websites and URL variants); same name → created and flagged; different country → not flagged; manual "reviewed distinct" kept | Pass |
| Name and URL normalization | Unit tests for names, websites and LinkedIn URLs | Pass |
| APIs: POST, GET list, GET, PATCH, DELETE, GET research | API tests, including 404s, partial updates, null clearing and soft delete | Pass |
| Whole stack still healthy | `scripts/verify-stack.sh`: all checks pass, including data surviving a restart | Pass |

Totals: 72 backend tests pass on PostgreSQL in Docker; ruff lint and format clean; frontend typecheck clean.

Not covered: the new company screens were checked for loading but not clicked through in a browser, to avoid
writing test data to the live database; the same flows are covered by the API tests.
