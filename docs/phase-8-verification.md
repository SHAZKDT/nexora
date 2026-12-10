# Phase 8 verification

Run on 2026-12-10 against the development stack (Next.js dev server, FastAPI, PostgreSQL, Celery workers).

## Acceptance criterion

*A salesperson can complete the complete research workflow through the UI without using the API directly.*

Checked in the browser, signed in as a test salesperson (`e2e-sales@nexora.test`):

| Step | Where | Result |
|------|-------|--------|
| Sign in | Visiting `/companies` while signed out redirected to `/login?next=/companies`. After signing in, the salesperson was sent back to Companies | Pass |
| Find companies to work on | Company list with research, ICP fit and opportunity columns, plus the filters and the research-status chips (Not started 4, Website read 2, Researched 1, Failed 2) | Pass |
| Start research | Selected a company, chose *Run AI research*, confirmed in the dialog. The result read "1 started": the company became *In progress* and the job appeared in the queue | Pass |
| Follow progress | *Jobs* page: queue per step, recent jobs with status and duration, failures with *Retry* | Pass |
| AI research and opportunity discovery | First attempt failed because the Ollama app on the host was closed ("Network is unreachable"); the failure was shown on the dashboard and Jobs page with *Retry*. After Ollama was started, the salesperson pressed *Retry* on the dashboard and confirmed: AI research completed in 10 min 35 s (qwen3.5:9b, 3,973 tokens), then opportunity discovery started automatically and finished in 2 min 36 s with **no fit**. The model recognised books.toscrape.com as a demo site for practising web scraping (citing E1, E2), with nothing our products address. The dashboard updated (researched 1 → 2; the retried failure no longer listed), and the company page shows the report, the discovery result and the full research history | Pass |
| Review opportunities | Opportunity dashboard and workspace (Phase 7), reachable from the dashboard, the company list and the company page | Pass |

The whole chain, from the failure and retry through research to discovery, was done in the UI without the API.
Earlier phases verified each of the other steps in the UI: importing, website research, qualification and
review. Phase 8 puts them behind sign-in and adds the dashboard, list, bulk and job views that connect them.

## Roles

- As a **salesperson**:
  - **Allowed:** research companies.
  - **Not offered or not allowed:** the bulk *Delete* action is not offered; the ICP page is read-only, with a
    notice and no *Save*; there is no *Users* tab.
  - **Enforced by the API:** the API refuses product changes (403).
- As an **administrator**:
  - **Users page:** shows each user's role, status and last sign-in, and the add-user form.
  - **Deactivating a user** asks for confirmation first.
- **Tests:** every write route has a permission, and each role is tested against real sessions.

## Problems found and fixed

1. **The route seen by the permission check:** for the right HTTP method, the route on the request could be
   another method's route on the same path, so a POST was checked as a GET. Routes are now resolved from the
   app's own route table by method and path.
2. **Failed jobs listed twice:** a company whose crawl failed twice appeared twice. Only the latest unresolved
   failure per company and step is listed.
3. **Mobile layout:** wide tables stretched the whole page beyond the screen and hid the menu button. The app
   frame now keeps the page within the screen, and tables scroll inside their card. Measured: page width
   equals the 375 px viewport.
4. **Wording:** "Run AI research for 1 companies" now reads "1 company", and retry dialogs no longer lowercase
   "AI" ("Retry ai research").
5. **Stack check:** `scripts/verify-stack.sh` called the API, which now needs sign-in. It runs those checks
   inside the backend container instead, and expects 401 from the API through the frontend proxy.

## Automated tests

345 backend tests pass on PostgreSQL in Docker (ruff clean, `alembic check` clean), including 27 for Phase 8:

- **Security basics:** password hashing and rules; sign-in, cookie and sign-out; the same message for a wrong
  email and a wrong password; lockout; idle and inactive sessions.
- **Passwords:** the forced change of a temporary password; other sessions signed out after a change.
- **Permissions:** completeness of the permission table; role enforcement.
- **User administration:** the last-administrator rule; the CLI.
- **Dashboard:** real counts; failures resolved by a later success; one failure per company and step.
- **Company list:** statuses, filters, ICP sorting and facets.
- **Bulk actions:** results per company; delete needs the delete permission.
- **Settings:** the company profile (and its use in the opportunity prompt); read-only AI and crawler settings.

Migration `9e14bb3056a1` was round-tripped on a scratch database with an existing user (kept, no password).
The frontend type check and production build pass. The stack check passes; at first Ollama failed because the app was closed on the host.

## Notes

- **Test accounts:** two test accounts exist in the development database: `e2e-admin@nexora.test` and
  `e2e-sales@nexora.test`. Their generated passwords are in `.env.e2e-users`, which git ignores. Create your
  own administrator with `python -m app.cli create-user`, then deactivate the test accounts under
  *Settings → Users*.
- **AI and crawler settings are read-only:** they come from `.env` and apply to every worker at start-up, so
  they are not editable in the browser.
