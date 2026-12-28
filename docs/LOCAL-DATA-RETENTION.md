# Local data retention

The installation owner selected a 30-day retention period for local email copies
and AI analysis. Cleanup runs at backend startup and hourly while it is running.
Records may remain for up to one additional hour, or until the next startup when
the application is stopped. A failed cleanup is logged and retried on the next run.

Delete local history in the sidebar removes the signed-in account's local email
copies and AI action history immediately, clears its mailbox cache, and signs it
out. Other accounts, tasks, Gmail originals and Calendar events are preserved.
Gmail originals can be fetched again after a subsequent sign-in.

Minimal operation fingerprints and confirmed provider identifiers remain to prevent
duplicate sends and invitations. They contain no email body or attachment bytes.
The deletion feature is for local history, not complete account erasure.

Expired OAuth attempts are removed during cleanup. Expired application sessions
are removed after the 30-day cutoff. Google credentials remain in memory and are
discarded on disconnect or restart. In-memory message details expire after 60 seconds.

This cleanup does not erase backups, OneDrive version history, provider logs, or
external AI provider copies. Backup retention and restore-time deletion reconciliation
remain release requirements. Restore procedures must apply retention before serving
restored data. Manual deletion tombstones for backup reconciliation are still needed.
