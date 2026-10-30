"""Enriquecimento: visita a página de detalhe de anúncios já conhecidos (uma vez por anúncio)
para preencher campos ausentes via JSON-LD / meta tags, respeitando o atraso da fonte."""

import logging
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..collectors.common import build_item
from ..collectors.http_html import make_client, polite_get
from ..collectors.jsonld import extract_structured
from ..domain.policies import BlockedError
from ..models import Listing, Source, SourceStatus, utcnow
from ..settings import settings

logger = logging.getLogger(__name__)

ENRICHABLE_CONNECTORS = {"http_html", "lopes", "chavesnamao", "browser"}


def enrich_listings(session: Session, limit: int | None = None, source_id: int | None = None, log=None) -> dict:
    limit = limit or settings.enrich_limit_per_run
    stmt = (
        select(Listing)
        .join(Source, Source.id == Listing.source_id)
        .where(
            Listing.status == "active",
            Listing.enriched_at.is_(None),
            Source.status == SourceStatus.APPROVED,
            Source.connector_type != "fixture",
        )
        .order_by(Listing.quality_score.asc(), Listing.id.desc())
        .limit(limit)
    )
    if source_id:
        stmt = stmt.where(Listing.source_id == source_id)
    targets = list(session.scalars(stmt).all())
    sources = {s.id: s for s in session.scalars(select(Source)).all()}
    stats = {"visited": 0, "improved": 0, "errors": 0}
    blocked: set[int] = set()

    with make_client() as client:
        for lst in targets:
            src = sources.get(lst.source_id)
            if not src or src.id in blocked:
                continue
            stats["visited"] += 1
            try:
                resp = polite_get(client, lst.canonical_url, src.default_delay_seconds)
            except BlockedError as e:
                logger.warning("Fonte %s bloqueou o enriquecimento: %s", src.name, e)
                blocked.add(src.id)
                continue
            except Exception as e:
                stats["errors"] += 1
                lst.enriched_at = utcnow()
                logger.debug("Detalhe indisponível %s: %s", lst.canonical_url, e)
                continue
            lst.enriched_at = utcnow()
            if resp.status_code == 404:
                lst.missed_runs = (lst.missed_runs or 0) + 1
                continue
            if resp.status_code != 200:
                stats["errors"] += 1
                continue
            data = extract_structured(resp.text)
            if not data:
                continue
            price = data.get("price")
            merged = build_item(
                source_id=lst.source_id,
                canonical_url=lst.canonical_url,
                operation=lst.operation,
                title=lst.title if not lst.title.endswith(("à venda", "para alugar")) else (data.get("title") or lst.title),
                external_id=lst.external_id,
                price=price or lst.effective_price,
                area_useful_m2=lst.area_useful_m2 or data.get("area"),
                bedrooms=lst.bedrooms if lst.bedrooms is not None else data.get("bedrooms"),
                bathrooms=lst.bathrooms if lst.bathrooms is not None else data.get("bathrooms"),
                suites=lst.suites if lst.suites is not None else data.get("suites"),
                parking_spaces=lst.parking_spaces if lst.parking_spaces is not None else data.get("parking_spaces"),
                condo_fee=lst.condo_fee or data.get("condo_fee"),
                property_tax=lst.property_tax or data.get("property_tax"),
                neighborhood_text=lst.neighborhood_raw or data.get("neighborhood"),
                street=lst.street or data.get("street"),
                latitude=lst.latitude or data.get("latitude"),
                longitude=lst.longitude or data.get("longitude"),
                type_hint=lst.property_type,
                description_excerpt=lst.description_excerpt or data.get("description"),
            )
            improved = False
            for key in ("area_useful_m2", "bedrooms", "bathrooms", "suites", "parking_spaces", "condo_fee",
                        "property_tax", "street", "latitude", "longitude", "description_excerpt", "price_per_m2",
                        "data_completeness", "quality_flags", "quality_score"):
                new = merged.get(key)
                if new is not None and getattr(lst, key) != new:
                    setattr(lst, key, new)
                    improved = True
            if merged["neighborhood"] != "Desconhecido" and lst.neighborhood in ("Desconhecido", "São Paulo"):
                lst.neighborhood = merged["neighborhood"]
                improved = True
            pub = data.get("published_at")
            if pub and not lst.published_at:
                for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
                    try:
                        lst.published_at = datetime.strptime(pub[: len(fmt) + 6][:19], fmt)
                        break
                    except ValueError:
                        continue
            if improved:
                stats["improved"] += 1
            if stats["visited"] % 25 == 0:
                session.commit()
                if log:
                    log(f"Enriquecidos {stats['visited']} ({stats['improved']} melhorados)")
    session.commit()
    return stats
