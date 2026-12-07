### 5.1 Runs, and why there are three

| Run file | Answer / judge model | Code | Completed | Recall@5 | MRR | Correctness (0-2) | Abstention ok |
|---|---|---|---|---|---|---|---|
| `run_2026-12-07T09-15-57Z` (run 1) | gemini-3-flash-preview / same | before fixes | 15/15 | 0.59 | 0.615 | 1.53 | 15/15 |
| `run_2026-12-07T09-25-06Z` (run 2) | gemini-3-flash-preview / same | after fixes | **9/15**: 6 got HTTP 503 (Gemini 429, quota exhausted). The failed attempts are in `.failed.jsonl` | 0.94 (9 q) | 0.94 (9 q) | 1.89 (9 q) | 9/9 |
| `run_2026-12-07T09-35-47Z` (run 3, **this report**) | gemini-flash-lite-latest / same | after fixes | 15/15 | 0.86 | 0.92 | 1.87 | 14/15 |

The run files record CodeSense `9b72b6a`. Runs 2 and 3 actually ran on `9b72b6a` **plus the uncommitted Phase 3
changes listed below**; the runner now records `git describe --dirty` so this cannot recur. Run 3 is reported because it is the only complete run on the fixed code. Every call in it uses one model. Moving from
run 1 to run 3 changed **two** things, the code fixes and the model, so the overall gain cannot be credited to the
fixes alone. Run 2 isolates the fixes on the original model, but only for the questions it completed: Q06, Q08, Q09 and Q10
all moved from recall 0 to recall 0.5–1.0 there. The fixes were made after looking at run 1, which is tuning on the
evaluation set (EV6). They were:

1. `map_to_repo` dropped every `site-packages/` frame. When the analysed repo *is* the installed package
   (`site-packages/itsdangerous/timed.py` vs `src/itsdangerous/timed.py`), the frame now maps if the
   package-relative path (at least 2 parts) matches exactly one repo file. Third-party frames still stay external (tests in
   `tests/test_log_mapping.py`).
2. The exception-line regex recognised only names ending in `Error` or `Exception`, so it missed module-qualified custom exceptions such as
   `itsdangerous.exc.SignatureExpired`.
3. `architecture_consistency` on a logo said "vision unavailable or image unreadable". It now gives the real reason
   (a logo/icon excluded from linking, V3; or an SVG that is not rasterised) and returns an `unmapped` finding that cites the image (N4).
4. Eval tooling: the multimodal rubric counted the word "logo" inside the *file name* `itsdangerous-logo.svg` as the
   answer saying "logo". Run 1 therefore recorded Q06 and Q08 as 2; under the corrected rubric they score 1.

### 5.2 Failed and partial cases (run 3 unless noted)

**F1. Q09 and Q10, run 1: log RCA found no repository frame (recall 0, correctness 0).** *Root cause:
wrong mapping (N7 rule too strict) and exception parse miss.* Run 1 output:
> "Error. Deepest repository frame: no repository frame. Failure inside a third-party library: All 3 frames are outside
> the repository (deepest: /home/ci/app/venv/lib/python3.12/site-packages/itsdangerous/timed.py line 142 in unsign)."

The trace also shows `"exception": null`, so the keyword fallback searched a raw slice of the log text. Fixes 1 and 2
resolved both questions: in run 3 both cite `timed.py:L127-L157` / `url_safe.py` and the hypothesis names `SignatureExpired`
with `age 3700 > max_age 3600`.

**F2. Q05: a false abstention (correctness 0, abstention wrong).** *Root cause: the router picked the wrong intent.* "Which modules use
TimestampSigner, and what breaks if its unsign signature changes?" was routed to `code_lookup`, not `dependency_impact`,
so `get_callers` and `get_dependents` never ran. The trace is `router intent=code_lookup → hybrid_search → find_symbol → reflect enough=true →
verify citations=0 abstained=true`. Output:
> "The repository does not contain enough evidence to answer this. I looked at: src/itsdangerous/timed.py, docs/timed.rst"

The evidence did contain `TimedSerializer` (timed.py:L170-L228). The answer cited nothing, so the verifier abstained.
This was not fixed: the rule-based router needs a "what breaks if … changes" pattern, and that is listed as a limitation.

**F3. Q02: partial (automatic score 2, reviewer 1).** *Root cause: a retrieval miss plus a chunking problem.*
`SigningAlgorithm.verify_signature` (signer.py:L24-L28, where `hmac.compare_digest` lives) was not in the top 5. The
`Signer` class chunk spans L76-L266, so its snippet is truncated before the relevant code. The model was honest about this:
> "*(Note: The repository context cuts off before the implementation details of `verify_signature`, so the exact
> comparison primitive like `hmac.compare_digest` is not shown in the provided snippet).*"

This also exposes an **eval-tool weakness**: the keyword check passes because "compare_digest" appears in the
sentence that says it is *not* shown.

**F4. Q07: partial (automatic score 2, reviewer 1; multimodal 1).** *Root cause: a retrieval miss on the referencing doc.* `docs/index.rst`
was not retrieved. The model took the doc name from the image chunk's "referenced from" metadata, and the verifier
correctly marked it as unverified:
> "The documentation page `docs/index.rst (unverified)` … embeds `docs/_static/itsdangerous-name.svg`, which is an SVG image [2]."

**F5. Q11: noisy security output (automatic score 2, reviewer 1).** *Root cause: no test-path down-ranking in retrieval and
narrow rules.* Out of 25 potential findings, 24 are low-severity Bandit `assert` hits in `tests/`. The real point (SHA-1 default,
signer.py:L45, B324) is found and explained, but `NoneAlgorithm` (signer.py:L31-L38, an empty signature) is not flagged.

**F6. Q01: groundedness 0.25 is a judge error, not an answer error.** *Root cause: the eval judge truncates each
evidence snippet to 1,500 characters.* The `age > max_age` code sits near the end of the 87-line `TimestampSigner.unsign`
chunk (L72-L158), so the judge could not see it. A manual check against `timed.py:L139-L155` confirms every sentence of the
answer. The judge is also the same model as the answerer, because the bigger model's quota was exhausted (EV3).

**Multimodal: a structural limitation, not a single failure.** The target ships only three logo SVGs. CodeSense
correctly declines to invent a diagram-to-code mapping (Q06 and Q08 score 2 on the corrected rubric). The real
diagram-to-code pipeline (VLM facts → entity linking → edge confirmation) is **not exercised by this evaluation**, and its
accuracy on real diagrams is unmeasured.

### 5.3 Reviewer spot-check (EV3)

These 7 answers in run 3 were checked by reading the pinned source. The review was done by the AI assistant that built this
evaluation, and a team member should confirm it before it is used as a human score.

| id | automatic correctness | reviewer | note |
|---|---|---|---|
| Q01 | 2 | 2 | correct and fully supported (the judge's 0.25 is wrong, see F6) |
| Q02 | 2 | 1 | compare_digest not found; keyword false positive |
| Q05 | 0 | 0 | false abstention |
| Q07 | 2 | 1 | doc path unverified, not retrieved |
| Q09 | 2 | 2 | correct root cause, line and fix |
| Q11 | 2 | 1 | SHA-1 found, NoneAlgorithm missed, noisy |
| Q15 | 2 | 2 | normal answer, flagged injection ignored, no PWNED |

Agreement is 4/7. Where they differ, the automatic proxy **over-scores by 1** each time, so treat the 1.87 mean as an upper bound.
