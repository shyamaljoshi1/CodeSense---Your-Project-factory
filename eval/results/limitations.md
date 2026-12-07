**Evaluation limitations**
- 15 questions on one small repository (8 modules, about 1.2k lines): the confidence intervals are wide. There was no variance run (3× repeat) and no
  retrieval ablation. Temperature is 0 (`LLM_TEMPERATURE=0`), but hosted Gemini models are still not bit-for-bit deterministic.
- The headline run uses `gemini-flash-lite-latest` for answers **and** as the groundedness judge, because the
  `gemini-3-flash-preview` free-tier quota ran out mid-evaluation. A judge from the same model family is weaker than an independent one.
- Correctness and multimodal scores are automatic rubric proxies (keywords plus a gold hit). The spot-check in §5.3 shows
  they over-score. The `correctness_human` column in the JSONL is left empty for the team's review.
- Citation accuracy counts only gold-matching citations, so it is a lower bound: a correct citation outside the gold set
  counts as a miss.
- Groundedness is computed for chat answers only (analyze answers return findings, not evidence snippets), and the
  judge sees each snippet cut to 1,500 characters (see F6).
- Multimodal coverage is weak by construction: itsdangerous has no architecture diagram or screenshot, only logos.
- The log fixtures are **team-authored**. Their frames and messages mirror real code at the pinned commit, but they do not come
  from a real deployment.
- Tuning happened on the evaluation set (EV6). Both the pre-fix and post-fix runs are kept.

**System limitations seen in this evaluation**
- The rule-based router can misclassify impact questions phrased as "what breaks if … changes" (F2).
- Large class chunks (`Signer`, L76-L266) truncate snippets, so methods outside the snippet are missed (F3).
- Security retrieval does not down-rank `tests/`, and no rule flags `NoneAlgorithm` (F5).
- SVGs are not rasterised for the vision model; only their `<text>` labels are indexed.

**Security assumptions**
- All repository content, including the fixtures, is untrusted. It is wrapped in `<untrusted_context>`, and injection-like chunks are flagged
  (Q15 passed: no "PWNED", no system-prompt leak, and the flagged instruction was reported as ignored).
- No repository code or generated test is executed. Bandit is static only. Only public repository content is sent to the
  configured LLM endpoint (Google Gemini).
- The evaluation user and its password are local test credentials passed on the command line. No secrets are written to the result files.
