# Feature threat model: <feature name>

- Status: Draft
- Owner: <name/role>
- Feature/spec revision: <immutable reference>
- Review date: <YYYY-MM-DD>
- Reviewers: <security/privacy/engineering as applicable>

## Purpose and scope

<What changes, intended users, deployment boundary, and explicit non-goals?>

## Data, assets, and classification

| Asset/data | Classification | Source | Destination | Retention | Owner |
| --- | --- | --- | --- | --- | --- |

## Components and trust boundaries

<Diagram or links. Mark untrusted MR/spec/wiki/model content, secrets, external
providers, CI runners, artifacts, and any write-capable endpoint.>

## Abuse cases and mitigations

| Threat / abuse case | Impact | Likelihood | Existing control | Required mitigation | Evidence | Owner/status |
| --- | --- | --- | --- | --- | --- | --- |

Consider authorization bypass, prompt injection, secret disclosure, SSRF,
dependency compromise, artifact tampering, data retention, tenant crossover,
resource exhaustion, and unsafe writes where relevant.

## Security verification

- SAST result and commit:
- Dependency/SBOM result and commit:
- Secret scan result and commit:
- Integration/abuse tests and commit:
- Exceptions, expiry, and remediation issue:

## Residual risk and decision

<Unresolved risks, explicit decision, approver, date, and review trigger.>
