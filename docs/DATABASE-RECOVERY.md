# Database migrations and recovery (SB-06)

The verified target for this repair is PostgreSQL 17.12. Hosting is deferred.
The local drill uses generated credentials and synthetic data in an ephemeral,
loopback-only Docker container. It never connects to the installation database.

## Startup and schema ownership

The locked PostgreSQL package is psycopg2. Plain `postgresql://` connection URLs
are normalized to `postgresql+psycopg2://`; this avoids SQLAlchemy selecting an
uninstalled driver. SQLite remains supported for isolated development tests.

Production requires `DATABASE_AUTO_MIGRATE=false`. Startup validates schema
versions, required tables/columns, the account uniqueness constraint and the
restore hold. It does not create tables or grant privileges. Automatic migration
is still the development default; production explicitly rejects that setting.

Use a separate database owner/migration login. The runtime login must not own the
database or tables, belong to an administrative/owner role, or receive schema
creation rights. `grant-runtime` grants data/sequence access, with read-only access
to the schema-version and restore-hold tables. Reapply grants after migrations.
Provision the runtime role through your database administrator with a generated
secret. No database passwords belong in commands committed to this repository.

The administration command reads `SB_DATABASE_URL` from the environment only.
It does not load the application's `.env` or initialize its database implicitly.

```powershell
# Supply SB_DATABASE_URL using the migration account from your secret store.
python -m backend.database_admin migrate
python -m backend.database_admin check
python -m backend.database_admin grant-runtime --role sendybuddy_runtime

# Application configuration uses the runtime account, not the migration account.
# APP_ENV=production
# DATABASE_AUTO_MIGRATE=false
```

Upgrades run transactionally with a PostgreSQL advisory lock. The drill covers
fresh installation, concurrent repeat migrations, a legacy ownership upgrade,
an injected DDL failure, rollback and retry. Unknown/newer schema versions are
rejected. Code rollback is only safe when its expected schema matches; do not
decrement schema versions or automatically downgrade a live database.

## Encrypted backups

Supply `SB_DATABASE_URL` for the source and `SB_BACKUP_KEY` from a separately
controlled secret store. The key is a standard Fernet key. Keep a recoverable copy
of the key separately from encrypted backups and the source checkout.

```powershell
python -m backend.database_admin backup --file D:/private-backups/sendybuddy.sbbackup
```

The parent directory must already exist with access restricted to the operator.
On Unix the file is created with mode 0600; on Windows restrict the parent folder's
ACL before use. The tool refuses existing filenames. Only authenticated ciphertext
is written to disk; PostgreSQL credentials are passed through the child environment,
never command arguments. Failure output omits SQL parameters, URLs and secret values.
`.sbbackup` files are ignored by Git.

The dump and verification manifest use one exported repeatable-read snapshot.
The manifest includes record digests and account counts for every application data
table, including duplicate-prevention records. The restore-control row is excluded
and recreated in a held state. This supports up to a 128 MiB custom-format dump
and a 256 MiB encrypted file. Encryption/decryption uses memory; this tool is not
a large-database streaming backup service.

Install matching PostgreSQL 17 client utilities (`pg_dump`, `pg_restore`). The
archive covers SendyBuddy's public tables and sequences. Database roles, extensions,
custom functions, other schemas, hosting configuration and OAuth credentials are
not reconstructed. Restore only archives from a trusted installation.

## Restore and release

Create a **different, empty, isolated database**. Keep it offline from application
traffic and point `SB_DATABASE_URL` at it using the migration login. Supply the
backup's encryption key. The tool refuses a wrong key, a source-name target,
an unconfirmed target name or a target containing tables/views/sequences.

```powershell
python -m backend.database_admin restore --file D:/private-backups/sendybuddy.sbbackup --confirm-database sendybuddy_recovery
```

`pg_restore` runs in one transaction with exit-on-error. Afterward the tool checks
the schema and record manifest, revokes restored login/OAuth sessions and removes
local email/AI history older than 30 days. Tasks, provider originals and minimal
operation guards remain. The app stays blocked until an explicit release. A crash
between restore and verification also leaves startup blocked because the control
row is absent. Re-running migrations cannot clear an existing or absent hold in
an already versioned restored database.

Before release, reconcile manual deletions made after the backup and Gmail/Calendar
effects newer than the snapshot. Restoring an older database can lose recent
duplicate-prevention records; never assume those external sends/bookings rolled
back with the database. Full manual-deletion tombstones remain SB-13 work.

```powershell
# Only after the operator completes that reconciliation:
python -m backend.database_admin release-recovery --confirm-database sendybuddy_recovery --confirmed-reconciled
python -m backend.database_admin grant-runtime --role sendybuddy_runtime
python -m backend.database_admin check
```

Then start the app with the runtime login, verify `/health/live` and `/health/ready`,
and perform account-isolation checks before traffic. Users must sign in again.
If verification fails, retain the target offline and restore into another empty
database; the tool does not overwrite an existing target or promote it automatically.

## Verification and remaining operations work

Run `python -m checks.run_postgres_container` locally with Docker, or run
`python -m checks.postgres_drill` against an explicitly supplied disposable
`SB_TEST_ADMIN_URL`. The latter creates/drops only its own randomly named databases.
CI invokes the same drill within the existing mandatory **Backend tests** job.
Its trust-authenticated service contains only synthetic data on the isolated runner;
that setting is never used for the application database. GitHub runs the drill
when the workflow is published.

The drill compares all application data before retention cleanup, tests wrong-key
and nonempty-target rejection, checks the restore hold, sequence allocation, runtime
DDL denial and restored app health. The measured restore time uses 51 synthetic
emails, 50 tasks and related operation/session history. It is not a production RTO.

Before hosting, the owner still needs to select acceptable data loss/downtime,
schedule backups, secure and recover the key, monitor backup failures, set backup
expiry, and repeat the drill at representative production volume. No running backup
schedule, off-machine storage or production recovery guarantee is claimed here.

References: [PostgreSQL 17 pg_dump](https://www.postgresql.org/docs/17/app-pgdump.html)
and [PostgreSQL pg_restore](https://www.postgresql.org/docs/current/app-pgrestore.html).
