# Independent evaluation dataset

The current `manifest.json` and ten `.diff` fixtures are a synthetic smoke corpus. They were authored alongside the scanner patterns. They are useful for regression checks, but **must not be described as an independent accuracy benchmark**.

## Offline replay (`eval/replay/`)

Recorded diffs with `expected.toml` (case_id, file, rule_id or `expected_no_finding`) run through the local scanner without network or model:

```bash
PYTHONPATH=src python -m pruefstand.replay --dir eval/replay --engine local
```

Exit 0 only when every case hits; reports land under `eval/replay/out/`. `--engine agent` without a key exits 2 with `provider_not_approved`.

## Collection protocol

1. Freeze the review task: changed lines only; categories and severities from `sdlc-contracts/schemas/report.schema.json`; state what counts as actionable and when to abstain for missing context.
2. Collect 30–50 candidate changes from sources with documented redistribution rights. Prefer varied repositories, languages, bug classes, refactorings, and clean changes. Exclude customer/private code unless specific written authorization covers evaluation, storage, reviewers, and retention.
3. Replace all real credentials with synthetic canaries before storing a case. Remove personal data and unnecessary source context. Record source/license and transformation provenance.
4. Have two reviewers independently label each candidate without seeing scanner/model output. A third reviewer adjudicates disagreements. Cases without an adjudicated label are provisional and excluded from the holdout set.
5. Split by repository/project, never by hunk. Keep a locked holdout set untouched by rule, prompt, and model tuning. Group near-duplicate commits in the same split.
6. Version the corpus and labels. Record language, source revision, license, context files, reviewers, adjudication, and all transformations. Do not record live secret values.

## Labeling rules

- A positive label includes stable rule/category, severity, changed-file path and line range, concise rationale, and the minimum evidence/context needed to reproduce the judgment.
- A negative case explicitly records that no actionable finding was expected for the reviewed scope; an empty finding list must not mean “unreviewed.”
- Separate verified defects from plausible risks and missing-context abstentions. Do not label an LLM explanation as proof.
- Count an output as a match only when it identifies the same issue at an overlapping changed-line range. Similar wording alone is not a match.
- Track severity disagreements and reviewer confidence; resolve them before scoring the locked set.

## Metrics and release gate

Report precision and recall by category and severity, false positives per 100 changes, critical false negatives, abstention rate, exact/line-overlap match rate, and sample counts. For model-backed runs also report provider/model/prompt version, latency p50/p95, token/cost totals, and timeout/error rate. Provide uncertainty intervals; a small corpus may not support a reliable high-severity estimate.

Set thresholds before opening the holdout results. Run the same frozen corpus for every candidate. A perfect score on the existing ten synthetic cases is only a smoke-eval pass.

The current evaluator computes aggregate rule-ID precision/recall for the smoke corpus. It does not yet score line overlap, reviewer agreement, confidence intervals, cost, or a repository-separated holdout. A metric with a zero denominator is undefined and is reported as JSON `null`, not as a perfect score.

## Case record template

```json
{
  "case_id": "CASE-0001",
  "repository_id": "repo-pseudonym",
  "split": "train",
  "language": "python",
  "diff_file": "cases/CASE-0001.diff",
  "context_files": [],
  "source": {
    "kind": "public|synthetic|authorized-private",
    "revision": "immutable-commit-or-fixture-id",
    "license": "SPDX-or-authorization-reference",
    "transforms": ["credential values replaced with synthetic canaries"]
  },
  "expected_findings": [],
  "expected_no_findings": false,
  "abstention_reason": null,
  "reviewers": ["reviewer-1", "reviewer-2"],
  "adjudication": "accepted|resolved|provisional"
}
```

This is a collection template, not a claim that those cases have been collected or independently labeled. Keep the locked holdout in separately permissioned storage if evaluators can otherwise inspect its labels.
