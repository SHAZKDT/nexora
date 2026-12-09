# Phase 3 verification

Run on 2026-12-09 against the development stack (PostgreSQL 16, Redis, Celery worker, Next.js dev server).

## Acceptance criteria (exercised in the browser against the running stack)

A workbook `E2E prospects.xlsx` (7 rows: good rows, a missing name, an `ftp://` website, a domain repeated
from an earlier row, a same-name company, and a cell holding `=HYPERLINK(...)` as text) was dropped onto the
Imports page.

| Criterion | Result |
|-----------|--------|
| Upload an Excel file | Drag and drop uploaded it through the frontend proxy; the mapping step opened | Pass |
| Preview company rows | All 7 rows shown, with each column marked as imported to a field or not imported | Pass |
| Map columns | All 7 fields were suggested correctly from non-standard headers (`Account Name`, `URL`, `Sector`, `HQ Country`, `Town`, `LinkedIn Profile`, `Comments`); `Owner` left unmapped | Pass |
| Import valid companies | The Celery worker imported 4 companies (one flagged) | Pass |
| View duplicate warnings | 1 duplicate skipped with a link to the existing company; 1 possible duplicate imported with a link to both companies | Pass |
| View invalid rows | 2 invalid rows with field and reason ("Company name is required", "Only http and https URLs are allowed") | Pass |
| Track background progress | A 3,000-row import was polled while running: 22 → 701 → 1,389 → … → 3,000 (100%) | Pass |
| Download error report | CSV with UTF-8 BOM, columns in field order, `=HYPERLINK(...)` written as `'=HYPERLINK(...)` | Pass |

## Other checks

| Check | Result |
|-------|--------|
| 25 MB upload | Refused with 413 before the body was read | Pass |
| 15 MB upload through the frontend proxy | Delivered complete (after raising the Next.js proxy buffer, see below) and rejected for its 60,000 rows; no file left behind | Pass |
| Migration `35966ec72f68` | Phase 2-era job upgraded (`pending` → `awaiting_confirmation`), downgrade and re-upgrade succeed, `alembic check` clean | Pass |
| Backend tests | 109 passed on PostgreSQL in Docker (parsers for CSV/XLSX/XLS, encodings, delimiters, limits, macro/encrypted/zip-bomb rejection, mapping, full import, report, API errors, queue outage, missing file); ruff clean | Pass |
| Frontend | Type check and production build pass | Pass |
| Stack checks | `scripts/verify-stack.sh` passes | Pass |

## Problem found and fixed

Next.js 16 buffers proxied request bodies up to `experimental.proxyClientMaxBodySize` (10 MB by default)
and forwards only that much. A 15 MB upload therefore reached the backend truncated and hung until the
proxy timed out. The buffer is now sized from `IMPORT_MAX_FILE_MB` (plus 2 MB).

## Notes

- The `.xls` test uses a fixture written once with xlwt, because current libraries can no longer write `.xls`.
- The end-to-end run left its data in the development database: two imports in the history
  ("E2E prospects.xlsx" and "progress.csv", whose 3,000 rows were all invalid) and four companies whose
  names start with "E2E".
