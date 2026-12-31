# Feature Threat Model: Local review feedback export

Status: Draft v0.1  
Date: 2026-10-27  
Scope: Local collection and file export of human review decisions in `web/` and validation via `pruefstand-feedback`.

## Data flows and trust boundaries

```mermaid
flowchart LR
    A[Untrusted report JSON] --> B[Browser validation]
    B --> C[DOM rendering / text nodes]
    C --> D[Human reviewer input]
    D --> E[In-memory feedback map]
    E --> F[Client-side JSON Blob]
    F --> G[Downloaded feedback artifact]
    G --> H[pruefstand-feedback CLI]
    H --> I[Validated local JSON]
    I -.-> J[Future agent receiver / blocked]
```

Report values and reviewer input are untrusted. The browser page has no network
client. The future receiver is outside this feature and has no agreed contract.

## Abuse cases and mitigations

| Threat / abuse case | Impact | Likelihood | Existing control | Required mitigation | Evidence | Owner/status |
| --- | --- | --- | --- | --- | --- | --- |
| Malicious report text injects markup or script | Browser code execution or misleading UI | Medium | Report fields are rendered as text nodes; strict report validation; no remote assets | Keep text-only rendering and add browser interaction tests before wider use | `tests/test_frontend.py`; 62-test suite on both pinned Python CI images | Engineering / ongoing |
| Reviewer enters a secret or personal data in rationale | Sensitive data copied into a downloaded file or later shared | Medium | UI warning; explicit download; rationale capped at 2,000 characters; no automatic upload | Keep warning adjacent to input; classify exported artifacts as potentially sensitive; define deletion/sharing rules before receiver integration | `web/index.html`; `sdlc-contracts/schemas/review-feedback.schema.json` | Privacy owner unassigned |
| Tampered or malformed feedback changes the review record | Incorrect attribution, duplicate decisions, or receiver errors | Low | Versioned strict schema; CLI validates version, source SHA, timestamp, IDs, decisions, and rationale | Receiver must revalidate, bind finding IDs to the exact report, and audit rejection reasons | `src/pruefstand/feedback.py`; `tests/test_feedback.py` | Engineering / local checks pass |
| Downloaded artifact is disclosed through device sync or broad file permissions | Project/review data disclosure | Medium | Artifact is created only after an explicit click and remains local to the browser's download flow | Set approved storage and retention policy; do not treat “local download” as equivalent to encrypted storage | Not yet tested in managed desktop environment | Security / open |
| Future receiver accepts forged or replayed feedback | Agent behavior or evaluation data can be manipulated | Medium | No receiver or write client exists | Define authentication, authorization, idempotency, report binding, audit, expiry, and human approval before implementation | Receiver contract absent | Product/security / blocked on agreement |

## Security verification

- SAST result and commit: GitLab SAST not run; no Git repository/commit is available.
- Dependency/SBOM result and commit: local SBOM generator exists; project license is `NOASSERTION`; no dependency lockfile exists.
- Secret scan result and commit: local Trivy 0.70.0 offline scan found the intentional secret-shaped synthetic eval fixture; no source snippet was added to the report. No commit reference is available.
- Integration/abuse tests and commit: validator unit tests pass on both pinned CI Python images; browser export was not manually exercised; no receiver integration exists.
- Exceptions, expiry, and remediation issue: none recorded.
