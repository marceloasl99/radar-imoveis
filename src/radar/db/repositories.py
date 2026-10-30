import json
import re

from sqlalchemy import desc, func, select, text
from sqlalchemy.orm import Session

from ..models import (
    CollectionRun,
    Listing,
    ListingSnapshot,
    RunStatus,
    SearchProfile,
    Source,
    SourceStatus,
    utcnow,
)

PROTECTED_FIELDS = {"id", "first_seen_at", "created_at", "missed_runs", "opportunity_score",
                    "price_vs_median_pct", "seen_in_sources", "enriched_at"}


class SourceRepository:
    def __init__(self, session: Session):
        self.session = session

    def get_by_id(self, source_id: int) -> Source | None:
        return self.session.get(Source, source_id)

    def get_by_name(self, name: str) -> Source | None:
        return self.session.scalars(select(Source).where(Source.name == name)).first()

    def list_all(self) -> list[Source]:
        return list(self.session.scalars(select(Source).order_by(Source.name)).all())

    def list_approved_by_priority(self) -> list[Source]:
        """Fontes aprovadas, as mais produtivas primeiro (rendimento da última execução)."""
        stmt = (
            select(Source)
            .where(Source.status == SourceStatus.APPROVED)
            .order_by(desc(Source.last_yield), Source.consecutive_empty_runs.asc(), Source.name)
        )
        return list(self.session.scalars(stmt).all())

    def create(self, **kwargs) -> Source:
        source = Source(**kwargs)
        self.session.add(source)
        self.session.commit()
        self.session.refresh(source)
        return source

    def update_status(self, source_id: int, status: SourceStatus, notes: str | None = None) -> Source | None:
        source = self.get_by_id(source_id)
        if source:
            source.status = status
            if notes is not None:
                source.permission_notes = notes
            source.updated_at = utcnow()
            self.session.commit()
            self.session.refresh(source)
        return source


class SearchProfileRepository:
    def __init__(self, session: Session):
        self.session = session

    def get_by_id(self, profile_id: int) -> SearchProfile | None:
        return self.session.get(SearchProfile, profile_id)

    def get_by_name(self, name: str) -> SearchProfile | None:
        return self.session.scalars(select(SearchProfile).where(SearchProfile.name == name)).first()

    def list_all(self) -> list[SearchProfile]:
        return list(self.session.scalars(select(SearchProfile).order_by(SearchProfile.name)).all())

    def create(self, **kwargs) -> SearchProfile:
        profile = SearchProfile(**kwargs)
        self.session.add(profile)
        self.session.commit()
        self.session.refresh(profile)
        return profile


class CollectionRunRepository:
    def __init__(self, session: Session):
        self.session = session

    def create_run(self, source_id: int, search_profile_id: int | None, triggered_by: str = "manual") -> CollectionRun:
        run = CollectionRun(
            source_id=source_id,
            search_profile_id=search_profile_id,
            status=RunStatus.RUNNING,
            triggered_by=triggered_by,
            started_at=utcnow(),
        )
        self.session.add(run)
        self.session.commit()
        self.session.refresh(run)
        return run

    def finish_run(self, run_id: int, status: RunStatus, **fields) -> CollectionRun | None:
        run = self.session.get(CollectionRun, run_id)
        if run:
            run.status = status
            run.finished_at = utcnow()
            mapping = {
                "pages": "pages_visited", "found": "items_found", "created": "items_created",
                "updated": "items_updated", "rejected": "items_rejected", "http_errors": "http_errors",
                "parse_errors": "parse_errors", "summary": "summary", "error_message": "error_message",
                "inactivated": "items_inactivated", "enriched": "items_enriched",
            }
            for k, v in fields.items():
                setattr(run, mapping.get(k, k), v)
            self.session.commit()
            self.session.refresh(run)
        return run

    def list_recent(self, limit: int = 50) -> list[CollectionRun]:
        return list(self.session.scalars(select(CollectionRun).order_by(desc(CollectionRun.started_at)).limit(limit)).all())

    def previous_yields(self, source_id: int, limit: int = 5) -> list[int]:
        stmt = (
            select(CollectionRun.items_created + CollectionRun.items_updated)
            .where(CollectionRun.source_id == source_id, CollectionRun.status == RunStatus.SUCCESS)
            .order_by(desc(CollectionRun.id))
            .limit(limit)
        )
        return [int(v or 0) for v in self.session.scalars(stmt).all()]


class ListingRepository:
    def __init__(self, session: Session):
        self.session = session

    def get_by_source_and_url(self, source_id: int, canonical_url: str) -> Listing | None:
        stmt = select(Listing).where(Listing.source_id == source_id, Listing.canonical_url == canonical_url)
        return self.session.scalars(stmt).first()

    def get_by_source_and_external(self, source_id: int, external_id: str | None) -> Listing | None:
        if not external_id:
            return None
        stmt = select(Listing).where(Listing.source_id == source_id, Listing.external_id == external_id)
        return self.session.scalars(stmt).first()

    def upsert_listing(self, item_data: dict, run_id: int | None = None, commit: bool = True) -> tuple[Listing, bool]:
        """Salva ou atualiza de forma idempotente. Chave: (fonte, código externo), depois (fonte, URL).
        Gera snapshot na criação e a cada alteração de preço."""
        source_id = item_data["source_id"]
        existing = self.get_by_source_and_external(source_id, item_data.get("external_id"))
        if existing is None:
            existing = self.get_by_source_and_url(source_id, item_data["canonical_url"])
        now = utcnow()

        if existing is None:
            listing = Listing(**item_data)
            listing.first_seen_at = now
            listing.last_seen_at = now
            listing.status = "active"
            listing.missed_runs = 0
            self.session.add(listing)
            self.session.flush()
            self.session.add(ListingSnapshot(
                listing_id=listing.id, collection_run_id=run_id, observed_at=now,
                price=listing.price, rent_price=listing.rent_price, condo_fee=listing.condo_fee,
                property_tax=listing.property_tax, status_observed="active", content_hash=listing.content_hash,
                change_summary="Anúncio descoberto pela primeira vez",
            ))
            if commit:
                self.session.commit()
            return listing, True

        old_price = existing.effective_price
        new_price = item_data.get("price") if item_data.get("operation") == "sale" else item_data.get("rent_price")
        price_changed = new_price is not None and old_price != new_price

        # Não apaga valores conhecidos com None vindo de uma listagem menos completa
        for key, val in item_data.items():
            if key in PROTECTED_FIELDS:
                continue
            if val is None and getattr(existing, key, None) is not None and key not in ("quality_flags",):
                continue
            if key == "canonical_url" and existing.canonical_url and len(existing.canonical_url) >= len(val or ""):
                continue
            setattr(existing, key, val)
        existing.last_seen_at = now
        existing.status = "active"
        existing.missed_runs = 0
        existing.updated_at = now

        if price_changed:
            fmt = lambda p: f"R$ {p / 100:,.2f}" if p is not None else "N/A"
            self.session.add(ListingSnapshot(
                listing_id=existing.id, collection_run_id=run_id, observed_at=now,
                price=existing.price, rent_price=existing.rent_price, condo_fee=existing.condo_fee,
                property_tax=existing.property_tax, status_observed="active", content_hash=existing.content_hash,
                change_summary=f"Preço alterado de {fmt(old_price)} para {fmt(new_price)}",
            ))
        if commit:
            self.session.commit()
        return existing, False

    # ------------------------------------------------------------------ busca
    @staticmethod
    def _fts_query(term: str) -> str:
        tokens = [t for t in re.findall(r"\w+", term) if len(t) >= 2]
        return " ".join(f'"{t}"*' for t in tokens)

    def search(
        self,
        city: str | None = None,
        operation: str | None = None,
        property_type: str | None = None,
        neighborhood: str | None = None,
        price_min: int | None = None,
        price_max: int | None = None,
        area_min: float | None = None,
        area_max: float | None = None,
        bedrooms_min: int | None = None,
        parking_min: int | None = None,
        source_id: int | None = None,
        status: str | None = "active",
        text_query: str | None = None,
        min_quality: float | None = None,
        min_opportunity: float | None = None,
        order_by: str = "price_asc",
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[Listing], int]:
        stmt = select(Listing)
        if status:
            stmt = stmt.where(Listing.status == status)
        if city:
            stmt = stmt.where(func.lower(Listing.city) == city.lower())
        if operation:
            stmt = stmt.where(Listing.operation == operation)
        if property_type:
            stmt = stmt.where(Listing.property_type == property_type)
        if neighborhood:
            stmt = stmt.where(Listing.neighborhood == neighborhood)
        price_col = Listing.rent_price if operation == "rent" else Listing.price
        if operation is None:
            price_col = func.coalesce(Listing.price, Listing.rent_price)
        if price_min is not None:
            stmt = stmt.where(price_col >= price_min)
        if price_max is not None:
            stmt = stmt.where(price_col <= price_max)
        if area_min is not None:
            stmt = stmt.where(Listing.area_useful_m2 >= area_min)
        if area_max is not None:
            stmt = stmt.where(Listing.area_useful_m2 <= area_max)
        if bedrooms_min is not None:
            stmt = stmt.where(Listing.bedrooms >= bedrooms_min)
        if parking_min is not None:
            stmt = stmt.where(Listing.parking_spaces >= parking_min)
        if source_id is not None:
            stmt = stmt.where(Listing.source_id == source_id)
        if min_quality is not None:
            stmt = stmt.where(Listing.quality_score >= min_quality)
        if min_opportunity is not None:
            stmt = stmt.where(Listing.opportunity_score >= min_opportunity)
        if text_query and text_query.strip():
            q = self._fts_query(text_query)
            if q:
                ids = select(text("rowid")).select_from(text("listings_fts")).where(text("listings_fts MATCH :q")).params(q=q)
                stmt = stmt.where(Listing.id.in_(ids))

        total = self.session.scalar(select(func.count()).select_from(stmt.subquery())) or 0

        orders = {
            "price_asc": price_col.asc().nullslast(),
            "price_desc": price_col.desc().nullslast(),
            "m2_asc": Listing.price_per_m2.asc().nullslast(),
            "m2_desc": Listing.price_per_m2.desc().nullslast(),
            "area_asc": Listing.area_useful_m2.asc().nullslast(),
            "area_desc": Listing.area_useful_m2.desc().nullslast(),
            "recent": Listing.first_seen_at.desc(),
            "opportunity": Listing.opportunity_score.desc().nullslast(),
            "quality": Listing.quality_score.desc(),
            "neighborhood": Listing.neighborhood.asc(),
            "bedrooms_desc": Listing.bedrooms.desc().nullslast(),
        }
        stmt = stmt.order_by(orders.get(order_by, orders["price_asc"]), Listing.id.asc())
        items = list(self.session.scalars(stmt.limit(limit).offset(offset)).all())
        return items, total

    def count_total(self, status: str | None = "active") -> int:
        stmt = select(func.count(Listing.id))
        if status:
            stmt = stmt.where(Listing.status == status)
        return self.session.scalar(stmt) or 0

    def neighborhoods(self) -> list[str]:
        rows = self.session.execute(
            select(Listing.neighborhood).where(Listing.status == "active", Listing.neighborhood != "Desconhecido").distinct().order_by(Listing.neighborhood)
        ).all()
        return [r[0] for r in rows if r[0]]

    def quality_flag_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for (raw,) in self.session.execute(select(Listing.quality_flags).where(Listing.status == "active", Listing.quality_flags.isnot(None))).all():
            try:
                for f in json.loads(raw):
                    counts[f] = counts.get(f, 0) + 1
            except Exception:
                continue
        return dict(sorted(counts.items(), key=lambda kv: -kv[1]))
