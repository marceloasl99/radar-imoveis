from sqlalchemy import desc, func, select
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


class SourceRepository:
    def __init__(self, session: Session):
        self.session = session

    def get_by_id(self, source_id: int) -> Source | None:
        return self.session.get(Source, source_id)

    def get_by_name(self, name: str) -> Source | None:
        stmt = select(Source).where(Source.name == name)
        return self.session.scalars(stmt).first()

    def list_all(self) -> list[Source]:
        stmt = select(Source).order_by(Source.name)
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
        stmt = select(SearchProfile).where(SearchProfile.name == name)
        return self.session.scalars(stmt).first()

    def list_all(self) -> list[SearchProfile]:
        stmt = select(SearchProfile).order_by(SearchProfile.name)
        return list(self.session.scalars(stmt).all())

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

    def finish_run(
        self,
        run_id: int,
        status: RunStatus,
        pages: int = 0,
        found: int = 0,
        created: int = 0,
        updated: int = 0,
        rejected: int = 0,
        http_errors: int = 0,
        parse_errors: int = 0,
        summary: str | None = None,
        error_message: str | None = None,
    ) -> CollectionRun | None:
        run = self.session.get(CollectionRun, run_id)
        if run:
            run.status = status
            run.finished_at = utcnow()
            run.pages_visited = pages
            run.items_found = found
            run.items_created = created
            run.items_updated = updated
            run.items_rejected = rejected
            run.http_errors = http_errors
            run.parse_errors = parse_errors
            run.summary = summary
            run.error_message = error_message
            self.session.commit()
            self.session.refresh(run)
        return run

    def list_recent(self, limit: int = 50) -> list[CollectionRun]:
        stmt = select(CollectionRun).order_by(desc(CollectionRun.started_at)).limit(limit)
        return list(self.session.scalars(stmt).all())


class ListingRepository:
    def __init__(self, session: Session):
        self.session = session

    def get_by_source_and_url(self, source_id: int, canonical_url: str) -> Listing | None:
        stmt = select(Listing).where(Listing.source_id == source_id, Listing.canonical_url == canonical_url)
        return self.session.scalars(stmt).first()

    def upsert_listing(self, item_data: dict, run_id: int | None = None) -> tuple[Listing, bool]:
        """
        Salva ou atualiza um anúncio de forma idempotente.
        Retorna (Listing, is_created).
        Se houver alteração de preço relevante, gera ListingSnapshot.
        """
        source_id = item_data["source_id"]
        canonical_url = item_data["canonical_url"]
        existing = self.get_by_source_and_url(source_id, canonical_url)
        now = utcnow()

        if existing is None:
            listing = Listing(**item_data)
            listing.first_seen_at = now
            listing.last_seen_at = now
            listing.status = "active"
            self.session.add(listing)
            self.session.flush()

            # Cria snapshot inicial
            snapshot = ListingSnapshot(
                listing_id=listing.id,
                collection_run_id=run_id,
                observed_at=now,
                price=listing.price,
                rent_price=listing.rent_price,
                condo_fee=listing.condo_fee,
                property_tax=listing.property_tax,
                status_observed="active",
                content_hash=listing.content_hash,
                change_summary="Anúncio descoberto pela primeira vez",
            )
            self.session.add(snapshot)
            self.session.commit()
            self.session.refresh(listing)
            return listing, True
        else:
            # Verifica alteração de preço
            old_price = existing.price
            new_price = item_data.get("price")
            price_changed = old_price != new_price and new_price is not None

            # Atualiza campos
            for key, val in item_data.items():
                if key not in ("id", "first_seen_at", "created_at"):
                    setattr(existing, key, val)
            existing.last_seen_at = now
            existing.status = "active"
            existing.updated_at = now

            if price_changed:
                diff_summary = f"Preço alterado de R$ {old_price/100:,.2f} para R$ {new_price/100:,.2f}"
                snapshot = ListingSnapshot(
                    listing_id=existing.id,
                    collection_run_id=run_id,
                    observed_at=now,
                    price=new_price,
                    rent_price=existing.rent_price,
                    condo_fee=existing.condo_fee,
                    property_tax=existing.property_tax,
                    status_observed="active",
                    content_hash=existing.content_hash,
                    change_summary=diff_summary,
                )
                self.session.add(snapshot)

            self.session.commit()
            self.session.refresh(existing)
            return existing, False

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
        status: str = "active",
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
            stmt = stmt.where(func.lower(Listing.neighborhood).like(f"%{neighborhood.lower()}%"))
        if price_min is not None:
            stmt = stmt.where(Listing.price >= price_min)
        if price_max is not None:
            stmt = stmt.where(Listing.price <= price_max)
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

        # Count total
        count_stmt = select(func.count()).select_from(stmt.subquery())
        total = self.session.scalar(count_stmt) or 0

        # Ordering
        if order_by == "price_asc":
            stmt = stmt.order_by(Listing.price.asc().nullslast())
        elif order_by == "price_desc":
            stmt = stmt.order_by(Listing.price.desc().nullslast())
        elif order_by == "m2_asc":
            stmt = stmt.order_by(Listing.price_per_m2.asc().nullslast())
        elif order_by == "m2_desc":
            stmt = stmt.order_by(Listing.price_per_m2.desc().nullslast())
        elif order_by == "recent":
            stmt = stmt.order_by(Listing.last_seen_at.desc())
        else:
            stmt = stmt.order_by(Listing.price.asc().nullslast())

        stmt = stmt.limit(limit).offset(offset)
        items = list(self.session.scalars(stmt).all())
        return items, total

    def count_total(self) -> int:
        return self.session.scalar(select(func.count(Listing.id))) or 0
