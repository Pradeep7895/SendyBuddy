"""Append-only, ordered upgrades for SQLite and PostgreSQL."""
from sqlalchemy import text, inspect
from backend.app.database.account_migration import upgrade_ownership


def index_mailbox(connection):
    connection.execute(text(
        "CREATE INDEX IF NOT EXISTS ix_emails_account_folder_id "
        "ON emails (account_id, folder, id)"
    ))


def index_recovery_history(connection):
    for table in ('send_operations', 'ai_actions'):
        connection.execute(text(f'CREATE INDEX IF NOT EXISTS ix_{table}_account_history ON {table} (account_id, created_at, id)'))


def initialize_recovery_gate(connection):
    connection.execute(text('INSERT INTO recovery_state (id, pending_review) VALUES (1, false) ON CONFLICT (id) DO NOTHING'))


UPGRADES = (upgrade_ownership, index_mailbox, index_recovery_history, initialize_recovery_gate)


def verify_schema(connection, metadata, *, allow_recovery=False):
    versions = list(connection.execute(text('SELECT version FROM sendy_schema ORDER BY version')).scalars())
    if versions != list(range(1, len(UPGRADES) + 1)):
        raise RuntimeError('Incompatible schema version.')
    inspector = inspect(connection)
    for table in metadata.sorted_tables:
        if not inspector.has_table(table.name):
            raise RuntimeError('Required database table is missing.')
        actual = {c['name'] for c in inspector.get_columns(table.name)}
        if not set(table.columns.keys()).issubset(actual):
            raise RuntimeError('Required database column is missing.')
    required_unique = {'account_id', 'email_id'}
    unique_keys = inspector.get_unique_constraints('deleted_emails') + [
        index for index in inspector.get_indexes('deleted_emails') if index['unique']]
    if not any(set(item['column_names']) == required_unique for item in unique_keys):
        raise RuntimeError('Required account isolation constraint is missing.')
    gate = connection.execute(text('SELECT pending_review FROM recovery_state WHERE id=1')).first()
    if gate is None or (gate[0] and not allow_recovery):
        raise RuntimeError('Restored database requires operator reconciliation before startup.')


def migrate(engine, metadata):
    with engine.begin() as connection:
        if connection.dialect.name == "sqlite":
            connection.exec_driver_sql("BEGIN IMMEDIATE")
        elif connection.dialect.name == "postgresql":
            connection.execute(text("SELECT pg_advisory_xact_lock(203804091)"))
        connection.execute(text("CREATE TABLE IF NOT EXISTS sendy_schema (version INTEGER PRIMARY KEY)"))
        versions = list(connection.execute(text("SELECT version FROM sendy_schema ORDER BY version")).scalars())
        if versions != list(range(1, len(versions) + 1)) or len(versions) > len(UPGRADES):
            raise RuntimeError("Unsupported schema version.")
        metadata.create_all(bind=connection)
        for version, upgrade in enumerate(UPGRADES, 1):
            if version > len(versions):
                upgrade(connection)
                connection.execute(text("INSERT INTO sendy_schema (version) VALUES (:v)"), {"v": version})
