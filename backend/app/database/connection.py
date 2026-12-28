from sqlalchemy.engine import make_url


def driver_url(value):
    """Use the installed, locked psycopg2 driver instead of SQLAlchemy's default."""
    url = make_url(value)
    if url.drivername in {'postgres', 'postgresql'}:
        return url.set(drivername='postgresql+psycopg2')
    return url
