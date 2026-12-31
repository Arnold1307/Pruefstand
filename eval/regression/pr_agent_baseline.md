# PR-Agent Comparative Baseline Protocol

## 1. Overview
In accordance with Decision D6 (`MVP_DECISION.md`), PR-Agent (`pragent/pr-agent`) is used exclusively as an external benchmark in offline regression evaluation. It is not a runtime dependency, has no write permissions, and does not post comments or manipulate PR labels.

## 2. Container & Execution Configuration
- **Image Pinning:** Pinned container digest only (`pragent/pr-agent@sha256:6e18664161a067098485f7a0dc1df70c2a71be7ff8ec3e887e5b5ea7603c4f51`).
- **Permissions:** Read-only mode:
  - `PR_REVIEWER.PUBLISH_OUTPUT=false`
  - `GITHUB.POST_COMMENTS=false`
  - `CONFIG.CLI_MODE=true`
- **Scope:** Review command executed on the identical diff fixtures (`eval/cases/*.diff`) evaluated by Prüfstand.

## 3. Evaluation Metrics & Scorer Integration
Candidate outputs from PR-Agent are normalized into prediction JSON files (`<case_id>.json`) and evaluated using `src/pruefstand/regression_eval.py`:
- **Precision & Recall:** Rule and line range matching according to `regression_eval` criteria.
- **Line Evidence Rate:** Adjudication of verified code line references in findings.
- **Uncertainty Bounds:** Scored using 95% Wilson confidence intervals.

## 4. Evaluation Notes & Validity
- The 10 synthetic smoke cases serve only as technical sanity verification.
- Statistical significance requires evaluation against the full, independent holdout dataset.
