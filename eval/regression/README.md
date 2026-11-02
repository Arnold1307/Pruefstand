# Shared regression dataset format

This directory defines a versioned format and scoring command for independently
adjudicated reviews. It contains **no real labeled cases yet**. Do not copy the
synthetic smoke corpus here and describe it as independent data.

## Collection and access

Use the source-rights, synthetic-canary, double-review, adjudication, and
repository-level split protocol in `../README.md`. Keep the locked holdout and
its labels in separately permissioned storage; only material authorized for
this repository belongs here. Each repository identity must occur in one split
only. Cases marked `provisional` are ignored by the scorer.

## Case and prediction files

- Start from `manifest.template.json` and `case.template.json`.
- Store each adjudicated diff at `cases/<case_id>.diff`.
- Store candidate report JSON files in a separate predictions directory as
  `<case_id>.json`.
- A match requires the same `rule_id`, category, severity, and a predicted line
  in the same file inside the adjudicated inclusive line range. Explanations are not scored as
  proof. Every scored case needs a report; a missing report makes the run
  invalid, including for expected-negative cases.
- Record model, prompt, rule, and skill versions in a run metadata JSON.

Generate candidate reports and then score one split:

```powershell
$env:PYTHONPATH = "src"
python -m pruefstand.regression_eval --manifest eval/regression/manifest.json --predictions path\to\reports --metadata path\to\run.json
```

```powershell
python -m pruefstand.regression_run_cli --manifest eval/regression/manifest.json --split holdout --output path\to\reports
```

`regression_run_cli` uses the configured reviewer; with LLM configuration absent
it generates scanner-only predictions. If model use is enabled, the same
source-processing and secret-indicator gates apply as for MR reviews. Preserve
the report set, run metadata, and dataset revision together.

Scoring defaults to `holdout`; use `--split train`, `validation`, or `test`
only for those explicit purposes. A run must never combine the tuning corpus
with the locked holdout.

The output includes counts, precision/recall, Wilson 95% intervals, false
positives per 100 cases, critical misses, and category/severity breakdowns.
Intervals do not fix small or biased samples; report sample counts and corpus
limitations alongside the results. The thresholds must be frozen before
opening the holdout labels.
