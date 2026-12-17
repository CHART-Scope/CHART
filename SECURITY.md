# Security Policy

CHART (Climate and Health Adaptation and Response Tool) processes climate
data and aggregate, place-level health indicators to support heat action
planning. It is designed for aggregate data; it does not hold patient-level
records.

## Supported Versions

| Branch                  | Supported                                        |
| ----------------------- | ------------------------------------------------ |
| `main`                  | Yes. Released code, deployed to the public site. |
| `dev`                   | Yes. Integration branch; fixes land here first.  |
| Forks and older commits | No                                               |

## Reporting a Vulnerability

Do not open public issues, discussions or pull requests for security
problems. Report privately through one of:

- GitHub private vulnerability reporting: "Report a vulnerability" under the
  repository's Security tab (preferred).
- Email: info@scopeimpact.fi, with "CHART security" in the subject.

Please include:

- The affected component (web app, API, jobs worker, model pipeline, Keycloak
  sign-in, infrastructure or CI configuration).
- Steps to reproduce or a proof of concept.
- The impact you see, for example data exposure, authorisation bypass or
  tampering with model outputs.
- Your name or handle if you would like credit.

Do not include real personal data in a report. Use synthetic data or redact.

## Response Timeline

| Stage                                | Target          |
| ------------------------------------ | --------------- |
| Acknowledgement                      | 3 business days |
| Initial assessment and severity      | 7 business days |
| Fix or mitigation, critical and high | 30 days         |
| Fix or mitigation, medium and low    | 90 days         |

We will keep you informed and coordinate disclosure timing with you. Please
allow us to release a fix before you disclose publicly.

## Scope

In scope:

- This repository and the deployment it describes, including the public site.
- Authentication, authorisation, and workspace and country data separation.
- Data pipelines and model outputs, including tampering that could distort
  heat-health risk signals.
- Infrastructure as code and CI/CD configuration in this repository.

Out of scope:

- Third-party services we depend on (report to the vendor).
- Instances hosted by partners that we do not operate.
- Social engineering, physical attacks and denial-of-service testing.
- Reports from automated scanners with no demonstrated impact.

## Safe Harbour

We will not pursue legal action over good-faith research that:

- Avoids accessing, modifying or retaining data that is not yours.
- Stops and reports immediately on encountering real personal data.
- Does not degrade the service for users.
- Follows the disclosure process in this policy.

## Data Protection

Where a vulnerability could affect personal data, we assess our obligations
under applicable data protection law (for example the EU GDPR, the Kenya Data
Protection Act 2019 and the India DPDP Act 2023) and notify affected partners
and regulators as required.

## Security Practices

- Dependencies are kept current by Dependabot; container images are scanned
  with Trivy in CI and a release is blocked on fixable critical or high findings.
- Secrets are never committed. Runtime configuration is held in AWS Secrets
  Manager and read by the host at deploy time; GitHub secret scanning and push
  protection are enabled on the repository.
- Sign-in is handled by Keycloak; the admin console is not exposed publicly.
- Infrastructure is defined in Terraform under `infra/aws/terraform`, with
  private, encrypted, versioned storage and no SSH access to the host.
- Contributors follow `CONTRIBUTING.md`; maintainers follow `GOVERNANCE.md`.
