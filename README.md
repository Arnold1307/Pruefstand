# Prüfstand prototype

Read-only prototype v0.4.0 for scanning added lines in unified diffs, validating structured review reports, and viewing reports. A PR-Agent-style command CLI (`review`, `describe`, `improve`, `ask`, `update_changelog`, `compliance`, `help`) wraps these building blocks. Opt-in adapters can read GitLab merge-request diffs, load team rules from company-mcp/OpenWiki, and call an OpenAI-compatible model. Integrations are disabled by default. The project still does not post merge-request comments, send agent feedback, publish skill changes, or execute submitted code. Findings in the sample are illustrative.

## Requirements

- Python 3.12 or newer (standard library only; tests run on the minimum 3.12 and current 3.15 releases)
- Modern browser to open `web/index.html`

## Run tests

```powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v
```

If Python is not installed but Docker is available, run the same suite in the
pinned Python 3.12.15 CI image. The project mount is read-only and networking is
disabled:

```powershell
docker run --rm --network none --read-only --tmpfs /tmp:rw,noexec,nosuid,size=256m -v "${PWD}:/workspace:ro" -w /workspace -e TMPDIR=/tmp -e PYTHONPATH=src -e PYTHONDONTWRITEBYTECODE=1 python@sha256:b658b05ce9c4eb97ec6fc19424818a1f31993659c2b505a532f470e83807815d python -m unittest discover -s tests -v
```

The suite also checks static frontend contracts (document language, accessible controls, responsive/focus CSS, and safe text rendering).

All 109 tests pass on both Python 3.12.15 and 3.15.1, using the exact pinned
Docker image digests from `.gitlab-ci.yml`, with the project mounted read-only
and container networking disabled. The host has no Python runtime. A live
GitLab pipeline and its runner controls have not been exercised here.

## Validate a report

```powershell
$env:PYTHONPATH = "src"
python -m pruefstand.cli examples/sample-report.json
```

Exit code `0` means valid; `2` means invalid input. The normalized report is printed to stdout, diagnostics to stderr.

## Scan a unified diff

```powershell
$env:PYTHONPATH = "src"
python -m pruefstand.scan_cli changes.diff --project group/project --commit abcdef012345 --rules prototype-1 --output report.json
```

The scanner examines added lines for private-key headers, common provider token shapes, and likely quoted or unquoted credential assignments. It does not inspect the full repository, call GitLab, execute code, or send data to a model. Findings are indicators for human review, not proof that a credential is active. The secret text itself is not retained in the output. The heuristic set is intentionally small and can miss secrets or flag false positives; use a dedicated secret scanner for production. Input is capped at 5 million characters, 250,000 diff lines and 500 findings; over-limit scans fail without a partial report. `--fail-on-findings` returns exit code `1` if any finding is reported; default is `0` for a valid scan, even when findings exist.

## Review agent (PR-Agent-style commands)

`pruefstand-agent` follows the command model of
[PR-Agent](https://github.com/The-PR-Agent/pr-agent): one tool per command,
one model call per tool, TOML configuration and prompts, PR compression and a
provider abstraction. It does not take over PR-Agent's publishing behavior:
results are written to stdout or a file and are **never posted** to GitLab
(`config.publish_output=true` is rejected).

| Command | PR-Agent equivalent | Without model | With model (opt-in) |
| --- | --- | --- | --- |
| `review` | `/review` | local secret findings, size-based effort estimate, test-file hint | adds effort, summary, test/security assessment and up to `num_max_findings` findings; every finding must cite an added line |
| `describe` | `/describe` | type guess and per-file walkthrough with +/- counts | title suggestion, type, summary, per-file summaries (MR title/description are not changed) |
| `improve` | `/improve` | – (note only) | code suggestions anchored to added lines, not applied |
| `ask "<Frage>"` | `/ask` | – (note only) | answer based on diff and context |
| `update_changelog` | `/update_changelog` | MR title as draft entry | Keep-a-Changelog draft (file not changed) |
| `compliance` | `/compliance` | regex `pattern` rules of the checklist on added lines | per-rule status (erfüllt / verletzt / nicht prüfbar); violations need an added-line anchor |
| `help` | `/help` | command overview | – |

```powershell
$env:PYTHONPATH = "src"
# local diff file
python -m pruefstand.agent_cli --diff changes.diff --project group/project --commit abcdef0 review
python -m pruefstand.agent_cli --diff changes.diff --project group/project --commit abcdef0 --format json describe
# GitLab MR (read-only token; URL must start with PRUEFSTAND_GITLAB_URL)
python -m pruefstand.agent_cli --mr_url https://gitlab.example/group/project/-/merge_requests/12 review
python -m pruefstand.agent_cli --mr_url https://gitlab.example/group/project/-/merge_requests/12 ask "Welche Fehlerfälle sind nicht getestet?"
# local git checkout: <base>...HEAD (PR-Agent's local provider)
python -m pruefstand.agent_cli --local --base origin/main review
# team checklist
python -m pruefstand.agent_cli --local --checklist examples/compliance-checklist.toml compliance
# settings override, PR-Agent style
python -m pruefstand.agent_cli --diff changes.diff --project p --commit abcdef0 --pr_reviewer.num_max_findings=3 review
```

**Local git provider.** `--local [--repo PATH] [--base REF]` reads
`git diff <base>...HEAD`, the HEAD commit message and branch. Only read-only git
commands run, with external diff drivers, textconv filters, fsmonitor and pagers
disabled; `--base` must be a plain ref. The project name defaults to the
directory name (`--project` overrides it).

**Compliance checklist.** `compliance` checks the MR against a TOML checklist
(`examples/compliance-checklist.toml`) given by `--checklist` or
`PRUEFSTAND_COMPLIANCE_FILE`, never by `.pruefstand.toml`, because its content is
sent to the model. Rules with a `pattern` (Python regex, at most 200 characters,
applied to the first 2,000 characters of each added line) are checked
deterministically; hits become schema-v2 findings without the line content. The
model may set statuses for the remaining rules, but cannot override a pattern
hit, and a model violation without an added-line anchor counts as
"nicht prüfbar". `--fail-on-findings` also applies to `compliance`. Treat
checklists as trusted operator input: a pathological regex can be slow.

Output is Markdown by default (`--format json` emits the tool result; for
`review` the `report` field is a schema-v2 report). `--fail-on-findings` returns
exit code `1` for `review` when findings exist. Model-provided text is
HTML-escaped in Markdown output.

**Configuration.** Defaults live in `src/pruefstand/settings/configuration.toml`,
prompts in `src/pruefstand/settings/prompts.toml`. A `.pruefstand.toml` in the
working directory (or `--config <file>`) and `--section.key=value` arguments may
change existing keys only; unknown keys and wrong types are rejected. See
`examples/pruefstand.toml`. Model opt-in, endpoints and tokens are never read
from TOML. In CI the job passes an empty `--config`, so an MR cannot change its
own review settings through a checked-in `.pruefstand.toml`.

**PR compression.** The diff is split per file and rendered with new-file line
numbers (`__new hunk__` / `__old hunk__`) so findings can be anchored. Files
with the most added lines go first until `config.max_model_chars` is reached;
binary, deleted-only and `pr_compression.ignore_globs` files are skipped. Files
that did not fit are listed in the result notes, so reviewers see what the
model did not check.

**Gates** (unchanged from the integrated path): the local secret scan always
runs first; any secret indicator in diff, MR title/description or loaded team
context blocks model transfer; the model is used only with
`PRUEFSTAND_LLM_ENABLED=true` and `PRUEFSTAND_LLM_ALLOW_SOURCE=true`. Model items
that cite a non-added line, use unsupported values or contain secret
indicators are dropped and counted in the notes.

**Self-reflection (`improve`).** As in PR-Agent, a second model call scores each
validated suggestion 0–10; suggestions below
`pr_code_suggestions.suggestions_score_threshold` (default `1`) are dropped and
the rest are sorted by score. Unscored suggestions stay visible as unscored.
Disable with `--pr_code_suggestions.self_reflection=false`.

**Labels and changelog.** `describe` restricts type/label suggestions to
`pr_description.custom_labels`; they are only displayed, never set on the MR.
`update_changelog` renders a Keep-a-Changelog draft (without a model: the MR
title); `CHANGELOG.md` is never modified. `help` lists all commands and needs no
MR source.

**Record and replay.** `--record model.jsonl` appends each live model answer
with a SHA-256 fingerprint of the exact request (model, system and user
prompt); prompts and diffs are not stored. `--replay model.jsonl` answers from
such a file without network access or model opt-in, and fails on any request
that does not match exactly. All secret and context gates still run before a
replayed request. The regression runner supports the same options with
`--engine agent` (see `eval/regression/README.md`).

**Review UI.** `web/index.html` also accepts `--format json review` output and
displays its embedded schema-v2 report.

Not adopted from PR-Agent: comment/webhook publishing, setting labels,
committing changelog entries, committable suggestions, LiteLLM (dependency) and
YAML model output (JSON is parsed with the standard library).

## Run the smoke eval

```powershell
$env:PYTHONPATH = "src"
python -m pruefstand.eval_cli
```

The 10-case corpus in `eval/` uses synthetic strings only. It checks expected rule IDs and reports precision/recall, but is a smoke test written around the prototype's known patterns, not an independent quality benchmark. Its perfect score is not evidence of production accuracy. The next quality step is a larger, independently labeled set with realistic false-positive cases.

## Opt-in integrations

`python -m pruefstand.integrated_cli --output pruefstand-report.json` reads one
configured MR with a read-only GitLab token. Set `PRUEFSTAND_GITLAB_URL`,
`PRUEFSTAND_GITLAB_PROJECT`, `PRUEFSTAND_GITLAB_MR_IID`, and
`PRUEFSTAND_GITLAB_TOKEN` (or use `CI_JOB_TOKEN`). The GitLab adapter only calls
read endpoints. It caps the diff size and pages.

Team context is optional: set `PRUEFSTAND_OPENWIKI_DIR` to a trusted local
OpenWiki Markdown directory. The Company Skill Platform can be read through
`PRUEFSTAND_SKILL_PLATFORM_URL` plus a read-only
`PRUEFSTAND_SKILL_PLATFORM_TOKEN`; only `/api/skills/search` is called. The
company-mcp gateway is also supported through `PRUEFSTAND_COMPANY_MCP_URL` at
its tenant/project-scoped Streamable HTTP endpoint plus
`PRUEFSTAND_COMPANY_MCP_TOKEN`; the client only calls `skill_search` and
`load_skill`.

Model processing remains off unless `PRUEFSTAND_LLM_ENABLED=true` and
`PRUEFSTAND_LLM_ALLOW_SOURCE=true` are both set, along with
`PRUEFSTAND_LLM_BASE_URL`, `PRUEFSTAND_LLM_API_KEY`, and
`PRUEFSTAND_LLM_MODEL`. Remote endpoints must use HTTPS; plain HTTP is allowed
only for a loopback development service. A local secret finding blocks model
submission, but heuristic scanning cannot guarantee that a diff contains no
secret. The opt-in guard also checks removed/context lines and loaded context
before sending, but its heuristic cannot prove a diff is secret-free.
Configure only a provider approved for the source data.
Responses must validate against report schema v2 and cite an added line.

**OpenRouter.** Set `PRUEFSTAND_LLM_BASE_URL=https://openrouter.ai/api/v1` and a
model slug from openrouter.ai/models as `PRUEFSTAND_LLM_MODEL`. For this host
the handler adds `provider.require_parameters=true` (JSON mode is never
silently dropped), `provider.data_collection="deny"` (only providers that do not
store or train on data) and, with `PRUEFSTAND_LLM_OPENROUTER_ZDR=true`,
`provider.zdr=true` (zero-data-retention endpoints only). `temperature` is not
sent there, because requiring it would exclude models without sampling
parameters; use `--record`/`--replay` for reproducibility. Error objects in
HTTP 200 bodies and truncated answers are rejected without echoing their text.
OpenRouter is an additional processor between Prüfstand and the model
provider; it must be approved like any provider before real source code is sent.

`scripts/openrouter-smoke.ps1 -Model <slug> [-Zdr]` runs `review`, `describe`,
`improve` and `compliance` on synthetic diffs only (`examples/smoke/`,
selected `eval/cases/`) in the pinned container. It needs `OPENROUTER_API_KEY`
in the environment, passes it to Docker by name only, and writes Markdown
results plus `model.jsonl` (fingerprints and model output, no prompts) to
`%TEMP%\pruefstand-openrouter-smoke`.

To prepare a report for a downstream agent, use
`python -m pruefstand.handoff_cli report.json --output handoff.json`; the
versioned `schema/agent-handoff.schema.json` requires human review. No receiver
contract for accepting findings exists in ACTOR/Flightdeck yet, so this creates
an artifact and does not deliver it. `pruefstand-rule-proposals` drafts patterns
seen across distinct projects; proposals are not published to the Skill
Platform.

The review page can export local human decisions as a versioned artifact. Check
and normalize it before sharing with `python -m pruefstand.feedback_cli feedback.json`;
the contract is `schema/review-feedback.schema.json`. This
command does not transmit the artifact.

Do not place tokens in command-line arguments or reports. Use protected,
masked CI variables and only isolated ephemeral runners. See
[`THREAT_MODEL.md`](THREAT_MODEL.md) and [`MVP_DECISION.md`](MVP_DECISION.md).

## GitLab CI prototype

`.gitlab-ci.yml` runs unit tests and the smoke eval on Python 3.12.15 and 3.15.1, scans the MR diff, and includes GitLab SAST and dependency-scanning v2 templates. A small CycloneDX SBOM artifact is also created from declared project metadata. Dependency/license coverage is incomplete until supported lockfiles and project license metadata exist; see [`security/README.md`](security/README.md). The CI config has not been validated in a live GitLab instance. **Jobs execute code from the MR checkout:** use only isolated, ephemeral, unprivileged runners; disable protected variables for fork pipelines; restrict CI job-token permissions; and expose no model credentials to untrusted MRs. Both Python Alpine images are pinned by multi-platform digest.

## Report schema migration

Version 0.2.0 emits report schema version 2. It adds the required `rule_id` on each finding and rejects JSON booleans or `null` evidence. Schema version 1 reports are intentionally rejected instead of silently reinterpreted. To migrate a v1 report, set `schema_version` to `2` and add a meaningful `rule_id` to every finding (use `legacy-unclassified` when the original rule is unknown); keep `evidence` as a string, using `""` when no evidence is available.

## Review UI

Open `web/index.html` in a browser. Load `examples/sample-report.json` or click **Beispiel laden**. The page processes uploaded JSON locally, has no network calls, and never writes to GitLab. It sorts by severity and filters by severity/category or searches finding text, file paths, and IDs. Reviewers can mark findings helpful, false positive, or unclear and download a local feedback JSON artifact; feedback is not sent to an agent. The contract is in `schema/review-feedback.schema.json`.

## Report contract

See `schema/report.schema.json`. The validator rejects unknown fields, duplicate finding IDs, unsupported categories/severities/statuses, invalid line numbers and confidence values, oversized reports and malformed commit SHAs. Use `null` for a finding without a line anchor. Keep evidence precise: model explanation alone is not verification.

## Scope and next step

The Python CLI remains a dependency-free contract prototype. The roadmap's proposed production stack remains undecided until the GitLab runner spike and eval justify it. GitLab read, model, and context adapters, the handoff format, regression scorer, and security artifact generation are implemented but have not been exercised against live services. The workflow needs validation in an isolated GitLab test project; the shared independent eval format exists, but labeled cases have not been collected. A desktop/mobile visual check and filter click are complete; next, finish keyboard/screenreader accessibility review and validate runner controls. GitLab write access remains out of scope until a separate receiver contract and security review exist.

## Project documents

- `MVP_DECISION.md` – formal MVP boundary, user personas, input limits, provider matrix, and gate thresholds
- `KI-Review-Pipeline für das SDLC – Projektplan.md` – goal, scope and phases (German)
- `ROADMAP.md` – roadmap, maturity assessment, prioritized implementation plan, release gates
- `TESTSTRATEGIE.md` – test strategy and quality assurance matrix
- `THREAT_MODEL.md` – threat model and security architecture
- `TODO.md` – open roadmap and implementation tasks
- `eval/regression/` – format, runner, and scorer for shared, repository-separated adjudicated regression evaluations
- `security/` – threat-model template and compliance evidence register (not a compliance claim)
- `CLAUDE.md` – working rules for coding agents

The folder is not yet a Git repository.
