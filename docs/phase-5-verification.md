# Phase 5 verification

Run on 2026-12-10 against the development stack with Ollama 0.40.21 on the host (`USE_DOCKER_OLLAMA=n`),
model `qwen3.5:9b` (Q4_K_M), **CPU only** (no GPU on this machine), `AI_TIMEOUT=1200`. No external AI API or key.

## Acceptance criteria

| Criterion | How it was checked | Result |
|-----------|--------------------|--------|
| Research works without an external AI API key | Only the local Ollama is configured; providers that leave the deployment are refused unless explicitly enabled | Pass |
| Ollama generates structured research | Live run on the python.org test company: 5 pages (12,637 characters) sent, valid JSON for the full schema on the first attempt | Pass |
| Responses validate | Reply validated with `CompanyResearchOutput` (Pydantic); Ollama 0.40 also constrains decoding to the schema. Invalid replies are retried with the validation error (tested) | Pass |
| Evidence is stored | 6 evidence items stored with source URL, source document id, excerpt, type and confidence; software check: 5 verified word-for-word, 1 partly found, none fabricated | Pass |
| Results are displayed through the API | `GET /api/companies/{id}/research`, `GET /api/research-jobs/{id}`; company page shows findings, evidence and verification | Pass |
| Research works asynchronously | Celery `research` queue on `research_worker`; started via `POST /api/companies/{id}/research` and automatically after crawls; UI polls status | Pass |

## Live runs (python.org test company)

| Run | Prompt | Duration | Tokens in / out | Attempts | Outcome |
|-----|--------|----------|-----------------|----------|---------|
| 1 | `company_research/1` | 11 min | 3,298 / 1,208 | 1 | Completed. Review found a misread: the PSF's community *job board* was reported as the PSF's own hiring |
| 2 | `company_research/2` | 13 min 46 s | 3,340 / 1,222 | 1 | Completed. Hiring signals correctly empty; 6 evidence items (5 verified, 1 partial); all 10 technologies are named on the pages |
| 3 | same input | 4 s | — | 0 | Reused the previous result (same input hash): no model call |

Measured speed on this CPU: about 11 tokens/s reading and 2 tokens/s writing. One company takes 11–14 minutes,
so `AI_TIMEOUT=300` (the specified default) only suits a GPU; the local `.env` uses 1200.

## Automated tests

245 backend tests pass on PostgreSQL in Docker (ruff clean), including for Phase 5:

- output schema: normalization (percent confidence, "fact" → "direct_fact", duplicate/blank items), limits,
  rejection of unknown evidence types, the Ollama schema requiring every field;
- JSON extraction from fenced or wrapped replies, and rejection of non-objects;
- all three prompts render and are versioned;
- input preparation: page priority, repeated paragraphs sent once, size budget, input hash changing with
  content, model or prompt version;
- prompt injection: "ignore previous instructions" / role-change paragraphs removed and reported, attempts to
  close or forge `<source>` blocks neutralized;
- evidence checks: verified, partial, not found (fabricated excerpt) and unknown source; technologies not named
  on any page removed and reported; confidence lowered for weak or scarce evidence;
- retries with the validation error, giving up after the limit with token totals kept;
- jobs: results and metrics stored, identical input reused without a model call, AI failure leaves crawled pages
  untouched, research queued after a crawl, interrupted jobs recovered, task failure ends in a failed state;
- APIs: start, conflicts (no pages, already running), queue outage, results and job listing.

Migration `b350aa9a4861` upgraded from Phase 4 data, `alembic check` clean, downgrade and re-upgrade succeed.
Frontend type check and production build pass; stack checks pass with the new `research_worker`.

## Problems found and fixed

1. **Misread hiring signal** (live run 1): prompt v2 states that hiring signals are the company's own openings,
   not job boards for others, and asks for broader evidence coverage.
2. **Jobs stuck in "running" after a worker restart** (seen when the development worker reloaded mid-run):
   jobs still running after their task's hard time limit are now marked failed ("Interrupted… start it again")
   when a worker starts and before each new job.
3. **Overconfidence with little evidence**: the confidence level is now discounted when there are fewer than six
   evidence items, in addition to unverified excerpts.

## Notes

- The model's own confidence (0.85) is still reported as "high" for run 2 because its evidence checked out; list
  items are not individually tied to evidence, so salespeople should rely on the evidence table.
- The development database keeps the test runs above.
