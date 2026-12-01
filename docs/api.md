# API reference

Base path: `/api/v1`. All endpoints except login and health checks require
`Authorization: Bearer <token>`. The full contract is in [openapi.json](openapi.json), served live
at `/openapi.json`, `/docs` (Swagger UI) and `/redoc`. Regenerate the snapshot with `make openapi`.

## Endpoints

| Method | Path | Permission | Notes |
| --- | --- | --- | --- |
| POST | `/auth/login` | none | `{tenant, email, password}` → `{access_token, expires_at}`. Generic 401 on any failure; locks after 5 failures for 15 min. |
| POST | `/auth/logout` | any | Revokes the current token |
| GET | `/auth/me` | any | User, tenant, effective permissions |
| GET | `/users` | read | |
| POST | `/users` | users:manage | Only an owner can create an owner; password policy enforced |
| PATCH | `/users/{id}` | users:manage | Keeps at least one active owner; no self role change |
| GET | `/audit-events` | audit_log:view | Paginated (`limit`, `offset`, `entity_type`) |
| GET | `/frameworks` | read | With requirement counts |
| GET | `/frameworks/{code}/requirements` | read | |
| GET | `/controls` | read | Filters: `status`, `gap_status`, `framework`, `owner_id`, `q` |
| POST | `/controls` | controls:manage | Optional `requirement_ids` |
| POST | `/controls/install-library` | controls:manage | Idempotent starter library install |
| GET | `/controls/{id}` | read | Mappings, evidence, linked policies and risks |
| PATCH | `/controls/{id}` | controls:update_owned | Contributors: own controls; `status`, `implementation_notes`, `na_justification`, `last_reviewed_at` only |
| PUT | `/controls/{id}/mappings` | controls:manage | Replace crosswalk |
| DELETE | `/controls/{id}` | controls:manage | |
| GET | `/evidence` | read | Filters: `status`, `control_id`, `expired`, `expiring_within_days` |
| POST | `/evidence` | evidence:submit | `multipart/form-data`: `title`, `collected_on`, `kind`, `valid_until`, `source_url`, `control_ids[]`, `file` |
| GET | `/evidence/{id}` | read | |
| PATCH | `/evidence/{id}` | evidence:submit | Contributors: own pending items only |
| POST | `/evidence/{id}/review` | evidence:review | `{decision, comment}`; comment required to reject; not on own upload |
| GET | `/evidence/{id}/download` | read | Attachment download, audit-logged |
| DELETE | `/evidence/{id}` | evidence:review | Removes the stored object too |
| GET/POST | `/policies` | read / policies:manage | |
| GET/PATCH | `/policies/{id}` | read / policies:manage | Editing approved text starts version n+1 as a draft |
| POST | `/policies/{id}/submit` | policies:manage | draft → in_review |
| POST | `/policies/{id}/approve` | policies:approve | in_review → approved; approver ≠ last editor; snapshot saved |
| POST | `/policies/{id}/retire` | policies:manage | |
| GET | `/policies/{id}/versions` | read | |
| GET/POST | `/risks` | read / risks:manage | Sorted by inherent score; `min_score`, `status` filters |
| GET/PATCH/DELETE | `/risks/{id}` | read / risks:manage | Acceptance requires a rationale |
| GET/POST | `/vendors` | read / vendors:manage | Filters: `status`, `criticality` |
| GET/PATCH/DELETE | `/vendors/{id}` | read / vendors:manage | Unknown fields rejected |
| GET | `/dashboard` | read | Readiness and health metrics |
| GET | `/gaps` | read | `framework` (repeatable), `only_gaps` |
| GET | `/reports/executive.xlsx` | reports:export | Excel workbook |
| GET | `/reports/executive.html` | reports:export | Self-contained HTML (print to PDF) |
| GET | `/healthz`, `/readyz` | none | Liveness, readiness (DB) |

## Errors

FastAPI's standard shape: `{"detail": "..."}` or a list of validation errors (422). Unhandled
errors return `{"detail": "Internal server error", "request_id": "..."}` and are logged with the same
request ID that is returned in the `X-Request-ID` header.

| Status | Meaning |
| --- | --- |
| 401 | Missing, invalid, expired or revoked token; failed login |
| 403 | Authenticated but the role lacks the permission |
| 404 | Not found **or belongs to another tenant** |
| 409 | Duplicate code/name, invalid workflow transition, segregation-of-duties violation |
| 413 / 415 | Upload too large / file type not allowed |
| 422 | Validation error, unknown linked control or user |
