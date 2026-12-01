# Roadmap

Status as of v0.1.0. Items are ordered by expected value within each horizon.

## Now (v0.1, shipped)

- [x] Common control library with a crosswalk to SOC 2 TSC, ISO 27001:2022 Annex A, NIST CSF 2.0 and GDPR
- [x] Evidence upload and review with expiry tracking, segregation of duties and audit trail
- [x] Policy lifecycle with immutable approved versions
- [x] Risk register (5×5) with residual scoring and control linkage
- [x] Vendor inventory with review cadence and DPA/BAA flags
- [x] Gap analysis, readiness dashboard and executive Excel/HTML reports
- [x] RBAC (5 roles) and multi-tenancy with database-enforced link integrity
- [x] Docker Compose, Terraform for AWS ECS/RDS/S3, GitHub Actions CI

## Next (v0.2–v0.3)

- [ ] **Enterprise identity**: OIDC/SAML SSO, enforced MFA, SCIM provisioning, HttpOnly cookie sessions
- [ ] **PostgreSQL row-level security** keyed on a per-request `app.tenant_id` setting, as a fourth isolation layer
- [ ] **Evidence automation**: connectors that collect evidence on a schedule (cloud configuration, IdP MFA status, repository branch protection, HR offboarding)
- [ ] **Malware scanning** of uploads and quarantine workflow
- [ ] **Tasks and reminders**: owners notified before evidence expires or reviews fall due (email and Slack)
- [ ] **Auditor workspace**: time-boxed external auditor accounts, evidence request lists, sample selection
- [ ] **PDF export** rendered server-side, with tenant branding

## Later (v0.4+)

- [ ] Additional frameworks: HIPAA Security Rule, PCI DSS v4.0, ISO 27701, CIS Controls v8, EU NIS2 and DORA mappings
- [ ] Framework version migrations (for example ISO 27001:2013 → 2022 transition mapping)
- [ ] Vendor security questionnaires sent and scored inside the product
- [ ] Trust center: share selected policies and certifications with customers under NDA
- [ ] Control testing schedules with test procedures, samples and results
- [ ] Public REST API tokens per integration with scoped permissions, plus webhooks
- [ ] Data residency (EU and US deployments) and customer-managed encryption keys

## Engineering

- [ ] OpenTelemetry tracing and metrics; SLOs on API latency and error rate
- [ ] Blue/green deployments with automatic migration gates
- [ ] Load tests for tenants with 1,000+ controls and 50,000 evidence items
- [ ] Playwright end-to-end tests for the console
