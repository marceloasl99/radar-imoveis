"""Tabela virtual FTS5 para busca livre, mantida por gatilhos. Idempotente."""

from sqlalchemy import text
from sqlalchemy.engine import Engine

FTS_DDL = [
    """CREATE VIRTUAL TABLE IF NOT EXISTS listings_fts USING fts5(
        title, address_public, neighborhood, street, external_id, description_excerpt,
        content='listings', content_rowid='id', tokenize='unicode61 remove_diacritics 2')""",
    """CREATE TRIGGER IF NOT EXISTS listings_ai AFTER INSERT ON listings BEGIN
      INSERT INTO listings_fts(rowid, title, address_public, neighborhood, street, external_id, description_excerpt)
      VALUES (new.id, new.title, new.address_public, new.neighborhood, new.street, new.external_id, new.description_excerpt);
    END""",
    """CREATE TRIGGER IF NOT EXISTS listings_ad AFTER DELETE ON listings BEGIN
      INSERT INTO listings_fts(listings_fts, rowid, title, address_public, neighborhood, street, external_id, description_excerpt)
      VALUES ('delete', old.id, old.title, old.address_public, old.neighborhood, old.street, old.external_id, old.description_excerpt);
    END""",
    """CREATE TRIGGER IF NOT EXISTS listings_au AFTER UPDATE ON listings BEGIN
      INSERT INTO listings_fts(listings_fts, rowid, title, address_public, neighborhood, street, external_id, description_excerpt)
      VALUES ('delete', old.id, old.title, old.address_public, old.neighborhood, old.street, old.external_id, old.description_excerpt);
      INSERT INTO listings_fts(rowid, title, address_public, neighborhood, street, external_id, description_excerpt)
      VALUES (new.id, new.title, new.address_public, new.neighborhood, new.street, new.external_id, new.description_excerpt);
    END""",
]


def ensure_fts(engine: Engine, rebuild: bool = False) -> None:
    with engine.begin() as conn:
        for ddl in FTS_DDL:
            conn.execute(text(ddl))
        if rebuild:
            conn.execute(text("INSERT INTO listings_fts(listings_fts) VALUES ('rebuild')"))
