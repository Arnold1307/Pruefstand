# Pruefstand: Threat Model

Stand: 5. November 2026 · Version: 1.2 · Geltungsbereich: Prüfstand 1.0.0 (lokal getaggt, nicht gepusht)

## System und Schutzbedarf

Der aktuelle Prototyp validiert JSON-Berichte, scannt Unified Diffs lokal nach wenigen Secret-Mustern und zeigt Berichte in einer lokalen Browserseite. Die GitLab-CI führt Tests und den Scanner gegen Merge-Request-Inhalte aus und speichert einen kurzlebigen JSON-Bericht. Alle externen Integrationsadapter sind standardmäßig deaktiviert.

Seit v0.3.0 enthält das Repository optionale Integrationsadapter. Der GitLab-Adapter liest MR-Metadaten und Diffseiten; Skill Platform und company-mcp werden über lesende Endpunkte abgefragt; der OpenWiki-Adapter liest konfigurierte lokale Markdown-Dateien. Der Modelladapter ist nur bei ausdrücklicher Konfiguration aktiv und verlangt HTTPS sowie eine Source-Freigabe. Diese Adapter sind nicht gegen Live-Dienste validiert. Es gibt weiterhin keinen GitLab-Schreibclient und keinen vereinbarten ACTOR-/Flightdeck-Empfangsvertrag; Handoffs und Skill-Regelvorschläge werden nur als lokale Artefakte vorbereitet.

Zu schützen sind Quelltext und mögliche Geheimnisse in Diffs, der Runner und seine Zugangsdaten, die Integrität von Befunden sowie die Verfügbarkeit der Pipeline. Nutzer sollen weder Geheimnisse in Berichten erhalten noch aus einem synthetischen Scanner-Treffer auf bestätigte Ausnutzbarkeit schließen.

## Trust Boundaries und Datenfluss

```text
Untrusted MR commit, diff, and CI configuration
        │
        ▼
GitLab job definition ──► runner + CI variables ──► test / scan process
                              │                           │
                              └─ job token                ▼
                                                     JSON artifact
                                                          │ manual download
                                                          ▼
User-selected JSON file ─────────────────────────► local browser page
```

The diagram has two separate processing paths: CI artifacts are downloaded or otherwise made available to a reviewer; the static browser page itself does not fetch them. An uploaded report stays in the browser tab. That separation is a product boundary, not an automatic authorization check.

Optional v0.3.0 read/review path:

```text
GitLab MR API (read-only) → local secret scan ── possible secret → JSON report only
                                      └─ no indicator + explicit approval → OpenWiki / company-mcp context
                                                                            → configured model → validated report
```

This path runs only through explicit environment configuration. It blocks model submission when a secret indicator appears in added, removed, or context lines. The heuristic is not a guarantee. No path writes to GitLab or an agent service.

v0.4.0 agent CLI (`pruefstand-agent`, PR-Agent-style commands) uses the same gates and adds these controls:

- **Token exfiltration via MR URL:** `--mr_url` must start with `PRUEFSTAND_GITLAB_URL`; a token is never sent to a host taken from the argument.
- **Self-configuration by an MR:** `.pruefstand.toml` can only change known, non-secret keys (prompt extras, limits, ignore globs). It cannot enable the model, set endpoints or enable publishing. The CI job passes an empty `--config`, so the MR checkout's file is ignored there. Note: `ignore_globs` and `extra_instructions` shape what the model sees; treat repository-level config as untrusted outside CI too.
- **Additional untrusted input:** MR title, description and `ask` questions are checked for secret indicators before transfer and marked as untrusted data in the prompt.
- **Model output:** findings and suggestions must anchor to added lines, use allowed values and contain no secret indicators, otherwise they are dropped; Markdown output HTML-escapes model text.
- **Partial review visibility:** files dropped by compression or `ignore_globs` are named in the result notes.
- **Local git provider (`--local`):** a repository's git config could otherwise start programs (external diff, textconv, fsmonitor, pager). The provider disables these per call and accepts only plain refs as `--base`; it runs only `rev-parse`, `diff` and `log`.
- **Compliance checklist:** loaded only from operator input (`--checklist`, `PRUEFSTAND_COMPLIANCE_FILE`), schema-checked, secret-checked before model transfer. Regex rules are bounded in pattern and line length but can still be slow if written pathologically; checklists are trusted configuration. Pattern findings never include the matched line.

## Threats and controls

| Threat / attacker | Path and impact | Current controls | Remaining risk / required action |
| --- | --- | --- | --- |
| Malicious fork contributor | Change source, tests, or CI config so the runner executes code that reads CI variables or abuses its token | No model/deploy secret is required by this prototype; jobs use pinned Python images and limited artifacts | **High:** both test and scan jobs execute code from the MR checkout. Run only on isolated, ephemeral, unprivileged runners; do not expose protected variables or deployment credentials; review fork pipeline policy and the CI configuration source before running in the parent project |
| Malicious or accidental secret in diff | Added line is copied into a finding, log, or artifact | Scanner stores rule/category/file/line and a generic explanation, not the matched value; bounded report and artifact retention | Validate this guarantee with synthetic canary values in logs and artifacts. Scanner is heuristic and can miss formats or false-positive; use a dedicated secret scanner for enforcement |
| Resource exhaustion | Very large diff or many matches consume runner time/memory | Diff length, line count, and finding count limits; report upload is size-limited | Runner-level CPU, memory, wall-clock, disk and concurrency limits still need configuration. Python limits do not constrain total runner use |
| Prompt injection in source or MR text | Model follows hostile text, changes policy, or asks for tools | The model adapter grants no tools or write access; source/context are framed as untrusted data; structured outputs are schema-validated and line-checked | Instructions in data can still manipulate model judgments. Test injection with harmless fixtures, keep model data access approved, and never authorize side effects from model output |
| Artifact or report injection | Attacker supplies HTML/JS payloads in report fields to execute in reviewer browser | Frontend renders untrusted report values with `textContent`, has no remote asset or network dependency, and rejects unknown schema fields | Preserve this invariant in future components; never render report Markdown/HTML without a sanitizer and a reviewed policy |
| MR read-adapter abuse | Malicious MR returns oversized or malformed diff/API data, or a token has broader privileges than intended | Response and diff limits, bounded pagination, strict commit-SHA validation, no write API | Use a read-only project/job token, restrict it to the target project, and validate on an isolated GitLab instance |
| Source sent to a model | A diff or retrieved wiki/skill contains secrets, personal data, or prompt injection | Model processing is opt-in, requires explicit source authorization and HTTPS, local secret findings block submission, outputs are schema-validated and line-checked; retrieved text is framed as untrusted data | Heuristic secret detection cannot guarantee redaction. Approve provider/data class, region, retention, and contract before enabling; keep model keys unavailable to fork/MR jobs |
| Forged or misleading team context | Wiki or skill content is stale, malicious, or unauthorized | Context sources are explicit; MCP calls use tenant/project scoping and read-only tools; findings still require evidence | Record source/version provenance in future reports and review imported context; no context content is treated as executable instruction |
| Premature agent/skill write | A draft finding or recurring pattern triggers an unintended agent action or published skill | Handoff is marked `prepared` with human review required; proposals are local draft artifacts; no receiver or publishing client exists | Define and review receiver schemas, authorization, idempotency, and audit requirements before enabling a write integration |
| Cross-project token misuse | Job token is stolen or used to access other projects | Read adapter uses a job token only when configured; no GitLab write API is implemented | GitLab job-token access follows the triggering user's permissions and project allowlist; keep permissions narrow and do not allow push. Runner security remains essential |
| Artifact disclosure / retention | Report or logs expose project identifiers, source paths, or a missed secret | Report artifact expires after seven days; scanner does not include matched secret text | Confirm project visibility and artifact access policy in the target GitLab instance. Set retention to the minimum needed and review logs before pilot |
| Misleading quality claim | Synthetic patterns achieve a perfect score but real diffs are missed | README, plan and test strategy label the ten-case corpus synthetic smoke-only | Collect an independently labeled, licensed, repository-separated set; publish sample counts, per-category metrics, confidence intervals, and known limits |

## Required deployment conditions

The pipeline is a prototype and is **not approved for untrusted shared runners or secret-bearing CI contexts**. Before a pilot:

1. Put CI policy in a maintainer-controlled, protected source (or enforce it through GitLab pipeline execution policy); a merge request can change repository CI configuration.
2. Use isolated, ephemeral runners with no privileged container mode, host mounts, Docker socket, shared shell executor, or persistence between untrusted jobs. Apply resource quotas and kill-on-timeout.
3. Expose no protected variables, model keys, deployment credentials, or reusable write tokens to fork/MR jobs. Disable or carefully gate parent-project execution of fork pipelines.
4. Restrict job-token permissions and allowlists; do not enable repository push. Verify actual permissions in a test project for the target GitLab version.
5. Keep CI artifacts private, short-lived, and free of source snippets; inspect a canary diff before enabling broader use.
6. Record runner image digest, CI configuration revision, scanner/rule version, and report schema version for every result.

Pinned container images improve reproducibility; they do not isolate hostile code or secure the runner host. The scanner job executes Python from the checked-out revision, so an attacker who changes that code can execute arbitrary commands within the job's runner boundary.

GitLab's SAST and dependency-scanning templates and the local CycloneDX metadata
export are evidence producers only. An empty or missing dependency report is not
proof of a clean dependency tree; the current project has no lockfile or declared
runtime dependencies and no project license declaration. The per-feature threat
model template and evidence register are process artifacts, not compliance
attestations.

## Decisions required before model or write integration

- Choose self-managed versus hosted GitLab versions and the runner ownership/isolation model.
- Define source-code and report data classification, model-provider allowlist, processing region, retention, and deletion.
- Treat model output as untrusted. A model can propose a finding; only a separate deterministic policy may authorize side effects.
- Keep comment, gate, and autofix capabilities disabled by default. If introduced, use action-specific least privilege, idempotency, audit records, and an explicit operator control.
- Review privacy, customer obligations, and regulatory applicability with qualified stakeholders; this document is an engineering threat model, not a legal assessment.

## References

- [GitLab merge request pipeline security, including fork pipelines](https://docs.gitlab.com/ci/pipelines/merge_request_pipelines/)
- [GitLab CI/CD job token security and permissions](https://docs.gitlab.com/ci/jobs/ci_job_token/)
- [OWASP LLM Prompt Injection Prevention Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html)
- [NIST SP 800-218 Secure Software Development Framework](https://csrc.nist.gov/projects/ssdf)
