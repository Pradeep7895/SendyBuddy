"""Explicit schema administration and authenticated encrypted PostgreSQL backups.

No application imports, .env loading, Google access, or credential output.
"""
import argparse
import base64
from datetime import datetime, timezone, timedelta
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import time

from cryptography.fernet import Fernet
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.engine import make_url
from backend.app.database.base import schema_metadata
from backend.app.database.connection import driver_url
from backend.app.database.migrations import migrate, verify_schema

MAX_DUMP_BYTES = 128 * 1024 * 1024
MAX_BACKUP_BYTES = 256 * 1024 * 1024


def engine_for(url):
    return create_engine(driver_url(url), pool_pre_ping=True, hide_parameters=True)


def grant_runtime(connection, role):
    """Run as schema owner, for an existing non-owner login in a dedicated database."""
    info = connection.execute(text('SELECT rolsuper, rolcreatedb, rolcreaterole FROM pg_roles WHERE rolname=:role'), {'role': role}).first()
    if info is None or any(info):
        raise ValueError('Runtime role must exist without administrative privileges.')
    memberships = connection.execute(text("SELECT 1 FROM pg_roles WHERE (rolsuper OR rolcreatedb OR rolcreaterole) AND pg_has_role(:role, oid, 'MEMBER') LIMIT 1"), {'role': role}).first()
    if memberships:
        raise ValueError('Runtime role must not be a member of an administrative role.')
    owners = connection.execute(text("SELECT 1 FROM pg_class c WHERE c.relnamespace='public'::regnamespace AND pg_has_role(:role, c.relowner, 'MEMBER') LIMIT 1"), {'role': role}).first()
    database_owner = connection.execute(text('SELECT 1 FROM pg_database d JOIN pg_roles r ON d.datdba=r.oid WHERE d.datname=current_database() AND r.rolname=:role'), {'role':role}).first()
    if owners or database_owner:
        raise ValueError('Runtime role must not own the database or its tables.')
    inherited_owner = connection.execute(text("SELECT 1 FROM pg_database WHERE datname=current_database() AND pg_has_role(:role, datdba, 'MEMBER')"), {'role':role}).first()
    if inherited_owner:
        raise ValueError('Runtime role must not inherit database ownership.')
    quoted = connection.dialect.identifier_preparer.quote(role)
    connection.execute(text('REVOKE CREATE ON SCHEMA public FROM PUBLIC'))
    connection.execute(text(f'REVOKE CREATE ON SCHEMA public FROM {quoted}'))
    connection.execute(text(f'GRANT USAGE ON SCHEMA public TO {quoted}'))
    connection.execute(text(f'GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {quoted}'))
    connection.execute(text(f'GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {quoted}'))
    connection.execute(text(f'REVOKE INSERT, UPDATE, DELETE ON sendy_schema FROM {quoted}'))
    connection.execute(text(f'REVOKE INSERT, UPDATE, DELETE ON recovery_state FROM {quoted}'))
    if connection.execute(text("SELECT has_schema_privilege(:role, 'public', 'CREATE')"), {'role': role}).scalar_one():
        raise ValueError('Runtime role inherits schema creation privileges; remove that grant first.')


def release_recovery(connection, *, confirmed_reconciled):
    if confirmed_reconciled is not True:
        raise ValueError('Operator reconciliation confirmation is required.')
    verify_schema(connection, schema_metadata(), allow_recovery=True)
    connection.execute(text('UPDATE recovery_state SET pending_review=false WHERE id=1'))


def snapshot_manifest(connection):
    manifest = {}
    for table in schema_metadata().sorted_tables:
        if table.name == 'recovery_state':
            continue  # Restore hold is recreated, never copied from a backup.
        digest = hashlib.sha256()
        accounts = {}
        count = 0
        for row in connection.execute(select(table).order_by(*table.primary_key.columns)).mappings():
            canonical = json.dumps(dict(row), sort_keys=True, default=str, separators=(',', ':')).encode()
            digest.update(len(canonical).to_bytes(8, 'big'))
            digest.update(canonical)
            account = str(row.get('account_id', '(unscoped)'))
            accounts[account] = accounts.get(account, 0) + 1
            count += 1
        manifest[table.name] = {'rows': count, 'accounts': accounts, 'sha256': digest.hexdigest()}
    return manifest


def pg_tool(url, program, args, input_bytes=None):
    parsed = make_url(url)
    if parsed.get_backend_name() != 'postgresql':
        raise ValueError('Backup and restore require PostgreSQL.')
    env = {key: value for key, value in os.environ.items() if not key.startswith('PG')}
    env.update(PGHOST=parsed.host or 'localhost', PGPORT=str(parsed.port or 5432),
               PGDATABASE=parsed.database or '', PGUSER=parsed.username or '',
               PGPASSWORD=parsed.password or '', PGCONNECT_TIMEOUT='10')
    # Preserve the same TLS policy as SQLAlchemy; reject unsupported URL options.
    allowed = {'sslmode': 'PGSSLMODE', 'sslrootcert': 'PGSSLROOTCERT',
               'sslcert': 'PGSSLCERT', 'sslkey': 'PGSSLKEY'}
    for key, value in parsed.query.items():
        if key not in allowed or not isinstance(value, str):
            raise ValueError('Unsupported PostgreSQL connection option.')
        env[allowed[key]] = value
    prefix = []
    container = os.environ.get('SB_TEST_PG_CONTAINER')
    if container:
        valid = re.fullmatch(r'sendybuddy-recovery-[a-z0-9]+', container) or (
            os.environ.get('CI') == 'true' and re.fullmatch(r'[a-f0-9]{64}', container))
        if not valid or parsed.host != '127.0.0.1':
            raise ValueError('Invalid disposable database container.')
        env['PGHOST'], env['PGPORT'] = '127.0.0.1', '5432'
        prefix = ['docker', 'exec', '-i']
        for key in ('PGHOST', 'PGPORT', 'PGDATABASE', 'PGUSER', 'PGPASSWORD', 'PGCONNECT_TIMEOUT'):
            prefix += ['-e', key]
        prefix += [container]
    command = [*prefix, program, *args]
    # Never include credentials in argv, stderr, logs or exceptions.
    if input_bytes is not None:
        result = subprocess.run(command, input=input_bytes, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, env=env, timeout=300)
        if result.returncode:
            raise RuntimeError('PostgreSQL restore failed; keep the target offline.')
        return b''
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env) as proc:
        timer = threading.Timer(300, proc.kill)
        timer.start()
        try:
            data = proc.stdout.read(MAX_DUMP_BYTES + 1)
            if len(data) > MAX_DUMP_BYTES:
                proc.kill()
                raise RuntimeError('Backup exceeds the supported 128 MiB dump limit.')
            if proc.wait() != 0:
                raise RuntimeError('PostgreSQL backup failed.')
            return data
        finally:
            timer.cancel()


def backup(url, destination, key):
    destination = Path(destination)
    if destination.suffix != '.sbbackup':
        raise ValueError('Use the ignored .sbbackup extension.')
    cipher = Fernet(key)
    engine = engine_for(url)
    try:
        with engine.connect().execution_options(isolation_level='REPEATABLE READ') as connection:
            with connection.begin():
                connection.execute(text('SET TRANSACTION READ ONLY'))
                verify_schema(connection, schema_metadata())
                snapshot = connection.execute(text('SELECT pg_export_snapshot()')).scalar_one()
                # Table pattern includes application tables/sequences but not a
                # CREATE SCHEMA public command that conflicts with an empty DB.
                dump = pg_tool(url, 'pg_dump', ['--format=custom', '--no-owner', '--no-acl', '--table=public.*',
                                               '--exclude-table-data=public.recovery_state', '--snapshot=' + snapshot])
                package = {'format': 1, 'database': make_url(url).database,
                           'created_at': datetime.now(timezone.utc).isoformat(),
                           'manifest': snapshot_manifest(connection), 'dump': base64.b64encode(dump).decode()}
        encrypted = cipher.encrypt(json.dumps(package).encode())
        if len(encrypted) > MAX_BACKUP_BYTES:
            raise RuntimeError('Encrypted backup exceeds the supported size limit.')
        # Exclusive creation refuses overwrites. Ciphertext is the only disk output.
        fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(fd, 'wb') as handle:
                handle.write(encrypted)
                handle.flush()
                os.fsync(handle.fileno())
        except Exception:
            destination.unlink(missing_ok=True)
            raise
        return {'status': 'encrypted', 'tables': len(package['manifest']), 'bytes': len(encrypted)}
    finally:
        engine.dispose()


def restore(url, source, key, *, confirm_database):
    started = time.monotonic()
    parsed = make_url(url)
    if parsed.get_backend_name() != 'postgresql' or parsed.database != confirm_database:
        raise ValueError('Explicit target database confirmation is required.')
    with Path(source).open('rb') as handle:
        encrypted = handle.read(MAX_BACKUP_BYTES + 1)
    if len(encrypted) > MAX_BACKUP_BYTES:
        raise ValueError('Backup exceeds the supported size limit.')
    package = json.loads(Fernet(key).decrypt(encrypted))
    if package.get('format') != 1 or package['database'] == parsed.database:
        raise ValueError('Restore requires a different, empty database.')
    dump = base64.b64decode(package['dump'], validate=True)
    if len(dump) > MAX_DUMP_BYTES:
        raise ValueError('Dump exceeds the supported size limit.')
    engine = engine_for(url)
    try:
        with engine.connect() as connection:
            inspector = inspect(connection)
            if inspector.get_table_names() or inspector.get_view_names() or inspector.get_sequence_names():
                raise ValueError('Restore target must be empty; no existing objects will be overwritten.')
        pg_tool(url, 'pg_restore', ['--dbname=' + parsed.database, '--single-transaction',
                                 '--exit-on-error', '--no-owner', '--no-acl'], input_bytes=dump)
        with engine.begin() as connection:
            # An absent gate also blocks startup, including a process crash
            # between pg_restore committing and this transaction starting.
            connection.execute(text('INSERT INTO recovery_state (id,pending_review) VALUES (1,true)'))
            verify_schema(connection, schema_metadata(), allow_recovery=True)
            if snapshot_manifest(connection) != package['manifest']:
                raise RuntimeError('Restored records do not match the backup; keep target offline.')
            # Restored login sessions must never become valid again.
            connection.execute(text('DELETE FROM auth_sessions'))
            connection.execute(text('DELETE FROM oauth_attempts'))
            cutoff = datetime.now(timezone.utc) - timedelta(days=30)
            connection.execute(text('DELETE FROM emails WHERE created_at < :cutoff'), {'cutoff': cutoff})
            connection.execute(text('DELETE FROM ai_actions WHERE created_at < :cutoff'), {'cutoff': int(cutoff.timestamp())})
            connection.execute(text('UPDATE recovery_state SET pending_review=true WHERE id=1'))
        return {'status': 'verified_offline', 'tables_verified': len(package['manifest']),
                'elapsed_seconds': round(time.monotonic() - started, 3),
                'privacy_review_required': True}
    finally:
        engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=['migrate', 'check', 'backup', 'restore', 'grant-runtime', 'release-recovery'])
    parser.add_argument('--file')
    parser.add_argument('--confirm-database')
    parser.add_argument('--role')
    parser.add_argument('--confirmed-reconciled', action='store_true')
    args = parser.parse_args()
    try:
        url = os.environ['SB_DATABASE_URL']
        if args.operation in ('backup', 'restore'):
            if not args.file:
                raise ValueError('A file is required.')
            key = os.environ['SB_BACKUP_KEY'].encode()
            result = backup(url, args.file, key) if args.operation == 'backup' else restore(
                url, args.file, key, confirm_database=args.confirm_database)
        else:
            engine = engine_for(url)
            try:
                if args.operation == 'migrate':
                    migrate(engine, schema_metadata())
                if args.operation == 'grant-runtime':
                    if not args.role:
                        raise ValueError('An existing runtime role is required.')
                    with engine.begin() as connection:
                        grant_runtime(connection, args.role)
                if args.operation == 'release-recovery':
                    if make_url(url).database != args.confirm_database:
                        raise ValueError('Explicit database confirmation is required.')
                    with engine.begin() as connection:
                        release_recovery(connection, confirmed_reconciled=args.confirmed_reconciled)
                with engine.connect() as connection:
                    verify_schema(connection, schema_metadata())
                result = {'status': 'schema_verified'}
            finally:
                engine.dispose()
        print(json.dumps(result))
    except Exception:
        parser.exit(1, 'Database administration failed. Check target, permissions, schema and backup key. No credentials are printed.\n')


if __name__ == '__main__':
    main()
