# Security policy

## Supported versions

VICE//NULL is an experimental research project with no stable public release or guaranteed security support. The current development branch is not production-hardened. Do not expose experimental services to untrusted networks without an independent review.

## Reporting a vulnerability

If private vulnerability reporting is available, use the repository's Security tab to report privately. Otherwise request a private contact channel from the maintainer [Khushalzz](https://github.com/Khushalzz) without revealing vulnerability details in a public issue. A dedicated security email and response SLA have not been established.

Include the affected revision, environment, expected and observed behavior, impact, and a minimal authorized reproducer. Redact secrets and personal data. Do not include game binaries, proprietary assets or raw credentials. Do not test against other users' accounts or cloud resources without permission.

Allow the maintainer an opportunity to investigate and coordinate disclosure before publishing sensitive technical details. If a credential was exposed, revoke or rotate it immediately; deletion alone is insufficient.

## Deployment boundaries

Use disposable test resources, least-privilege credentials, authorized workloads, and isolated volumes. Keep session tokens private. Review cloud costs before running experiments. See [security and redistribution audit](docs/SECURITY_AND_REDISTRIBUTION_AUDIT.md) for release gates and known review limitations.
