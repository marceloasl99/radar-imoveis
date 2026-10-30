"""Montagem padronizada de um item de anúncio a partir de campos brutos.

Centraliza o que cada coletor fazia de forma repetida e inconsistente: nunca
inventa valores (banheiros, bairro, data), normaliza bairro/rua, infere tipo,
calcula preço/m², completude, flags de qualidade e título padronizado.
"""

import re
from urllib.parse import urlparse

from ..domain.geo_sp import match_neighborhood, split_location, strip_accents
from ..domain.normalization import (
    build_standard_title,
    canonicalize_url,
    clean_external_id,
    compute_completeness,
    compute_content_hash,
    compute_price_per_m2,
    infer_property_type,
    is_weak_title,
)
from ..domain.validation import flags_to_json, quality_score, validate_item


def _norm(text: str) -> str:
    return re.sub(r"[^a-z ]+", " ", strip_accents(text).lower()).strip()


def build_item(
    *,
    source_id: int,
    canonical_url: str,
    operation: str,
    title: str | None = None,
    external_id=None,
    price: int | None = None,
    area_useful_m2: float | None = None,
    area_total_m2: float | None = None,
    bedrooms: int | None = None,
    suites: int | None = None,
    bathrooms: int | None = None,
    parking_spaces: int | None = None,
    condo_fee: int | None = None,
    property_tax: int | None = None,
    neighborhood_text: str | None = None,
    street: str | None = None,
    address_public: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    type_hint: str | None = None,
    published_at=None,
    description_excerpt: str | None = None,
    city_text: str | None = None,
) -> dict:
    url = canonicalize_url(canonical_url)
    bairro, street_found = split_location(neighborhood_text)
    if bairro is None and address_public:
        bairro, s2 = split_location(address_public)
        street_found = street_found or s2
    street_final = street or street_found
    if bairro is None and neighborhood_text:
        bairro = match_neighborhood(neighborhood_text)
    if bairro is None:
        # Último recurso: segmentos da URL ou do título (ex.: /jardim-america/apartamento-...)
        for seg in urlparse(url).path.split("/"):
            cand = match_neighborhood(re.sub(r"[-_]+", " ", seg)) if 3 < len(seg) < 40 else None
            if cand:
                bairro = cand
                break
        if bairro is None and title:
            m = re.search(r"\bem\s+([A-ZÁ-Ú][\w\s]{3,30}?)(?:,|\s-|\s\||$)", title)
            if m:
                bairro = match_neighborhood(m.group(1))

    # Cidade: o sistema é de São Paulo capital; outra cidade informada pela fonte é mantida e sinalizada
    city = "São Paulo"
    if city_text:
        ct = city_text.strip()
        if ct and _norm(ct) not in ("sao paulo", "sp", "sao paulo sp") and match_neighborhood(ct, fuzzy=False) is None:
            city = ct[:100]
    ptype = infer_property_type(type_hint, title, url, default="apartamento")
    ppm2 = compute_price_per_m2(price, area_useful_m2)

    item = {
        "source_id": source_id,
        "external_id": clean_external_id(external_id),
        "canonical_url": url,
        "title": (title or "").strip()[:500],
        "description_excerpt": (description_excerpt or None),
        "operation": operation,
        "property_type": ptype,
        "price": price if operation == "sale" else None,
        "rent_price": price if operation == "rent" else None,
        "condo_fee": condo_fee,
        "property_tax": property_tax,
        "price_per_m2": ppm2,
        "area_useful_m2": area_useful_m2,
        "area_total_m2": area_total_m2,
        "bedrooms": bedrooms,
        "suites": suites,
        "bathrooms": bathrooms,
        "parking_spaces": parking_spaces,
        "state": "SP",
        "city": city,
        "neighborhood": bairro or "Desconhecido",
        "neighborhood_raw": (neighborhood_text or None),
        "street": street_final,
        "address_public": address_public or (", ".join(p for p in [street_final, bairro] if p) or None),
        "latitude": latitude,
        "longitude": longitude,
        "status": "active",
        "published_at": published_at,
        "content_hash": compute_content_hash(url, title or "", price),
    }
    if is_weak_title(item["title"]):
        item["title"] = build_standard_title(item)
    item["data_completeness"] = compute_completeness(item)
    _, flags = validate_item(item)
    item["quality_flags"] = flags_to_json(flags)
    item["quality_score"] = quality_score(flags, item["data_completeness"])
    return item


def is_acceptable(item: dict) -> bool:
    """Critério mínimo para persistir: URL válida e pelo menos preço ou área."""
    ok, _ = validate_item(item)
    has_price = (item.get("price") or item.get("rent_price")) is not None
    return ok and (has_price or item.get("area_useful_m2") is not None)
