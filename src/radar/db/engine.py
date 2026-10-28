from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from ..models.base import Base
from ..settings import settings


@event.listens_for(Engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA synchronous=NORMAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def get_engine(db_path: Path | None = None):
    path = db_path or settings.db_path
    path.parent.mkdir(parents=True, exist_ok=True)
    db_url = f"sqlite:///{path.resolve()}"
    return create_engine(
        db_url,
        connect_args={"check_same_thread": False, "timeout": 30.0},
        echo=False,
    )


_engine = None
_sessionmaker = None


def init_db(db_path: Path | None = None):
    global _engine, _sessionmaker
    _engine = get_engine(db_path)
    _sessionmaker = sessionmaker(bind=_engine, expire_on_commit=False)
    Base.metadata.create_all(bind=_engine)
    return _engine


def get_session(db_path: Path | None = None) -> Session:
    global _sessionmaker
    if _sessionmaker is None:
        init_db(db_path)
    return _sessionmaker()
