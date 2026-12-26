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
    cursor.execute("PRAGMA busy_timeout=30000")
    cursor.execute("PRAGMA cache_size=-65536")  # 64 MB
    cursor.close()
    try:  # função SQL usada pelo filtro de região (mapa)
        from ..domain.geo_regions import listing_in_region

        dbapi_connection.create_function(
            "in_region", 6,
            lambda lat, lon, nb, lid, gj, approx: 1 if listing_in_region(lat, lon, nb, lid or 0, gj, bool(approx)) else 0,
            deterministic=True,
        )
    except Exception:  # pragma: no cover
        pass


def get_engine(db_path: Path | None = None):
    path = db_path or settings.db_path
    path.parent.mkdir(parents=True, exist_ok=True)
    return create_engine(
        f"sqlite:///{path.resolve()}",
        connect_args={"check_same_thread": False, "timeout": 30.0},
        echo=False,
    )


_engine = None
_sessionmaker = None


def init_db(db_path: Path | None = None):
    """Cria o esquema completo em bancos novos (testes/dev). Em produção use `radar db upgrade`."""
    global _engine, _sessionmaker
    _engine = get_engine(db_path)
    _sessionmaker = sessionmaker(bind=_engine, expire_on_commit=False)
    Base.metadata.create_all(bind=_engine)
    from .fts import ensure_fts

    ensure_fts(_engine)
    return _engine


def get_session(db_path: Path | None = None) -> Session:
    global _sessionmaker
    if _sessionmaker is None:
        init_db(db_path)
    return _sessionmaker()


def reset_engine():
    global _engine, _sessionmaker
    _engine = None
    _sessionmaker = None
