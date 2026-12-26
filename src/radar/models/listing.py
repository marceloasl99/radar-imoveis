from datetime import datetime

from sqlalchemy import (
    DateTime,
    Float,
    ForeignKey,
    Index,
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
        Index("ix_listings_source_external", "source_id", "external_id"),
        Index("ix_listings_status_op_type", "status", "operation", "property_type"),
        Index("ix_listings_status_neigh_price", "status", "neighborhood", "price"),
        Index("ix_listings_status_score", "status", "opportunity_score"),
        Index("ix_listings_latlon", "latitude", "longitude"),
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
    suites: Mapped[int | None] = mapped_column(Integer, nullable=True)
    bathrooms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    parking_spaces: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)

    # Localização
    state: Mapped[str] = mapped_column(String(50), default="SP", index=True)
    city: Mapped[str] = mapped_column(String(100), default="São Paulo", index=True)
    neighborhood: Mapped[str] = mapped_column(String(200), default="Desconhecido", index=True)
    neighborhood_raw: Mapped[str | None] = mapped_column(String(200), nullable=True)
    street: Mapped[str | None] = mapped_column(String(300), nullable=True)
    address_public: Mapped[str | None] = mapped_column(String(500), nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Status, ciclo de vida e qualidade
    status: Mapped[str] = mapped_column(String(50), default="active", index=True)  # active, possibly_inactive, inactive
    missed_runs: Mapped[int] = mapped_column(Integer, default=0)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    data_completeness: Mapped[float] = mapped_column(Float, default=0.0)
    quality_flags: Mapped[str | None] = mapped_column(Text, nullable=True)  # lista JSON de alertas
    quality_score: Mapped[float] = mapped_column(Float, default=0.0)  # 0..1
    opportunity_score: Mapped[float | None] = mapped_column(Float, nullable=True)  # 0..100
    price_vs_median_pct: Mapped[float | None] = mapped_column(Float, nullable=True)  # % vs mediana do bairro
    seen_in_sources: Mapped[int] = mapped_column(Integer, default=1)
    enriched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    source = relationship("Source", back_populates="listings")
    snapshots = relationship("ListingSnapshot", back_populates="listing", cascade="all, delete-orphan")

    @property
    def effective_price(self) -> int | None:
        return self.price if self.price else self.rent_price
