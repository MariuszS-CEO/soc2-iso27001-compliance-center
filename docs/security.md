# Security design

This document describes the controls built into Compliance Center and the known limits of the
current release. It is engineering documentation, not a statement that any organization is
compliant with a framework.

## Threat model (summary)

| Asset | Threat | Mitigation |
| --- | --- | --- |
| Tenant data | Cross-tenant read or write (IDOR) | Tenant taken only from the token; tenant-filtered queries; foreign IDs return 404; composite FKs; isolation tests for every resource type |
| Accounts | Credential stuffing, brute force | bcrypt (cost 12), lockout after 5 failures for 15 min, generic errors, timing equalization for unknown accounts |
| Sessions | Token theft or replay | 256-bit random tokens, SHA-256 at rest, 12-hour TTL, server-side revocation on logout and deactivation |
| Evidence files | Malicious upload, path traversal, stored XSS | Extension allow-list, size cap, server-generated keys, path containment check, server-derived content type, `attachment` disposition, `nosniff` |
| Integrity of compliance records | Self-approval, silent edits | Reviewers cannot accept their own evidence; the last policy editor cannot approve; approved policy text is versioned immutably; append-only audit log |
| Reports | Injection through user-controlled text | All HTML output escaped; report served with `default-src 'none'` CSP |
| Infrastructure | Exposed database or storage | Private subnets, security groups allow only ALB → tasks → DB, RDS forced TLS and KMS, S3 public access block and TLS-only policy |

## Authentication

The bundled login (tenant slug, email, password) is suitable for demos and small deployments.
It is **not SSO**: there is no SAML/OIDC, MFA or SCIM yet (see roadmap). Passwords must be at least 12
characters and mix at least three character classes. Tokens are opaque (`cc_` prefix, which helps
secret scanners), stored only as SHA-256 digests and validated on every request.

The web console keeps the token in `sessionStorage`, so it is cleared when the tab closes. Combined
with the strict CSP (`script-src 'self'`, no inline scripts) this limits XSS exposure. A
cookie-based session with `HttpOnly` and `SameSite=Strict` is planned alongside OIDC.

## Authorization

Permissions are defined once in `app/security.py` (`ROLE_PERMISSIONS`) and enforced by the
`require(...)` dependency on every route. Resource-level rules (owned controls, own pending
evidence, owner-role changes, the last-owner guard) are enforced in the handlers and covered by tests.

## Data protection

* In transit: TLS 1.2+ at the ALB (TLS 1.3 policy), `rds.force_ssl=1`, `sslmode=require` in the DB URL, HSTS in production.
* At rest: RDS, S3, Secrets Manager and CloudWatch Logs encrypted with a customer-managed KMS key with rotation.
* Evidence objects are written with `ServerSideEncryption=aws:kms`. Local storage uses `0600` files in `0700` directories.
* Secrets: none in the repository. The DB password is a sensitive Terraform variable delivered to tasks through Secrets Manager.

## Logging and audit

Every state change (`*.created`, `*.updated`, `*.deleted`, reviews, approvals, logins, lockouts,
downloads and exports) writes an `audit_events` row in the same transaction, with actor, entity,
details and source IP. The API exposes no update or delete path for audit events. Access logs carry
a request ID that is echoed to clients.

## HTTP hardening

API responses: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`,
`Permissions-Policy`, `Cross-Origin-Opener-Policy`, and HSTS in production. CORS is an explicit
allow-list without credentials. The web container runs nginx as non-root with a strict CSP and
`server_tokens off`. The API container runs as UID 10001 with a read-only root filesystem on ECS.

## Known limitations

* In-process login lockout state is per user row; there is no IP-level rate limiting yet (use AWS WAF on the ALB).
* Uploaded files are not malware-scanned (planned: S3 event → scanning Lambda → quarantine).
* Readiness scoring is a heuristic and makes no audit judgement.

## Reporting a vulnerability

Please open a private security advisory on the GitHub repository rather than a public issue.
