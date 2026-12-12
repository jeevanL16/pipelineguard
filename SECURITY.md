# Security Policy

## Supported Versions

| Version | Supported |
|---|---|
| `1.0.x` | Yes |
| `< 1.0` | No (upgrade to `1.0.0`) |

## Reporting a Vulnerability

Do **not** open a public GitHub issue for suspected security vulnerabilities.

Report vulnerabilities privately through GitHub Security Advisories:
- **Advisory Portal:** https://github.com/jeevanL16/pipelineguard/security/advisories/new
- **Machine-readable contact:** `/.well-known/security.txt`

Please include:
1. Affected component (`backend/app`, `dashboard/`, `security/workflow`, `security/secrets`, `security/artifacts`, `deploy/`).
2. Steps or proof-of-concept to reproduce the issue.
3. Impact assessment and any suggested mitigation.

We acknowledge vulnerability reports within **3 business days** and aim to publish verified remediations or coordinated advisories promptly based on severity.

## Test Material Scope Note

Files under `security/workflow/labs/` and `security/secrets/test/samples/` (along with unit-test YAML/JSON payloads in `**/tests/`) contain **intentionally vulnerable workflows and synthetic dummy secret patterns** used exclusively to verify detection rules and redaction controls. Findings reported inside those fixture directories are expected scanner test inputs rather than active credentials or production misconfigurations.
