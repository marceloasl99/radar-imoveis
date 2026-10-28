from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, utcnow


class ListingSnapshot(Base):
    __tablename__ = "listing_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    listing_id: Mapped[int] = mapped_column(ForeignKey("listings.id", ondelete="CASCADE"), index=True)
    collection_run_id: Mapped[int | None] = mapped_column(
        ForeignKey("collection_runs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)

    price: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rent_price: Mapped[int | None] = mapped_column(Integer, nullable=True)
    condo_fee: Mapped[int | None] = mapped_column(Integer, nullable=True)
    property_tax: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status_observed: Mapped[str] = mapped_column(String(50), default="active")
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    change_summary: Mapped[str | None] = mapped_column(Text, nullable=True)

    listing = relationship("Listing", back_populates="snapshots")
    collection_run = relationship("CollectionRun", back_populates="snapshots")
