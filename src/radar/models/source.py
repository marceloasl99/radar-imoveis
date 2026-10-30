import enum
from datetime import datetime

from sqlalchemy import DateTime, Float, Integer, String, Text
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, utcnow


class SourceStatus(str, enum.Enum):
    PENDING_REVIEW = "pending_review"
    APPROVED = "approved"
    PAUSED = "paused"
    BLOCKED_BY_POLICY = "blocked_by_policy"
    BROKEN = "broken"


class SourceHealth(str, enum.Enum):
    UNKNOWN = "unknown"      # nunca coletada
    OK = "ok"                # última coleta rendeu anúncios
    LOW = "low"              # rendimento caiu mais de 50% vs. média anterior
    EMPTY = "empty"          # coleta roda mas não extrai nada (parser ou rota quebrada)
    ERROR = "error"          # última execução falhou


class Source(Base):
    __tablename__ = "sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    domain: Mapped[str] = mapped_column(String(200), index=True)
    connector_type: Mapped[str] = mapped_column(String(50), default="http_html")
    status: Mapped[SourceStatus] = mapped_column(
        SAEnum(SourceStatus), default=SourceStatus.PENDING_REVIEW, index=True
    )
    terms_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    permission_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    policy_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    default_delay_seconds: Mapped[float] = mapped_column(Float, default=2.0)
    max_concurrency: Mapped[int] = mapped_column(Integer, default=1)
    max_pages: Mapped[int | None] = mapped_column(Integer, nullable=True)  # limite de páginas por consulta
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    health: Mapped[str] = mapped_column(String(20), default=SourceHealth.UNKNOWN.value)
    last_yield: Mapped[int] = mapped_column(Integer, default=0)  # válidos na última execução
    consecutive_empty_runs: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    listings = relationship("Listing", back_populates="source", cascade="all, delete-orphan")
    runs = relationship("CollectionRun", back_populates="source")
