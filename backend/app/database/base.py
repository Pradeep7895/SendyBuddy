from sqlalchemy.orm import declarative_base

Base = declarative_base()


def schema_metadata():
    # Importing schema definitions must not connect to the application's database.
    from backend.app.models import task, email, session, ai_action  # noqa: F401
    return Base.metadata
