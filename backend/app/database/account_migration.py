from sqlalchemy import inspect, text


def migrate_account_ownership(engine):
    """Add account ownership to existing installations without assigning unknown rows."""
    with engine.begin() as connection:
        if connection.dialect.name == "sqlite":
            # SQLite's legacy transaction mode otherwise autocommits schema changes.
            connection.exec_driver_sql("BEGIN IMMEDIATE")

        for table in ("tasks", "emails", "deleted_emails"):
            columns = {column["name"] for column in inspect(connection).get_columns(table)}
            if "account_id" not in columns:
                connection.execute(text(f"ALTER TABLE {table} ADD COLUMN account_id VARCHAR(255)"))

        constraints = inspect(connection).get_unique_constraints("deleted_emails")
        legacy_constraints = [c for c in constraints if c["column_names"] == ["email_id"]]
        sqlite_legacy_constraint = False
        if connection.dialect.name == "sqlite":
            # SQLite reflection can omit unnamed inline constraints. Inspect its actual
            # auto-index metadata as well, so a global unique key cannot survive.
            for index in connection.execute(text("SELECT name FROM pragma_index_list('deleted_emails') WHERE origin = 'u'")):
                columns = connection.execute(
                    text("SELECT name FROM pragma_index_info(:index_name) ORDER BY seqno"),
                    {"index_name": index[0]},
                ).scalars().all()
                if columns == ["email_id"]:
                    sqlite_legacy_constraint = True
        if connection.dialect.name == "sqlite" and (legacy_constraints or sqlite_legacy_constraint):
            # SQLite cannot drop a table-level UNIQUE constraint in place.
            connection.execute(text("""
                CREATE TABLE deleted_emails_account_migration (
                    id INTEGER PRIMARY KEY, account_id VARCHAR(255),
                    email_id VARCHAR(120) NOT NULL, created_at DATETIME,
                    UNIQUE (account_id, email_id)
                )
            """))
            connection.execute(text("""
                INSERT INTO deleted_emails_account_migration (id, account_id, email_id, created_at)
                SELECT id, account_id, email_id, created_at FROM deleted_emails
            """))
            connection.execute(text("DROP TABLE deleted_emails"))
            connection.execute(text("ALTER TABLE deleted_emails_account_migration RENAME TO deleted_emails"))
        else:
            quote = connection.dialect.identifier_preparer.quote
            for constraint in legacy_constraints:
                connection.execute(text(f"ALTER TABLE deleted_emails DROP CONSTRAINT {quote(constraint['name'])}"))
            for index in inspect(connection).get_indexes("deleted_emails"):
                if index["unique"] and index["column_names"] == ["email_id"]:
                    connection.execute(text(f"DROP INDEX {quote(index['name'])}"))

        for table in ("tasks", "emails", "deleted_emails"):
            connection.execute(text(f"CREATE INDEX IF NOT EXISTS ix_{table}_account_id ON {table} (account_id)"))
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_deleted_emails_email_id ON deleted_emails (email_id)"))
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_deleted_emails_created_at ON deleted_emails (created_at)"))
        inspector = inspect(connection)
        uniques = inspector.get_unique_constraints("deleted_emails") + [
            i for i in inspector.get_indexes("deleted_emails") if i["unique"]
        ]
        if not any(u["column_names"] == ["account_id", "email_id"] for u in uniques):
            connection.execute(text("""
                CREATE UNIQUE INDEX uq_deleted_emails_account_email
                ON deleted_emails (account_id, email_id)
            """))
