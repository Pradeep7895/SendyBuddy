"""Disposable PostgreSQL migration/restore proof. SB_TEST_ADMIN_URL is required.

Creates randomly named databases, never reads application configuration, and only
drops databases it created. Output contains synthetic counts/timings, no URLs/keys.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import traceback
from time import time
from uuid import uuid4

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import create_engine, text, inspect
from sqlalchemy.engine import make_url
from backend.app.database.base import schema_metadata
from backend.app.database.connection import driver_url
from backend.app.database import migrations
from backend.database_admin import backup, restore, grant_runtime, release_recovery


def run():
    admin_url = driver_url(os.environ['SB_TEST_ADMIN_URL'])
    if admin_url.get_backend_name() != 'postgresql' or admin_url.database != 'postgres':
        raise ValueError('Use the disposable PostgreSQL admin database.')
    admin = create_engine(admin_url, isolation_level='AUTOCOMMIT', hide_parameters=True)
    created = []
    engines = []
    role = 'sb_runtime_' + uuid4().hex[:12]
    role_created = False
    prefix = 'sb_drill_' + uuid4().hex[:12]
    def database(suffix):
        name = prefix + '_' + suffix
        with admin.connect() as connection:
            connection.execute(text(f'CREATE DATABASE "{name}"'))
        created.append(name)
        url = admin_url.set(database=name)
        engine = create_engine(url, hide_parameters=True)
        engines.append(engine)
        return url, engine
    metadata = schema_metadata()
    evidence = {}
    try:
        with admin.connect() as connection:
            evidence['postgres_version'] = connection.execute(text('SHOW server_version')).scalar_one()
        source_url, source = database('source')
        migrations.migrate(source, metadata)
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(lambda _: migrations.migrate(source, metadata), range(2)))
        with source.connect() as connection:
            migrations.verify_schema(connection, metadata)
        evidence['fresh_and_concurrent_repeat_migrations'] = 'passed'

        _, legacy = database('legacy')
        metadata.create_all(legacy)
        with legacy.begin() as connection:
            for table in ('tasks','emails','deleted_emails'):
                connection.execute(text(f'ALTER TABLE {table} DROP COLUMN account_id CASCADE'))
            connection.execute(text('ALTER TABLE deleted_emails ADD CONSTRAINT legacy_email_unique UNIQUE (email_id)'))
            connection.execute(text("INSERT INTO tasks (title) VALUES ('legacy synthetic task')"))
            connection.execute(text("INSERT INTO emails (folder,sender,recipient,subject,body,status) VALUES ('sent','me','synthetic@example.com','Legacy','Synthetic','sent')"))
            connection.execute(text("INSERT INTO deleted_emails (email_id) VALUES ('legacy')"))
        migrations.migrate(legacy, metadata)
        migrations.migrate(legacy, metadata)
        with legacy.begin() as connection:
            migrations.verify_schema(connection, metadata)
            assert connection.execute(text('SELECT account_id FROM tasks')).scalar() is None
            connection.execute(text("INSERT INTO deleted_emails (account_id,email_id) VALUES ('a','same'),('b','same')"))
        evidence['legacy_upgrade_preserves_unowned_rows_and_account_isolation'] = 'passed'

        original = migrations.UPGRADES
        def fail(connection):
            connection.execute(text('CREATE TABLE incomplete_upgrade (id INTEGER)'))
            raise RuntimeError('Injected failure')
        migrations.UPGRADES = (*original, fail)
        try:
            try:
                migrations.migrate(source, metadata)
            except RuntimeError:
                pass
            else:
                raise AssertionError('Failure injection did not run')
        finally:
            migrations.UPGRADES = original
        with source.connect() as connection:
            assert not inspect(connection).has_table('incomplete_upgrade')
            migrations.verify_schema(connection, metadata)
        migrations.migrate(source, metadata)
        evidence['failed_upgrade_rollback_and_retry'] = 'passed'

        now = datetime.now(timezone.utc)
        with source.begin() as connection:
            for owner in ('synthetic-a', 'synthetic-b'):
                for number in range(25):
                    connection.execute(metadata.tables['emails'].insert().values(account_id=owner, recipient='synthetic@example.com', subject='Synthetic restore record', body=f'Synthetic body {number}', created_at=now))
                    connection.execute(metadata.tables['tasks'].insert().values(account_id=owner, title=f'Synthetic task {number}', created_at=now))
                operation = uuid4().hex * 2
                connection.execute(metadata.tables['send_operations'].insert().values(id=operation, account_id=owner, fingerprint='0'*64, status='unknown', created_at=int(time()), updated_at=int(time())))
                connection.execute(metadata.tables['send_content_guards'].insert().values(key=uuid4().hex*2, operation_id=operation))
                action = uuid4().hex
                connection.execute(metadata.tables['ai_actions'].insert().values(id=action, account_id=owner, session_id='synthetic', email_id='synthetic-mail', kind='task', payload={'title':'Synthetic'}, status='executed', created_at=int(time()), expires_at=int(time())+900))
                connection.execute(metadata.tables['action_effects'].insert().values(key=uuid4().hex*2, account_id=owner, action_id=action, kind='task', status='confirmed', result={'task_id':1}))
            connection.execute(metadata.tables['emails'].insert().values(account_id='synthetic-a',recipient='synthetic@example.com',subject='Expired',body='Synthetic',created_at=now-timedelta(days=31)))
            connection.execute(metadata.tables['auth_sessions'].insert().values(id='synthetic-session',google_subject='synthetic-a',email='synthetic@example.com',name='Synthetic',csrf_token=secrets.token_hex(32),created_at=int(time()),expires_at=int(time())+900))
        target_url, target = database('restore')
        wrong_url, wrong = database('wrong_key')
        with tempfile.TemporaryDirectory(prefix='sendybuddy-drill-') as directory:
            path = Path(directory)/'synthetic.sbbackup'
            key = Fernet.generate_key()
            evidence['backup'] = backup(source_url, path, key)
            assert b'Synthetic restore record' not in path.read_bytes()
            try:
                restore(wrong_url, path, Fernet.generate_key(), confirm_database=wrong_url.database)
            except InvalidToken:
                pass
            else:
                raise AssertionError('Wrong encryption key was accepted')
            assert not inspect(wrong).get_table_names()
            evidence['wrong_key_leaves_target_empty'] = 'passed'
            evidence['restore'] = restore(target_url, path, key, confirm_database=target_url.database)
            try:
                restore(target_url, path, key, confirm_database=target_url.database)
            except ValueError:
                pass
            else:
                raise AssertionError('Nonempty restore target was accepted')
            evidence['nonempty_target_refused'] = 'passed'
            with target.connect() as connection:
                assert connection.execute(text('SELECT count(*) FROM emails')).scalar_one() == 50
                assert connection.execute(text('SELECT count(*) FROM auth_sessions')).scalar_one() == 0
                assert connection.execute(text('SELECT count(*) FROM send_operations')).scalar_one() == 2
            evidence['retention_and_session_revocation'] = 'passed'
            with target.connect() as connection:
                try:
                    migrations.verify_schema(connection, metadata)
                except RuntimeError:
                    pass
                else:
                    raise AssertionError('Restored data was ready without operator review')
            # Synthetic records have already been compared in this isolated drill.
            with target.begin() as connection:
                release_recovery(connection, confirmed_reconciled=True)
            evidence['restore_hold_and_explicit_release'] = 'passed'

            runtime_password = secrets.token_urlsafe(32)
            with admin.connect() as connection:
                connection.execute(text(f'CREATE ROLE "{role}" LOGIN PASSWORD :secret NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT'), {'secret':runtime_password})
            role_created = True
            with target.begin() as connection:
                grant_runtime(connection, role)
            runtime_url = target_url.set(username=role, password=runtime_password)
            runtime = create_engine(runtime_url, hide_parameters=True)
            engines.append(runtime)
            with runtime.begin() as connection:
                migrations.verify_schema(connection, metadata)
                task_id = connection.execute(metadata.tables['tasks'].insert().values(account_id='synthetic-a',title='Runtime role write').returning(metadata.tables['tasks'].c.id)).scalar_one()
                assert task_id > 50
            for statement in ('CREATE TABLE forbidden (id INTEGER)', 'ALTER TABLE tasks ADD COLUMN forbidden INTEGER', 'DELETE FROM sendy_schema', 'UPDATE recovery_state SET pending_review=false'):
                with runtime.connect() as connection:
                    try:
                        connection.execute(text(statement))
                    except Exception:
                        connection.rollback()
                    else:
                        raise AssertionError('Runtime role allowed schema administration')
            env = dict(os.environ)
            env.update(DATABASE_URL=runtime_url.render_as_string(hide_password=False), DATABASE_AUTO_MIGRATE='false',
                       APP_ENV='development', PYTHON_DOTENV_DISABLED='1', SENDYBUDDY_HOME=directory,
                       CREDENTIALS_FILE=str(Path(directory)/'absent.json'), APP_ORIGIN='http://localhost:5173',
                       EXTERNAL_AI_ENABLED='false', GENERATIVE_ENGINE_API_KEY='', LANGCHAIN_API_KEY='')
            code = "from fastapi.testclient import TestClient; from backend.app.main import app; " + \
                   "client=TestClient(app); assert client.get('/health/live').status_code==200; assert client.get('/health/ready').status_code==200; assert client.get('/api/tasks').status_code==401"
            subprocess.run([sys.executable, '-c', code], env=env, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
            evidence['restored_app_health_and_restricted_runtime_role'] = 'passed'
        return evidence
    finally:
        for engine in engines:
            engine.dispose()
        with admin.connect() as connection:
            for name in reversed(created):
                connection.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
            if role_created:
                connection.execute(text(f'DROP ROLE "{role}"'))
        admin.dispose()


if __name__ == '__main__':
    try:
        evidence = run()
        print(json.dumps(evidence, indent=2))
        output = os.environ.get('SB_DRILL_REPORT')
        if output:
            Path(output).write_text(json.dumps(evidence, indent=2), encoding='utf-8')
    except Exception as exc:
        # Never expose SQLAlchemy connection URLs, SQL parameters or backup keys.
        print('PostgreSQL drill failed (' + type(exc).__name__ + ').', file=sys.stderr)
        for frame in traceback.extract_tb(exc.__traceback__):
            if Path(frame.filename).name in ('postgres_drill.py', 'database_admin.py', 'migrations.py'):
                print(f'{Path(frame.filename).name}:{frame.lineno} in {frame.name}', file=sys.stderr)
        sys.exit(1)
