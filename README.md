# Compliance Center

[![CI](https://github.com/switamariusz-engineerandAIresearch/soc2-iso27001-compliance-center/actions/workflows/ci.yml/badge.svg)](https://github.com/switamariusz-engineerandAIresearch/soc2-iso27001-compliance-center/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.12-blue) ![License](https://img.shields.io/badge/license-MIT-green)

Compliance Center is a multi-tenant SaaS application for running **SOC 2**, **ISO/IEC 27001:2022**,
**NIST CSF 2.0** and **GDPR** programs from one place. A single set of common controls maps to every
framework requirement it satisfies, so one piece of evidence counts everywhere it applies.

> **About the sample data.** The bundled tenant, *Brightpath Cloud (sample)*, is a fictional
> company. Its users, policies, risks, vendors and evidence are invented for demos and tests. They
> are not the repository owner's organization and no part of them is an audit result. Readiness
> percentages are a planning heuristic, not an audit opinion, certification or legal advice.

## Features

| # | Capability | What it does |
| --- | --- | --- |
| 1 | **Control management** | 34-control starter library with ownership, declared status, review cadence and a crosswalk to 174 requirements (SOC 2 TSC 38, ISO 27001 Annex A 93, NIST CSF 22, GDPR 21). Custom controls and custom mappings are supported. |
| 2 | **Evidence collection** | File upload (type and size limits, SHA-256 digest) or link evidence, linked to many controls, with collection and expiry dates and a review workflow (pending, accepted, rejected). Reviewers cannot approve their own uploads. |
| 3 | **Policy management** | Draft, in review, approved and retired lifecycle. Every approval writes an immutable version, and the last editor cannot approve. Editing an approved policy starts the next version. |
| 4 | **Risk register** | 5×5 likelihood × impact scoring, inherent and residual scores, treatment (mitigate, accept, transfer, avoid), owners, due dates and linked controls. Accepting a risk requires a rationale. |
| 5 | **Vendor management** | Inventory with criticality, risk rating, data classification, personal-data flag, DPA/BAA on-file flags (recorded facts, not legal conclusions), assurance reports and review dates. |
| 6 | **Audit readiness dashboard** | Per-framework readiness, control gap mix, evidence health (pending, expired, expiring), policy and vendor review debt, risk heatmap and an attention list. |
| 7 | **Executive reporting** | Excel workbook (summary, requirement gaps, control gaps, risks, vendors) and a self-contained printable HTML report. |
| 8 | **Gap analysis** | Implemented, partial, missing or not applicable for each control (from status and current evidence), rolled up to each framework requirement. |
| 9 | **RBAC** | `owner`, `admin`, `compliance_manager`, `contributor`, `auditor_readonly`, enforced on every API route. Contributors can update only the controls they own. |
| 10 | **Multi-tenancy** | `tenant_id` on every tenant-owned table, tenant derived only from the bearer token, cross-tenant IDs return 404, and composite foreign keys stop cross-tenant links at the database level. |

Also included: an append-only audit log, login lockout, security headers, OpenAPI docs, Docker,
Terraform for AWS (ECS Fargate, RDS PostgreSQL, S3 + KMS) and GitHub Actions CI.

## Architecture

```
Browser ──HTTPS──> ALB ──/api/*──> FastAPI (ECS) ──> PostgreSQL (RDS)
                     └──── /* ───> nginx + React        └──> S3 evidence bucket (KMS)
```

* **API**: Python 3.12, FastAPI, SQLAlchemy 2.x, Alembic, Pydantic v2. Stateless; horizontally scalable.
* **Web**: React 18 + TypeScript (Vite), served by unprivileged nginx with a strict CSP.
* **Data**: PostgreSQL in production. SQLite is supported for local runs and tests, and the same test suite runs on both.

See [docs/architecture.md](docs/architecture.md), [docs/database.md](docs/database.md),
[docs/api.md](docs/api.md) and [docs/security.md](docs/security.md).

## Folder structure

```
.
├── api/                          FastAPI service
│   ├── app/
│   │   ├── main.py               App factory, middleware (request ID, security headers), health checks
│   │   ├── config.py             Settings from CC_* environment variables
│   │   ├── db.py                 Engine, sessions, constraint naming convention
│   │   ├── models.py             SQLAlchemy models (16 tables)
│   │   ├── schemas.py            Pydantic request/response contracts (drive OpenAPI)
│   │   ├── security.py           Password hashing, opaque tokens, RBAC permission matrix
│   │   ├── deps.py               Auth dependency, permission guard, tenant-scoped lookups
│   │   ├── cli.py                `compliance-center` CLI: migrate, create-tenant, load-sample, openapi
│   │   ├── routers/              auth, admin (users, audit log), controls, evidence, policies, risks, vendors, insights
│   │   ├── services/             gap analysis, dashboard and exports, storage (local/S3), seed data, audit log
│   │   └── data/                 Framework catalog and starter control library with crosswalk (JSON)
│   ├── alembic/                  Migration environment and the initial schema migration
│   ├── tests/                    pytest suite (RBAC, tenant isolation, evidence, gaps, reports, migration parity)
│   ├── Dockerfile                Multi-stage, non-root image
│   └── pyproject.toml            Dependencies plus ruff, mypy and pytest configuration
├── web/                          React console (Vite + TypeScript)
│   ├── src/api.ts                Typed API client
│   ├── src/components/ui.tsx     Shared components (badges, drawer, heatmap, forms, data hooks)
│   ├── src/pages/                Dashboard, Controls, Evidence, Policies, Risks, Vendors, Gaps, Reports, Users
│   ├── nginx.conf                Runtime config template (CSP, SPA routing, /api proxy)
│   └── Dockerfile
├── infra/terraform/              AWS deployment: VPC, ALB, ECS Fargate, RDS, S3, KMS, Secrets Manager
├── sample_data/                  Fictional Brightpath Cloud (sample) tenant and two evidence files
├── docs/                         Architecture, database schema, API, security, roadmap, OpenAPI snapshot
├── .github/workflows/            CI (lint, types, tests on SQLite + PostgreSQL, web build, Terraform, images) and manual image release
├── docker-compose.yml            PostgreSQL + migrations + API + web
└── Makefile                      Developer shortcuts (`make help`)
```

## Quick start with Docker Compose

```bash
cp .env.example .env                 # set POSTGRES_PASSWORD
docker compose up --build -d         # db, one-shot migrations, api on :8000, web on :8080
docker compose run --rm api compliance-center load-sample      # optional fictional demo tenant
open http://localhost:8080           # workspace "brightpath", e.g. marcus.chen@brightpath.example
```

The sample loader gives every sample user the password `Sample-Passw0rd!` unless you pass
`--password`. It refuses to run when `CC_ENVIRONMENT=production` unless you add `--force`.

To create a real tenant instead:

```bash
docker compose run --rm -e CC_OWNER_PASSWORD='<12+ chars, mixed>' api \
  compliance-center create-tenant --name "Example Corp" --slug example \
  --owner-email you@example.com --owner-name "Your Name"
```

## Run without Docker

Requires Python 3.12+ and Node 20+.

```bash
make install            # api/.venv with dev extras, and web/node_modules
make demo               # SQLite database api/compliance_center.db with the sample tenant
make dev-api            # http://localhost:8000  (docs at /docs)
make dev-web            # http://localhost:5173  (proxies /api to :8000)
```

To use PostgreSQL instead, set `CC_DATABASE_URL=postgresql+psycopg://user:pass@host:5432/db` before
`compliance-center migrate`.

### Sample users (fictional)

| Email | Role |
| --- | --- |
| olivia.reyes@brightpath.example | owner |
| sam.okafor@brightpath.example | admin |
| marcus.chen@brightpath.example | compliance_manager |
| priya.natarajan@brightpath.example | contributor |
| diego.alvarez@brightpath.example | contributor |
| avery.brooks@auditfirm.example | auditor_readonly |

## Roles and permissions

| Permission | owner | admin | compliance_manager | contributor | auditor_readonly |
| --- | :-: | :-: | :-: | :-: | :-: |
| Read all tenant data | ✓ | ✓ | ✓ | ✓ | ✓ |
| Manage controls and mappings | ✓ | ✓ | ✓ | | |
| Update status and notes of own controls | ✓ | ✓ | ✓ | ✓ | |
| Submit evidence | ✓ | ✓ | ✓ | ✓ | |
| Review evidence (not own) | ✓ | ✓ | ✓ | | |
| Manage and approve policies (not own edits) | ✓ | ✓ | ✓ | | |
| Manage risks and vendors | ✓ | ✓ | ✓ | | |
| Export reports | ✓ | ✓ | ✓ | | ✓ |
| View audit log | ✓ | ✓ | ✓ | | ✓ |
| Manage users (only owners grant owner) | ✓ | ✓ | | | |

## How gap analysis works

| Control declared status | Current evidence* | Gap status |
| --- | --- | --- |
| implemented | at least 1 | implemented |
| implemented | none | partial |
| in_progress | any | partial |
| not_started | at least 1 | partial |
| not_started | none | missing |
| not_applicable (justification required) | any | not_applicable |

\*Accepted and not past `valid_until`.

A requirement is *implemented* when all its applicable mapped controls are implemented, *partial*
when at least one is implemented or partial, *missing* otherwise or when nothing is mapped, and
*not applicable* when every mapped control is. Readiness is `(implemented + 0.5 × partial) /
applicable`.

With the sample tenant loaded, the dashboard reports 71.2% control readiness (18 implemented,
11 partial, 4 missing, 1 not applicable), and per framework GDPR 47.6%, ISO 27001 83.7%,
NIST CSF 72.7% and SOC 2 68.9%.

## API and OpenAPI

* Interactive docs: `http://localhost:8000/docs` (Swagger UI) and `/redoc`.
* Machine-readable spec: `GET /openapi.json`, or offline with `compliance-center openapi --output openapi.json`.
* A checked-in snapshot lives at [docs/openapi.json](docs/openapi.json). CI fails if a route is missing from it.

```bash
TOKEN=$(curl -s localhost:8000/api/v1/auth/login -H 'Content-Type: application/json' \
  -d '{"tenant":"brightpath","email":"marcus.chen@brightpath.example","password":"Sample-Passw0rd!"}' | jq -r .access_token)
curl -s localhost:8000/api/v1/gaps?framework=SOC2\&only_gaps=true -H "Authorization: Bearer $TOKEN" | jq '.frameworks[0].counts'
curl -s -o report.xlsx localhost:8000/api/v1/reports/executive.xlsx -H "Authorization: Bearer $TOKEN"
```

## Testing and quality

```bash
make lint                                    # ruff, ruff format --check, mypy, tsc
make test                                    # pytest on SQLite
CC_TEST_DATABASE_URL=postgresql+psycopg://user:pass@localhost:5432/throwaway make test-pg
```

The suite builds the schema with Alembic and asserts it matches the models, so migrations and
models cannot drift. It covers authentication and lockout, the RBAC matrix, cross-tenant
isolation (API and database level), the evidence lifecycle, policy segregation of duties, gap rules,
dashboard figures for the sample tenant and both report formats.

## Deployment

`infra/terraform` provisions a production-shaped AWS stack: VPC with public and private subnets
across two AZs, an HTTPS-only ALB (TLS 1.3 policy), ECS Fargate services for API and web,
Multi-AZ encrypted RDS PostgreSQL 16 with forced TLS, a versioned KMS-encrypted S3 evidence bucket
with public access blocked, Secrets Manager for the database URL, VPC flow logs and CloudWatch logs.

```bash
cd infra/terraform
cp terraform.tfvars.example terraform.tfvars        # images, certificate ARN, region
export TF_VAR_db_password="$(openssl rand -base64 32)"
terraform init && terraform plan
```

Configure the commented S3 backend in `versions.tf` first; the state contains the database URL
secret. Run migrations as a one-off task with the `migrate_command` output.

## CI/CD

* `.github/workflows/ci.yml` runs on pushes and pull requests with no secrets: ruff, mypy, pytest
  on SQLite and PostgreSQL (service container), the OpenAPI route check, the web type check and
  build, `terraform fmt` and `terraform validate`, and Docker image builds.
* `.github/workflows/release.yml` runs only when started by hand. It pushes versioned API and web
  images to GitHub Container Registry using the built-in `GITHUB_TOKEN`.

## Security notes

* Demo-grade authentication: bcrypt-hashed passwords and opaque bearer tokens (SHA-256 at rest,
  12-hour TTL, revocable). **It is not SSO.** SAML/OIDC and SCIM are on the roadmap.
* Tenant isolation is enforced three ways: token-derived tenant scoping, 404 on foreign IDs, and composite foreign keys.
* Uploads: extension allow-list, size cap, server-generated storage keys, content type derived
  server-side, `Content-Disposition: attachment` and `nosniff` on download.
* Every state change writes an audit event in the same transaction.
* Never commit `.env` or `terraform.tfvars`; both are git-ignored.

Details and the threat model are in [docs/security.md](docs/security.md).

## Roadmap

See [docs/roadmap.md](docs/roadmap.md).

## License

[MIT](LICENSE) © switamariusz-engineerandAIresearch
