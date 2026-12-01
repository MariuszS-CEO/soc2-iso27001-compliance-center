# Architecture

## Context

```
                      ┌──────────────────────────── AWS account ─────────────────────────────┐
 Users ──HTTPS──> ALB (TLS 1.3, HTTP→HTTPS) ──/api/*──> ECS Fargate: api (FastAPI, uvicorn) │
                      │        └──────── /* ───────> ECS Fargate: web (nginx + React)       │
                      │                                   │                                  │
                      │       private subnets             ├──> RDS PostgreSQL 16 (Multi-AZ,  │
                      │                                   │    KMS, forced TLS)              │
                      │                                   ├──> S3 evidence bucket (KMS,      │
                      │                                   │    versioned, TLS-only)          │
                      │                                   └──> Secrets Manager (DB URL)      │
                      └──────────────────────────────────────────────────────────────────────┘
```

Locally, `docker-compose.yml` runs the same containers with a PostgreSQL container, a one-shot
migration service and a named volume for evidence files.

## Components

| Component | Responsibility | Key modules |
| --- | --- | --- |
| HTTP layer | Routing, validation, auth, RBAC guard, error shape | `app/main.py`, `app/deps.py`, `app/routers/*` |
| Domain services | Gap analysis, dashboard metrics, exports, seeding, audit log | `app/services/*` |
| Persistence | SQLAlchemy 2.x models, Alembic migration, constraint naming | `app/models.py`, `alembic/` |
| Storage | Evidence objects on local disk or S3 behind one interface | `app/services/storage.py` |
| Web console | SPA calling the API with a bearer token | `web/src/*` |

### Request lifecycle

1. `request_context` middleware assigns or propagates `X-Request-ID`, adds security headers, logs latency.
2. `get_principal` hashes the bearer token, loads the token row and checks expiry and revocation,
   then loads an active user whose tenant matches the token.
3. `require(Permission.X)` checks the role's permission set.
4. Handlers load rows through `get_scoped(...)` or tenant-filtered queries. A row from another tenant
   behaves exactly like a missing row (404).
5. Mutations stage an `AuditEvent` in the same transaction and commit once.

## Key design decisions

| Decision | Rationale |
| --- | --- |
| **Shared database, `tenant_id` column** (pool model) | Lowest operational cost for a B2B SaaS at this stage. Isolation is enforced in three layers (token scoping, 404 semantics, composite FKs). PostgreSQL row-level security is the next hardening step (see roadmap). |
| **Common controls + crosswalk** | Customers implement a control once and satisfy several frameworks. `control_mappings` is a many-to-many between tenant controls and global framework requirements. |
| **Framework catalog as global reference data** | Requirements are identical across tenants. `frameworks.json` is synced idempotently on migrate. |
| **Opaque tokens instead of JWTs** | Instant revocation (logout, deactivation) and no signing keys to manage. Tokens are stored as SHA-256 digests. |
| **Readiness derived, never stored** | Gap status is computed from declared status plus evidence on each request, so it cannot go stale. Tenants hold hundreds of controls, so the computation is cheap. |
| **Portable types** | `Uuid`, `String` plus `CHECK` constraints instead of native enums, so one migration runs on PostgreSQL and SQLite. |
| **Exports rendered server-side** | Reports are consistent regardless of client, and each export is audit-logged. |

## Scaling and operations

* The API is stateless. Scale ECS tasks horizontally; the database is the only shared state.
* Health: `/healthz` (liveness) and `/readyz` (database connectivity, used by the ALB target group).
* Logs: structured single-line access logs with request IDs, shipped to CloudWatch (KMS-encrypted).
* Migrations: `compliance-center migrate` runs as a one-off ECS task (Terraform output `migrate_command`).
* Backups: RDS automated backups (14 days) and S3 versioning for evidence.
