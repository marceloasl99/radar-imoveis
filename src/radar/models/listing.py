from datetime import datetime

from sqlalchemy import (
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, utcnow


class Listing(Base):
    __tablename__ = "listings"
    __table_args__ = (
        UniqueConstraint("source_id", "canonical_url", name="uq_source_canonical_url"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"), index=True)
    external_id: Mapped[str | None] = mapped_column(String(200), nullable=True, index=True)
    canonical_url: Mapped[str] = mapped_column(Text, index=True)
    title: Mapped[str] = mapped_column(String(500))
    description_excerpt: Mapped[str | None] = mapped_column(Text, nullable=True)

    operation: Mapped[str] = mapped_column(String(50), default="sale", index=True)  # sale, rent
    property_type: Mapped[str] = mapped_column(String(100), default="apartamento", index=True)

    # Valores em centavos de BRL (ex: R$ 500.000,00 -> 50000000)
    price: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    rent_price: Mapped[int | None] = mapped_column(Integer, nullable=True)
    condo_fee: Mapped[int | None] = mapped_column(Integer, nullable=True)
    property_tax: Mapped[int | None] = mapped_column(Integer, nullable=True)
    price_per_m2: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)

    # Áreas e características (NULL quando não informado)
    area_useful_m2: Mapped[float | None] = mapped_column(Float, nullable=True, index=True)
    area_total_m2: Mapped[float | None] = mapped_column(Float, nullable=True)
    bedrooms: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    bathrooms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    parking_spaces: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)

    # Localização
    state: Mapped[str] = mapped_column(String(50), default="SP", index=True)
    city: Mapped[str] = mapped_column(String(100), default="São Paulo", index=True)
    neighborhood: Mapped[str] = mapped_column(String(200), default="Desconhecido", index=True)
    address_public: Mapped[str | None] = mapped_column(String(500), nullable=True)

    # Status e integridade
    status: Mapped[str] = mapped_column(String(50), default="active", index=True)  # active, possibly_inactive, inactive
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    data_completeness: Mapped[float] = mapped_column(Float, default=0.0)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    source = relationship("Source", back_populates="listings")
    snapshots = relationship("ListingSnapshot", back_populates="listing", cascade="all, delete-orphan")
