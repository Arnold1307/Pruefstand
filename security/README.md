# Security and compliance evidence

This folder is an evidence register and working process, not a compliance claim.
Applicability, control design, evidence sufficiency, retention, and sign-off must
be confirmed by the responsible security, legal, privacy, and compliance owners.

## Automated pipeline coverage

- `.gitlab-ci.yml` includes GitLab SAST and dependency-scanning v2 templates.
- The repository emits a CycloneDX 1.5 SBOM from declared `pyproject.toml`
  metadata. It is intentionally labelled `NOASSERTION` when the package license
  is undeclared. CI validates the CycloneDX format and application component;
  it warns about unresolved direct dependencies. This small generator does not
  resolve installed or transitive dependencies and is not a vulnerability scan.
- A local generation check produced one application component, zero declared
  dependencies, and `NOASSERTION` for the project license. The generated file
  was temporary; this is not dependency resolution or license clearance.
- Dependency and license results depend on a supported lockfile, GitLab version,
  configured license tier, package metadata, and runner access. A green job or an
  empty report is not evidence that an unscanned dependency set is clear.
- The current `pyproject.toml` declares no runtime dependencies and the project
  has no Python lockfile. GitLab's included Dependency-Scanning template may not
  produce meaningful Python coverage until a supported lockfile is committed.
  Confirm analyzer support and results on the target GitLab version before
  treating the job as a gate.
- The existing deterministic secret scanner is separate from GitLab's security
  analyzers and remains a prototype heuristic.
- A local, network-disabled Trivy 0.70.0 check of this checkout on 2026-10-27
  used only the `secret` and `license` scanners. It found one secret-shaped
  value in the intentionally synthetic `eval/cases/github-token-shape.diff`
  fixture and no license findings. This ad-hoc result is not a vulnerability
  scan, a GitLab CI result, or evidence that the repository's license is known.
- GitLab's supported license information is derived from recognized dependencies
  in SBOMs; it does not resolve the legal license of this repository itself.
  The project currently has no license declaration, so the emitted component is
  `NOASSERTION` and requires an owner decision.

## Per-feature threat review

Copy `FEATURE_THREAT_MODEL_TEMPLATE.md` for every feature before implementation.
Record assets, trust boundaries, abuse cases, privacy/data-classification impact,
mitigations, evidence links, residual risk, owner, and approval date. Keep the
record with the feature or link it from the evidence register below.
The feedback export now has a draft at
[`FEATURE_THREAT_MODEL_FEEDBACK.md`](FEATURE_THREAT_MODEL_FEEDBACK.md); its owner,
review, and managed-device storage policy are still open.

## Evidence workflow

1. Create or update a feature threat model and assign an owner.
2. Attach immutable CI artifact links, commit SHA, tool/template versions, and
   scan timestamps to `evidence-register.json`.
3. Record exceptions with a reason, risk owner, expiry, and remediation issue.
4. Have qualified reviewers decide legal applicability and control sufficiency;
   never infer certification or regulatory compliance from scanner output.

## Current evidence

`evidence-register.json` begins with open evidence requests. It must not be
presented as completed CRA, ISO/IEC 27001, or DORA evidence.
