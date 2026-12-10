# Phase 7 verification

Run on 2026-12-10 against the development stack, with the host Ollama app and `qwen3.5:9b` on CPU.

## Acceptance criteria

| Criterion | How it was checked | Result |
|-----------|--------------------|--------|
| Opportunity hypotheses are generated from company research | Live discovery for the python.org test company (latest AI research, 6 evidence items, active ICP: Strong fit 92). Run 1, with only "Python Developer Training": the model answered **no fit** (a non-profit does not need it), recorded on the job; no opportunity stored. Run 2, after adding the example "Grant Management Platform": 2 hypotheses in 7.3 min (1,377 prompt / 737 completion tokens, 1 attempt) | Pass |
| Every opportunity links to supporting evidence | The grant opportunity cites E3 (verified, stated: "PSF Grants Program Funding Round: May 1 - September 30, 2027", python.org); the training one cites E1 (verified) and E6 (partly found). Each shows its excerpts, check status and page links in the evidence viewer. Tests: hypotheses citing no valid evidence or an unknown product are dropped | Pass |
| Salespeople can review, edit, accept or reject findings | In the UI: accepted the grant opportunity with a note (reviewer and time shown); edited the training one's title and changed its basis to *Hypothesis* (the AI's original kept, scores recalculated: confidence 0.69 → 0.44, low); rejected it with reason "Evidence is too weak". All actions audited | Pass |

## Accuracy rules seen working live

- **Unsupported claims removed:** the model's assumption "The PSF has a budget to invest in software
  infrastructure…" was removed (`budget`) and listed on the job. The discovery questions may still ask about
  budgets.
- **Inference is not fact:** both live opportunities are inferences. A warning on the page tells the
  salesperson to confirm the problem with the company.
- **No re-suggesting:** a third run on unchanged input reused the earlier result (no model call). The accepted
  and rejected opportunities were untouched.
- **No fit is allowed:** the first run produced nothing rather than a generic pitch.

## Problems found and fixed

1. **Overconfident inferences.** The weak training opportunity (its "problem" was the PSF's mission statement)
   scored *high* confidence (0.80), the same band as a well-supported one. Confidence is now capped by the
   problem basis: an inference is at most *medium*, a hypothesis at most *low*. Only a problem the website
   states directly can be *high*. Ties are broken by the uncapped value.
2. **Editing the basis did not re-score.** Changing *Inference* to *Hypothesis* left the old scores. Edits
   to the basis now re-score with the same fixed rules.
3. **Inconsistent model answers.** The same product got "no fit" in one run and a weak hypothesis in another
   (when the product list changed). This is expected from a local model. It is why every suggestion waits for
   review, why rejected ideas are not suggested again, and why confidence is capped.

## Automated tests

318 backend tests pass on PostgreSQL in Docker (ruff clean, `alembic check` clean), including 31 for Phase 7:

- evidence offered only when found;
- products left out by disqualifying conditions, and ranking;
- detecting forbidden claims;
- citation checks and problem-basis limits;
- removing claims while keeping questions;
- de-duplication within a run and against reviewed ideas;
- deterministic scores and the confidence cap;
- neutral unknown ICP fit;
- neutralizing prompt injection in research text;
- discovery jobs: storing results, no fit, reuse, re-runs replacing only unreviewed suggestions, invalid output,
  preconditions, one run at a time, starting after research;
- APIs: table, filters, detail, edit, review rules, discover, company view, product fields.

Migration `93ef46f84988` was round-tripped on a scratch database with an old opportunity and job. The solution
text is kept through upgrade and downgrade, and existing jobs become `company_research`. The frontend type
check, production build and stack check pass.

## Notes

- Test data now in the development database:
  - **Example product:** "Grant Management Platform (example)".
  - **Two reviewed opportunities** for the python.org test company (one accepted, one edited and rejected).
  - The earlier example ICP and "Python Developer Training" product are still there.
- Changing products does not re-run the model automatically: each run takes minutes on a CPU. Use *Look again*
  on the company page.
- Until sign-in exists, reviews are recorded as "anonymous".
