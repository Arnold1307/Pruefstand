# GitHub Review Evaluation Baseline Protocol

## Purpose
Establishes a baseline for automated reviews before enabling model-driven analysis in GitHub pipelines.

## Principles
1. **Network-Free Replay (`--replay`)**:
   Offline execution with `--replay eval/regression/baseline.jsonl`. No external HTTP calls, tokens, or live credentials required for evaluation and regression checks.
2. **Controlled Live Runs**:
   Live model queries are executed strictly in isolated environments and only after approval D4 using `scripts/openrouter-smoke.ps1` with synthetic fixtures.
3. **No Secret or Source Leaks**:
   The baseline recording only stores hashed request fingerprints (`prompt_fingerprint`) and model JSON responses. Prompts, full diffs, and secrets are strictly excluded from the recording format.
