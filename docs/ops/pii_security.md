# Files that name people

The repository is public and holds no personal data; everything that names people lives under
git-ignored folders: `data/lake/` (loaded records), `data/derived/` (match outputs and CSV
exports), `data/audit/` (the action log) and `config/private/` (suppression lists and
business settings).

| Control | How | Status |
|---|---|---|
| Encryption at rest | Keep the repository's `data/` on an encrypted volume (FileVault on macOS, BitLocker on Windows, LUKS on Linux). The lake copy in object storage uses the provider's server-side encryption. | Machine setup, not code |
| Least privilege | `uv run python -m equity.security check` lists any of those folders or files the group or other users can read; `fix` makes them owner-only (0700 / 0600). POSIX only; on Windows use the volume's ACLs. | Built |
| Purpose and action logging | Every CSV export (`equity.suppression.export_csv`) appends one line to `data/audit/actions.jsonl`: time, user, file, rows written, rows suppressed, whether suppression lists were applied, purpose. Counts only, never names. | Built |
| Suppression | Protected-person, do-not-contact and deletion-request lists applied at every export, and checked by the action gate (`config/private/README.md`). | Built |
| Retention | `config/retention.yaml`: days to keep exports and action-log lines. `uv run python -m equity.security prune` deletes past them; under a null value it deletes nothing. | Waiting on Brandon's numbers |

Derived Parquet files (matches, people, review queues) are rebuilt by each match run; they
are not pruned by age, since the next run replaces them.
