"""Append-only, ordered upgrades for SQLite and PostgreSQL."""
from sqlalchemy import text
from backend.app.database.account_migration import upgrade_ownership


def index_mailbox(connection):
    connection.execute(text(
        "CREATE INDEX IF NOT EXISTS ix_emails_account_folder_id "
        "ON emails (account_id, folder, id)"
    ))


UPGRADES = (upgrade_ownership, index_mailbox)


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
