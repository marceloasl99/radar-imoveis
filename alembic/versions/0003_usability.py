"""Usabilidade: marcações, regiões, buscas salvas, notificações e índice geográfico.

Revision ID: 0003_usability
Revises: 0002_quality_scale
"""
import sqlalchemy as sa

from alembic import op
from radar.models import Base

revision = "0003_usability"
down_revision = "0002_quality_scale"
branch_labels = None
depends_on = None

NEW_TABLES = ["listing_marks", "regions", "saved_searches", "notifications"]


def upgrade() -> None:
    bind = op.get_bind()
    tables = [t for t in Base.metadata.sorted_tables if t.name in NEW_TABLES]
    Base.metadata.create_all(bind=bind, tables=tables, checkfirst=True)
    existing = {i["name"] for i in sa.inspect(bind).get_indexes("listings")}
    if "ix_listings_latlon" not in existing:
        op.create_index("ix_listings_latlon", "listings", ["latitude", "longitude"])


def downgrade() -> None:
    op.drop_index("ix_listings_latlon", table_name="listings")
    for name in reversed(NEW_TABLES):
        op.drop_table(name)
