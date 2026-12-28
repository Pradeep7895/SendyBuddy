import pytest
from sqlalchemy import create_engine, text, inspect
from backend.app.database import migrations
from backend.app.database.base import schema_metadata


def test_admin_import_never_initializes_application_database():
    import subprocess
    import sys
    code = "import sys; import backend.database_admin; from backend.app.database.base import schema_metadata; schema_metadata(); assert 'backend.app.core.config' not in sys.modules; assert 'backend.app.database.session' not in sys.modules"
    subprocess.run([sys.executable, '-c', code], check=True, capture_output=True)


def test_postgres_url_uses_the_locked_driver():
    from backend.app.database.connection import driver_url
    engine = create_engine(driver_url('postgresql://localhost/postgres'))
    assert engine.dialect.driver == 'psycopg2'
    engine.dispose()


def test_failed_migration_rolls_back_and_can_retry(tmp_path, monkeypatch):
    engine = create_engine('sqlite:///' + (tmp_path/'retry.db').as_posix())
    original = migrations.UPGRADES
    def failing(connection):
        connection.execute(text('CREATE TABLE incomplete_upgrade (id INTEGER)'))
        raise RuntimeError('Injected upgrade failure')
    try:
        migrations.migrate(engine, schema_metadata())
        with monkeypatch.context() as patch:
            patch.setattr(migrations, 'UPGRADES', (*original, failing))
            with pytest.raises(RuntimeError):
                migrations.migrate(engine, schema_metadata())
        with engine.connect() as connection:
            assert not inspect(connection).has_table('incomplete_upgrade')
            migrations.verify_schema(connection, schema_metadata())
        migrations.migrate(engine, schema_metadata())
    finally:
        engine.dispose()


def test_validation_detects_missing_tables_without_repair(tmp_path):
    engine = create_engine('sqlite:///' + (tmp_path/'missing.db').as_posix())
    try:
        migrations.migrate(engine, schema_metadata())
        with engine.begin() as connection:
            connection.execute(text('DROP TABLE send_operations'))
        with engine.connect() as connection, pytest.raises(RuntimeError, match='table'):
            migrations.verify_schema(connection, schema_metadata())
        assert not inspect(engine).has_table('send_operations')
    finally:
        engine.dispose()


def test_production_runtime_cannot_auto_migrate(monkeypatch):
    from backend.app.database.session import DatabaseManager
    from backend.app.core.config import settings
    monkeypatch.setattr(settings, 'APP_ENV', 'production')
    monkeypatch.setattr(settings, 'DATABASE_AUTO_MIGRATE', True)
    with pytest.raises(ConnectionError):
        DatabaseManager('sqlite:///:memory:')


@pytest.mark.parametrize('present', [True, False])
def test_restore_hold_blocks_startup_even_if_interrupted_before_gate_insert(tmp_path, present):
    from backend.database_admin import release_recovery
    engine = create_engine('sqlite:///' + (tmp_path/'held.db').as_posix())
    try:
        migrations.migrate(engine, schema_metadata())
        with engine.begin() as connection:
            connection.execute(text('UPDATE recovery_state SET pending_review=true' if present else 'DELETE FROM recovery_state'))
        # Re-running migrations must never silently clear a restore hold.
        migrations.migrate(engine, schema_metadata())
        with engine.connect() as connection, pytest.raises(RuntimeError, match='reconciliation'):
            migrations.verify_schema(connection, schema_metadata())
        with engine.begin() as connection, pytest.raises(ValueError):
            release_recovery(connection, confirmed_reconciled=False)
        if present:
            with engine.begin() as connection:
                release_recovery(connection, confirmed_reconciled=True)
                migrations.verify_schema(connection, schema_metadata())
    finally:
        engine.dispose()
