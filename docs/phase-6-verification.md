# Phase 6 verification

Run on 2026-12-10 against the development stack. Scoring is deterministic Python; no AI is called.

## Acceptance criteria

| Criterion | How it was checked | Result |
|-----------|--------------------|--------|
| Administrators can configure ICP rules | On the ICP settings page: target industries, excluded industry, target regions (DACH, Benelux), technologies, operational characteristics, challenges and a positive signal were entered, saved as version 1 with a change note and activated; a product ("Python Developer Training") was added to our catalogue. Unknown countries/regions and unparseable ranges are rejected with the field named | Pass |
| Companies receive scores and explanations | All 9 development companies were scored in the background after activation. The python.org test company (with AI research) is a Strong fit, 92/100, 67% of the weight known, with an 8-row breakdown, matched evidence and a written explanation; companies with only supplied data are Needs review (e.g. 17–39% known) instead of being marked down | Pass |
| Scoring is reproducible for the same inputs and ICP version | Live: "Recalculate all" evaluated 9 companies, changed 0; every result id, input hash and score identical before and after. Tests: same inputs give the same hash, breakdown and explanation; product order does not matter; a different ICP version or company value changes the hash; re-activating version 1 reproduces the original version-1 result exactly | Pass |

## Requirements

| Requirement | Implementation | Checked by |
|-------------|----------------|------------|
| Version ICP configurations | Saving creates the next version; versions are never edited; activate any version (rollback) | tests + live |
| Store scoring breakdowns | `score_breakdown` (per category: weight, status, score, explanation, evidence), adjustments, disqualifications, missing information | tests + UI |
| Explain every qualification | Plain-language explanation built from the matched rules | tests + UI |
| Recalculate when ICP changes | Activation, product changes, completed AI research, imports and company edits queue recalculation; unchanged inputs keep their result | tests + live |
| Separate hard disqualification from low scores | Excluded industries and rules → *Disqualified* with reason, while the score is still shown; rules never fire on missing data | tests |
| Missing information is not negative | Unknown categories are excluded from the weighted average and listed; low coverage → *Needs review* | tests + live |
| Reproducible | Input hash over ICP version, supplied facts, research and product catalogue, plus engine version | tests + live |

## Problems found and fixed

1. **Explanations lowercased names** (`str.capitalize`): "Route Planner" became "route planner". Only the first
   letter is capitalised now.
2. **Industry conflict**: research "industries served" are usually the company's customers. A company supplied as
   "Banking" that serves food producers no longer gets 0.8 for a "food production" target: a conflicting website
   match counts 0.5 and says so.
3. **Ranking**: sorting by raw score put a 100 based on 17% of the data above a 92 based on 67%. The default sort
   is now *Best fit first* (status, then score); *Highest score* remains available.

## Automated tests

287 backend tests pass on PostgreSQL in Docker (ruff clean, `alembic check` clean), including 42 for Phase 6:
term matching, country and region recognition, range parsing, criteria validation, every category, missing
information, disqualification, thresholds and signal adjustments, reproducibility, versioning and rollback,
recalculation, and the ICP, product and qualification APIs. Migration `df94b3dd4cda` maps old statuses and
reverses cleanly. Frontend type check and production build pass.

## Notes

- The ICP saved during this check is an example ("Example ICP for testing – replace with your own profile").
  Saving your own profile creates version 2 and re-scores every company.
- Anyone using the app can change the ICP until sign-in exists; changes are audited.
- During the final stack check the Ollama app on the host was not running (AI research needs it; scoring does not).
