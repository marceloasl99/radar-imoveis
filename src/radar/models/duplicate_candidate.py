from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, utcnow


class DuplicateCandidate(Base):
    """Par de anúncios de fontes diferentes que provavelmente são o mesmo imóvel.

    Nunca funde registros automaticamente: apenas registra a evidência e a confiança.
    """

    __tablename__ = "duplicate_candidates"
    __table_args__ = (UniqueConstraint("listing_a_id", "listing_b_id", name="uq_dup_pair"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    listing_a_id: Mapped[int] = mapped_column(ForeignKey("listings.id", ondelete="CASCADE"), index=True)
    listing_b_id: Mapped[int] = mapped_column(ForeignKey("listings.id", ondelete="CASCADE"), index=True)
    score: Mapped[float] = mapped_column(Float, default=0.0)
    reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
