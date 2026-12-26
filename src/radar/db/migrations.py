"""Aplicação de migrações Alembic de forma programática (`radar db upgrade`)."""

from pathlib import Path

from alembic.config import Config
from sqlalchemy import inspect

from alembic import command

from .engine import get_engine

ROOT = Path(__file__).resolve().parents[3]


def _config(db_path=None) -> Config:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    engine = get_engine(db_path)
    url = f"sqlite:///{engine.url.database}".replace(chr(92), "/").replace("%", "%%")
    engine.dispose()
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


def upgrade(db_path=None) -> str:
    """Aplica migrações. Bancos criados antes do Alembic são carimbados na baseline primeiro."""
    engine = get_engine(db_path)
    insp = inspect(engine)
    tables = set(insp.get_table_names())
    cfg = _config(db_path)
    if "alembic_version" not in tables and "listings" in tables:
        command.stamp(cfg, "0001_baseline")
    command.upgrade(cfg, "head")
    return "head"
