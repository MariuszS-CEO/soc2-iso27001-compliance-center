# Database schema

PostgreSQL 16 in production (SQLite for local runs and tests). The schema is created by
`api/alembic/versions/0001_initial_schema.py`. A test asserts that the migrated schema matches
the SQLAlchemy models exactly.

## Entity relationships

```
tenants 1─* users 1─* api_tokens
tenants 1─* controls *─* requirements *─1 frameworks        (via control_mappings)
tenants 1─* evidence  *─* controls                           (via evidence_controls)
tenants 1─* policies  *─* controls                           (via policy_controls)
           policies  1─* policy_versions
tenants 1─* risks     *─* controls                           (via risk_controls)
tenants 1─* vendors
tenants 1─* audit_events
```

`frameworks` and `requirements` are global reference data. Every other table carries a non-null
`tenant_id` (enforced by a test that inspects the metadata).

## Tables

| Table | Purpose | Notable columns and constraints |
| --- | --- | --- |
| `tenants` | Customer organizations | `slug` unique |
| `users` | Tenant members | `(tenant_id, email)` unique; `role` CHECK in 5 roles; `failed_logins`, `locked_until` |
| `api_tokens` | Bearer sessions | `token_hash` (SHA-256) unique; `expires_at`, `revoked_at` |
| `frameworks` | SOC2, ISO27001, NIST_CSF, GDPR | `code` unique |
| `requirements` | Framework criteria, Annex A controls, CSF categories, GDPR articles | `(framework_id, ref)` unique; `sort_order` |
| `controls` | Tenant's common controls | `(tenant_id, code)` unique; `(tenant_id, id)` unique for composite FKs; `status` CHECK; `owner_id`; `review_frequency_days`, `last_reviewed_at`; `na_justification` |
| `control_mappings` | Crosswalk | FK `(tenant_id, control_id)` → `controls(tenant_id, id)`; `(control_id, requirement_id)` unique |
| `evidence` | Evidence metadata | `status` and `kind` CHECK; `sha256`, `storage_key`, `file_size`; `collected_on`, `valid_until`; uploader and reviewer |
| `evidence_controls` | Evidence ↔ control | PK `(evidence_id, control_id)`; both FKs composite with `tenant_id` |
| `policies` | Policy documents | `(tenant_id, code)` unique; `status` CHECK; integer `version`; `last_edited_by`, `approved_by`; `next_review_date`; `is_sample` |
| `policy_versions` | Immutable approved text | `(policy_id, version)` unique |
| `policy_controls` | Policy ↔ control | composite FKs |
| `risks` | Risk register | `(tenant_id, ref)` unique; `likelihood`/`impact` CHECK 1–5; residual pair; `treatment` and `status` CHECK |
| `risk_controls` | Risk ↔ mitigating control | composite FKs |
| `vendors` | Third parties | `(tenant_id, name)` unique; level and classification CHECKs; `processes_personal_data`, `dpa_signed`, `baa_signed` |
| `audit_events` | Append-only activity log | index `(tenant_id, created_at)`; JSON `detail`; `ip_address` |

## Tenant integrity at the database level

Parent tables expose `UNIQUE (tenant_id, id)`. Link tables reference them with composite foreign
keys, for example:

```sql
FOREIGN KEY (tenant_id, evidence_id) REFERENCES evidence (tenant_id, id) ON DELETE CASCADE,
FOREIGN KEY (tenant_id, control_id)  REFERENCES controls (tenant_id, id) ON DELETE CASCADE
```

A row linking tenant A's evidence to tenant B's control cannot exist, even if application code had a
bug. `tests/test_tenancy.py::test_database_rejects_cross_tenant_links` proves it.

## Conventions

* Primary keys are UUIDv4 (`uuid` on PostgreSQL, `CHAR(32)` on SQLite).
* Timestamps are `timestamptz` in UTC. Business dates (`valid_until`, `due_date`) are `date`.
* Constraint names follow a fixed naming convention (`pk_`, `fk_`, `uq_`, `ix_`, `ck_`) so migrations are deterministic.
* Deleting a tenant cascades to all tenant-owned rows. User deletion nulls ownership references.
