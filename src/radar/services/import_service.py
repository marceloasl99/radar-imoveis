"""Importação manual (CSV/Excel) e carga de demonstração."""

import hashlib
import math
import random

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..collectors.common import build_item, is_acceptable
from ..db.repositories import ListingRepository
from ..domain.geo_regions import _CENTROIDS_RAW
from ..domain.normalization import parse_area_m2, parse_brl_price, parse_integer
from ..models import Source, SourceStatus

IMPORT_SOURCE = "Importação manual"
DEMO_SOURCE = "Demonstração"

# campo interno -> nomes de coluna reconhecidos automaticamente
FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "url": ("url", "link", "url original", "link original"),
    "title": ("titulo", "título", "title", "descricao", "descrição"),
    "price": ("preco", "preço", "valor", "price", "preço (r$)"),
    "area": ("area", "área", "area util", "área útil", "m2", "área útil (m²)"),
    "bedrooms": ("quartos", "dormitorios", "dormitórios", "bedrooms"),
    "bathrooms": ("banheiros", "bathrooms"),
    "parking": ("vagas", "garagem", "parking"),
    "condo": ("condominio", "condomínio", "condo", "condomínio (r$)"),
    "neighborhood": ("bairro", "neighborhood", "localizacao", "localização", "endereco", "endereço"),
    "type": ("tipo", "type"),
    "operation": ("operacao", "operação", "negocio", "negócio"),
    "lat": ("latitude", "lat"),
    "lon": ("longitude", "lon", "lng"),
    "external_id": ("codigo", "código", "id", "ref", "referencia", "referência"),
}


def guess_mapping(columns: list[str]) -> dict[str, str | None]:
    low = {c.strip().lower(): c for c in columns}
    return {field: next((low[a] for a in aliases if a in low), None) for field, aliases in FIELD_ALIASES.items()}


def get_or_create_source(session: Session, name: str, notes: str) -> Source:
    src = session.scalars(select(Source).where(Source.name == name)).first()
    if src is None:
        # PAUSED: a varredura automática ignora; os dados são inseridos manualmente.
        src = Source(name=name, domain="local", connector_type="manual", status=SourceStatus.PAUSED,
                     permission_notes=notes)
        session.add(src)
        session.commit()
    return src


def _num(v):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    try:
        return float(str(v).replace(",", "."))
    except ValueError:
        return None


def rows_to_items(rows: list[dict], mapping: dict[str, str | None], source_id: int, default_operation: str) -> tuple[list[dict], int]:
    """Converte linhas em itens padronizados. Retorna (itens válidos, quantidade rejeitada)."""
    items, rejected = [], 0
    for r in rows:
        def g(field, row=r):
            col = mapping.get(field)
            v = row.get(col) if col else None
            return None if v is None or (isinstance(v, float) and math.isnan(v)) or str(v).strip() == "" else v

        raw_price = g("price")
        price = round(float(raw_price) * 100) if isinstance(raw_price, (int, float)) else (
            parse_brl_price(str(raw_price)) if raw_price is not None else None)
        raw_area = g("area")
        area = float(raw_area) if isinstance(raw_area, (int, float)) else (parse_area_m2(str(raw_area)) if raw_area else None)
        title = str(g("title") or "").strip() or None
        op_txt = str(g("operation") or default_operation).lower()
        operation = "rent" if op_txt.startswith(("alug", "rent", "loca")) else "sale" if op_txt else default_operation
        url = str(g("url") or "").strip()
        if not url.startswith("http"):
            key = "|".join(str(g(f) or "") for f in ("external_id", "title", "price", "neighborhood", "area"))
            url = "https://importacao.local/" + hashlib.sha1(key.encode()).hexdigest()[:16]
        condo = g("condo")
        item = build_item(
            source_id=source_id, canonical_url=url, operation=operation, title=title, external_id=g("external_id"),
            price=price, area_useful_m2=area,
            bedrooms=parse_integer(str(g("bedrooms"))) if g("bedrooms") is not None else None,
            bathrooms=parse_integer(str(g("bathrooms"))) if g("bathrooms") is not None else None,
            parking_spaces=parse_integer(str(g("parking"))) if g("parking") is not None else None,
            condo_fee=(parse_brl_price(str(condo)) if condo is not None else None),
            neighborhood_text=str(g("neighborhood")) if g("neighborhood") else None,
            type_hint=str(g("type")) if g("type") else None,
            latitude=_num(g("lat")), longitude=_num(g("lon")),
        )
        if is_acceptable(item):
            items.append(item)
        else:
            rejected += 1
    return items, rejected


def import_items(session: Session, items: list[dict]) -> tuple[int, int]:
    repo = ListingRepository(session)
    created = updated = 0
    for it in items:
        _, new = repo.upsert_listing(it, commit=False)
        created += new
        updated += not new
    session.commit()
    return created, updated


# ------------------------------------------------------------------- demonstração
def load_demo(session: Session, n: int = 600, seed: int = 7) -> int:
    """Gera anúncios fictícios (claramente identificados) para testar o app sem coletar nada."""
    rnd = random.Random(seed)
    src = get_or_create_source(session, DEMO_SOURCE, "Dados fictícios gerados por `radar demo`.")
    src2 = get_or_create_source(session, DEMO_SOURCE + " 2", "Dados fictícios gerados por `radar demo`.")
    bairros = list(_CENTROIDS_RAW.items())
    premium = {"Itaim Bibi", "Jardins", "Moema", "Pinheiros", "Vila Nova Conceição", "Jardim Paulista",
               "Vila Olímpia", "Brooklin", "Higienópolis", "Perdizes", "Vila Madalena", "Jardim Europa"}
    items = []
    for i in range(n):
        nome, (lat, lon) = rnd.choice(bairros)
        op = "sale" if rnd.random() < 0.7 else "rent"
        tipo = rnd.choices(["apartamento", "casa", "cobertura", "studio", "sala"], [60, 15, 6, 10, 9])[0]
        area = round(rnd.uniform(25, 220) if tipo != "studio" else rnd.uniform(20, 45))
        base_m2 = (16000 if nome in premium else 9000) * rnd.uniform(0.6, 1.35)
        price = int(area * base_m2 * 100) if op == "sale" else int(area * base_m2 * 0.0045 * 100)
        qts = max(1, min(5, round(area / 45))) if tipo != "studio" else 1
        has_coord = rnd.random() < 0.5
        s = src if i % 4 else src2
        item = build_item(
            source_id=s.id, canonical_url=f"https://demo.radar.local/{s.id}/imovel-{i}", operation=op,
            title=f"{tipo.capitalize()} {qts} quartos, {area} m², {nome}",
            external_id=f"D{i}", price=price, area_useful_m2=float(area), bedrooms=qts,
            bathrooms=max(1, qts - 1), parking_spaces=rnd.choice([0, 1, 1, 2, 3]),
            condo_fee=int(area * rnd.uniform(5, 12) * 100), neighborhood_text=nome, type_hint=tipo,
            latitude=lat + rnd.uniform(-0.007, 0.007) if has_coord else None,
            longitude=lon + rnd.uniform(-0.007, 0.007) if has_coord else None,
        )
        items.append(item)
    repo = ListingRepository(session)
    for it in items:
        repo.upsert_listing(it, commit=False)
    session.commit()
    # algumas quedas de preço para exercitar histórico e alertas
    for it in items[:25]:
        repo.upsert_listing({**it, "price": int(it["price"] * 0.93), "price_per_m2": int(it["price_per_m2"] * 0.93)}
                            if it["operation"] == "sale" else {**it, "rent_price": int(it["rent_price"] * 0.93)},
                            commit=False)
    session.commit()
    return len(items)


__all__ = ["guess_mapping", "import_items", "load_demo", "rows_to_items"]
