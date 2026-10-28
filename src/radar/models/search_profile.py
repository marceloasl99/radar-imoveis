from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, utcnow


class SearchProfile(Base):
    __tablename__ = "search_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    operation: Mapped[str] = mapped_column(String(50), default="sale")  # sale, rent
    property_type: Mapped[str | None] = mapped_column(String(100), nullable=True)  # apartamento, casa, etc.
    state: Mapped[str] = mapped_column(String(50), default="SP")
    city: Mapped[str] = mapped_column(String(100), default="São Paulo")
    neighborhoods: Mapped[str | None] = mapped_column(Text, nullable=True)  # comma separated
    price_min: Mapped[int | None] = mapped_column(Integer, nullable=True)  # cents
    price_max: Mapped[int | None] = mapped_column(Integer, nullable=True)  # cents
    area_min_m2: Mapped[float | None] = mapped_column(Float, nullable=True)
    area_max_m2: Mapped[float | None] = mapped_column(Float, nullable=True)
    bedrooms_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    bathrooms_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    parking_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    keywords_include: Mapped[str | None] = mapped_column(Text, nullable=True)
    keywords_exclude: Mapped[str | None] = mapped_column(Text, nullable=True)
    schedule_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    schedule_description: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    runs = relationship("CollectionRun", back_populates="search_profile")
