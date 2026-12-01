# Quarterly Backup Restore Test (SAMPLE)

Fictional evidence for **Brightpath Cloud (sample)**. Not a real test record.

| Item | Result |
| --- | --- |
| Backup source | Primary PostgreSQL cluster (sample) |
| Snapshot restored | Latest daily snapshot, copied to isolated recovery account |
| Target RPO / measured | 24 h / 18 h |
| Target RTO / measured | 4 h / 1 h 42 min |
| Integrity checks | Row counts and checksums matched on 12 of 12 sampled tables |
| Issues | Restore runbook step 7 referenced a renamed IAM role (fixed, ticket OPS-311) |

Performed by: Diego Alvarez (sample). Reviewed by: Marcus Chen (sample).
