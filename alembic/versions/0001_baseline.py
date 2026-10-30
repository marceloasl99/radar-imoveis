"""Esquema inicial (v1.0): sources, search_profiles, collection_runs, listings, listing_snapshots.

Revision ID: 0001_baseline
Revises:
"""
from alembic import op
from radar.models import Base

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None

BASE_TABLES = ["sources", "search_profiles", "collection_runs", "listings", "listing_snapshots"]


def upgrade() -> None:
    bind = op.get_bind()
    tables = [t for t in Base.metadata.sorted_tables if t.name in BASE_TABLES]
    Base.metadata.create_all(bind=bind, tables=tables, checkfirst=True)


def downgrade() -> None:
    for name in reversed(BASE_TABLES):
        op.drop_table(name)
