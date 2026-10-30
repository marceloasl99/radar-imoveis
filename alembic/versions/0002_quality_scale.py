"""Qualidade e escala: novas colunas, duplicatas entre fontes, índices, FTS5 e limpeza de dados.

Revision ID: 0002_quality_scale
Revises: 0001_baseline
"""
import sqlalchemy as sa

from alembic import op

revision = "0002_quality_scale"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def _has_column(bind, table: str, column: str) -> bool:
    insp = sa.inspect(bind)
    return column in {c["name"] for c in insp.get_columns(table)}


def _add(bind, table: str, column: sa.Column):
    if not _has_column(bind, table, column.name):
        op.add_column(table, column)


def upgrade() -> None:
    bind = op.get_bind()

    # --- listings: novas colunas -------------------------------------------------
    for col in [
        sa.Column("suites", sa.Integer(), nullable=True),
        sa.Column("neighborhood_raw", sa.String(200), nullable=True),
        sa.Column("street", sa.String(300), nullable=True),
        sa.Column("latitude", sa.Float(), nullable=True),
        sa.Column("longitude", sa.Float(), nullable=True),
        sa.Column("missed_runs", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("quality_flags", sa.Text(), nullable=True),
        sa.Column("quality_score", sa.Float(), nullable=False, server_default="0"),
        sa.Column("opportunity_score", sa.Float(), nullable=True),
        sa.Column("price_vs_median_pct", sa.Float(), nullable=True),
        sa.Column("seen_in_sources", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("enriched_at", sa.DateTime(timezone=True), nullable=True),
    ]:
        _add(bind, "listings", col)

    # --- sources: saúde e limites --------------------------------------------------
    for col in [
        sa.Column("max_pages", sa.Integer(), nullable=True),
        sa.Column("health", sa.String(20), nullable=False, server_default="unknown"),
        sa.Column("last_yield", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("consecutive_empty_runs", sa.Integer(), nullable=False, server_default="0"),
    ]:
        _add(bind, "sources", col)

    for col in [
        sa.Column("items_inactivated", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("items_enriched", sa.Integer(), nullable=False, server_default="0"),
    ]:
        _add(bind, "collection_runs", col)

    # --- duplicate_candidates -------------------------------------------------------
    if "duplicate_candidates" not in sa.inspect(bind).get_table_names():
        op.create_table(
            "duplicate_candidates",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("listing_a_id", sa.Integer(), sa.ForeignKey("listings.id", ondelete="CASCADE"), nullable=False),
            sa.Column("listing_b_id", sa.Integer(), sa.ForeignKey("listings.id", ondelete="CASCADE"), nullable=False),
            sa.Column("score", sa.Float(), nullable=False, server_default="0"),
            sa.Column("reason", sa.String(300), nullable=True),
            sa.Column("detected_at", sa.DateTime(timezone=True), nullable=True),
            sa.UniqueConstraint("listing_a_id", "listing_b_id", name="uq_dup_pair"),
        )
        op.create_index("ix_duplicate_candidates_listing_a_id", "duplicate_candidates", ["listing_a_id"])
        op.create_index("ix_duplicate_candidates_listing_b_id", "duplicate_candidates", ["listing_b_id"])

    # --- limpeza de dados legados -----------------------------------------------------
    # 1) Duplicatas por (fonte, código externo): mantém o registro de maior id (URL mais descritiva)
    #    e move os snapshots do descartado para o mantido.
    op.execute(sa.text("""
        CREATE TEMP TABLE dup_keep AS
        SELECT source_id, external_id, MAX(id) AS keep_id, MIN(id) AS drop_id
        FROM listings WHERE external_id IS NOT NULL
        GROUP BY source_id, external_id HAVING COUNT(*) > 1
    """))
    op.execute(sa.text("""
        UPDATE listings SET first_seen_at = (
            SELECT MIN(l2.first_seen_at) FROM listings l2
            WHERE l2.source_id = listings.source_id AND l2.external_id = listings.external_id)
        WHERE id IN (SELECT keep_id FROM dup_keep)
    """))
    op.execute(sa.text("""
        UPDATE listing_snapshots SET listing_id = (
            SELECT keep_id FROM dup_keep WHERE dup_keep.drop_id = listing_snapshots.listing_id)
        WHERE listing_id IN (SELECT drop_id FROM dup_keep)
    """))
    op.execute(sa.text("""
        DELETE FROM listings WHERE id IN (
            SELECT l.id FROM listings l JOIN dup_keep d
              ON d.source_id = l.source_id AND d.external_id = l.external_id
            WHERE l.id <> d.keep_id)
    """))
    op.execute(sa.text("DROP TABLE dup_keep"))

    # 2) Valores inventados pelos coletores antigos viram NULL
    op.execute(sa.text("UPDATE listings SET bathrooms = NULL WHERE bathrooms = 2"))
    op.execute(sa.text("UPDATE listings SET area_total_m2 = NULL WHERE area_total_m2 = area_useful_m2"))
    op.execute(sa.text("UPDATE listings SET published_at = NULL WHERE abs(julianday(published_at) - julianday(first_seen_at)) < 1.0"))
    # 3) Bairro que era rua: move para street e deixa o bairro para a normalização posterior
    op.execute(sa.text("""
        UPDATE listings SET street = neighborhood, neighborhood_raw = neighborhood, neighborhood = 'Desconhecido'
        WHERE street IS NULL AND (neighborhood LIKE 'Rua %' OR neighborhood LIKE 'Avenida %' OR neighborhood LIKE 'Alameda %'
               OR neighborhood LIKE 'Av. %' OR neighborhood LIKE 'R. %' OR neighborhood LIKE 'Praça %' OR neighborhood LIKE 'Travessa %')
    """))
    op.execute(sa.text("UPDATE listings SET neighborhood_raw = neighborhood WHERE neighborhood_raw IS NULL"))
    op.execute(sa.text("UPDATE listings SET neighborhood = 'Desconhecido' WHERE neighborhood = 'São Paulo'"))
    # 4) Execuções presas em RUNNING
    op.execute(sa.text("""
        UPDATE collection_runs SET status = 'FAILED', error_message = 'Execução interrompida sem conclusão'
        WHERE status = 'RUNNING' AND started_at < datetime('now', '-6 hours')
    """))

    # --- índices compostos ------------------------------------------------------------
    existing = {ix["name"] for ix in sa.inspect(bind).get_indexes("listings")}
    for name, cols in [
        ("ix_listings_source_external", ["source_id", "external_id"]),
        ("ix_listings_status_op_type", ["status", "operation", "property_type"]),
        ("ix_listings_status_neigh_price", ["status", "neighborhood", "price"]),
        ("ix_listings_status_score", ["status", "opportunity_score"]),
    ]:
        if name not in existing:
            op.create_index(name, "listings", cols)

    # --- FTS5 para busca livre (mantida por gatilhos) ----------------------------------
    from radar.db.fts import FTS_DDL

    for ddl in FTS_DDL:
        op.execute(sa.text(ddl))
    op.execute(sa.text("INSERT INTO listings_fts(listings_fts) VALUES ('rebuild')"))


def downgrade() -> None:
    op.execute(sa.text("DROP TRIGGER IF EXISTS listings_ai"))
    op.execute(sa.text("DROP TRIGGER IF EXISTS listings_ad"))
    op.execute(sa.text("DROP TRIGGER IF EXISTS listings_au"))
    op.execute(sa.text("DROP TABLE IF EXISTS listings_fts"))
    op.drop_table("duplicate_candidates")
