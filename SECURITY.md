# Security Policy

CHART (Climate-Health Adaptation and Response Tool) processes health surveillance
and climate data, and integrates with national health information systems
(DHIS2, FHIR). We take the security of this platform and the data it handles seriously.

## Supported Versions

| Version | Supported |
|---------|-----------|
| `main` (latest) | ✅ |
| Latest tagged release | ✅ |
| Older releases | ❌ |

## Reporting a Vulnerability

**Please do not open public issues, discussions, or PRs for security problems.**

Report privately via either:

- **GitHub Private Vulnerability Reporting** — "Report a vulnerability" under the
  repo's Security tab (preferred)
- **Email:** `<info@scopeimpact.fi>` 

Please include:
- Affected component (API, frontend, DLNM/modelling pipeline, DHIS2/FHIR connector, infra)
- Steps to reproduce or proof of concept
- Potential impact (e.g. data exposure, auth bypass, integrity of model outputs)
- Your name/handle if you'd like credit

**Do not include real patient, health-facility, or personally identifiable data
in your report.** Use synthetic data or redact it.

## Response Timeline

| Stage | Target |
|-------|--------|
| Acknowledgement | 3 business days |
| Initial assessment & severity | 7 business days |
| Fix or mitigation (critical/high) | 30 days |
| Fix or mitigation (medium/low) | 90 days |

We'll keep you updated and coordinate disclosure timing with you. Please allow
us to release a fix before you disclose publicly.

## Scope

**In scope**
- This repository and its deployed services
- Authentication, authorisation, and multi-tenant/country data separation
- DHIS2 / FHIR integration endpoints and credential handling
- Data pipelines and model outputs (including tampering that could distort
  early-warning signals)
- Infrastructure-as-code and CI/CD configuration in this repo

**Out of scope**
- Third-party platforms we integrate with (report to DHIS2, the FHIR server vendor, etc.)
- Partner or government-hosted instances we don't operate
- Social engineering, physical attacks, or denial-of-service testing
- Reports from automated scanners with no demonstrated impact

## Safe Harbour

We won't pursue legal action over good-faith research that:
- Avoids accessing, modifying, or retaining data that isn't yours
- Stops and reports right away if you encounter real health or personal data
- Doesn't degrade service for users or partner health systems
- Follows this policy's disclosure process

## Data Protection

Where a vulnerability could affect personal or health data, we'll assess our
obligations under applicable data protection law (e.g. UK GDPR, Kenya Data
Protection Act 2019, India DPDP Act 2023) and notify affected partners and
regulators as needed.

## Security Practices

- Dependencies are monitored with Dependabot / `<tool>`
- Secrets are never committed; use `<secrets manager>` and environment config
- Contributors should follow the guidance in `CONTRIBUTING.md`
