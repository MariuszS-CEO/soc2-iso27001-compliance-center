# Sample data

Everything in this folder describes **Brightpath Cloud (sample)**, a fictional company used for demos
and automated tests. It is not the repository owner's organization, contains no real personal data
(all addresses use the reserved `.example` domain) and does not represent an audit result.

| File | Purpose |
| --- | --- |
| `brightpath_sample.json` | Users, control status, evidence metadata, policies, risks and vendors. Dates are day offsets from the load date so the demo never goes stale. |
| `evidence/*_SAMPLE.*` | Two small evidence files that the loader uploads through the storage backend. |

Load it with `compliance-center load-sample` (see the main README). Every sample user receives the
password passed with `--password` (default `Sample-Passw0rd!`, for local use only).
