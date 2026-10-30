"""Extração de dados estruturados (schema.org JSON-LD e meta tags) de uma página de anúncio."""

import json
import re

from bs4 import BeautifulSoup

from ..domain.normalization import parse_area_m2, parse_brl_price, parse_integer

_LISTING_TYPES = {
    "RealEstateListing", "Product", "Offer", "Apartment", "House", "SingleFamilyResidence",
    "Residence", "Accommodation", "Place",
}


def _iter_nodes(data):
    if isinstance(data, dict):
        yield data
        for v in data.values():
            yield from _iter_nodes(v)
    elif isinstance(data, list):
        for v in data:
            yield from _iter_nodes(v)


def _as_float(v) -> float | None:
    if v is None:
        return None
    if isinstance(v, dict):
        v = v.get("value")
    try:
        return float(str(v).replace(",", "."))
    except Exception:
        return None


def extract_structured(html: str) -> dict:
    """Retorna campos encontrados: price, area, bedrooms, bathrooms, condo_fee, description,
    neighborhood, street, latitude, longitude, published_at, title. Vazio quando nada útil."""
    soup = BeautifulSoup(html, "html.parser")
    found: dict = {}

    for script in soup.find_all("script", type="application/ld+json"):
        raw = script.string or script.get_text() or ""
        if not raw.strip():
            continue
        try:
            data = json.loads(raw)
        except Exception:
            try:
                data = json.loads(re.sub(r",\s*([}\]])", r"\1", raw))
            except Exception:
                continue
        for node in _iter_nodes(data):
            t = node.get("@type")
            types = set(t) if isinstance(t, list) else {t}
            if not (types & _LISTING_TYPES):
                continue
            if "name" in node and not found.get("title"):
                found["title"] = str(node["name"])[:500]
            if "description" in node and not found.get("description"):
                found["description"] = str(node["description"])[:1000]
            offers = node.get("offers")
            if isinstance(offers, list) and offers:
                offers = offers[0]
            if isinstance(offers, dict):
                p = offers.get("price") or (offers.get("priceSpecification") or {}).get("price")
                if p is not None and "price" not in found:
                    pv = _as_float(p)
                    if pv:
                        found["price"] = round(pv * 100)
            if "price" in node and "price" not in found:
                pv = _as_float(node["price"])
                if pv:
                    found["price"] = round(pv * 100)
            fs = node.get("floorSize")
            if fs and "area" not in found:
                found["area"] = _as_float(fs)
            if "numberOfRooms" in node and "bedrooms" not in found:
                found["bedrooms"] = parse_integer(str(node["numberOfRooms"]))
            if "numberOfBedrooms" in node and "bedrooms" not in found:
                found["bedrooms"] = parse_integer(str(node["numberOfBedrooms"]))
            if "numberOfBathroomsTotal" in node and "bathrooms" not in found:
                found["bathrooms"] = parse_integer(str(node["numberOfBathroomsTotal"]))
            addr = node.get("address")
            if isinstance(addr, dict):
                found.setdefault("street", addr.get("streetAddress"))
                locality = addr.get("addressLocality")
                # addressLocality costuma ser a cidade; se for um bairro conhecido de SP, vira bairro
                from ..domain.geo_sp import match_neighborhood

                if locality and match_neighborhood(locality, fuzzy=False):
                    found.setdefault("neighborhood", locality)
                elif locality:
                    found.setdefault("city", locality)
            geo = node.get("geo")
            if isinstance(geo, dict):
                found.setdefault("latitude", _as_float(geo.get("latitude")))
                found.setdefault("longitude", _as_float(geo.get("longitude")))
            for k in ("datePosted", "datePublished", "dateCreated"):
                if node.get(k) and "published_at" not in found:
                    found["published_at"] = str(node[k])[:19]

    # Meta tags como complemento
    def meta(name: str) -> str | None:
        tag = soup.find("meta", attrs={"property": name}) or soup.find("meta", attrs={"name": name})
        return tag.get("content") if tag and tag.get("content") else None

    if "price" not in found:
        for key in ("product:price:amount", "og:price:amount", "price"):
            v = meta(key)
            if v:
                pv = _as_float(v)
                if pv:
                    found["price"] = round(pv * 100)
                    break
    if "title" not in found and meta("og:title"):
        found["title"] = meta("og:title")[:500]
    if "description" not in found and meta("og:description"):
        found["description"] = meta("og:description")[:1000]

    # Fallback textual para área/quartos/condomínio quando JSON-LD não traz
    text = soup.get_text(" ", strip=True)[:20000]
    if "price" not in found:
        values = []
        for m in re.finditer(r"R\$\s*([\d\.]{4,}(?:,\d{2})?)", text):
            before = text[max(0, m.start() - 40): m.start()].lower()
            if any(k in before for k in ("condom", "iptu", "taxa")):
                continue
            v = parse_brl_price(m.group(0))
            if v:
                values.append(v)
        if values:
            found["price"] = max(values)
    if "area" not in found:
        m = re.search(r"(\d+(?:[.,]\d+)?)\s*m[²2]", text)
        if m:
            found["area"] = parse_area_m2(m.group(0))
    if "bedrooms" not in found:
        m = re.search(r"(\d+)\s*(?:quartos?|dormit[óo]rios?|dorms?)\b", text, re.IGNORECASE)
        if m:
            found["bedrooms"] = int(m.group(1))
    if "bathrooms" not in found:
        m = re.search(r"(\d+)\s*banheiros?\b", text, re.IGNORECASE)
        if m:
            found["bathrooms"] = int(m.group(1))
    if "parking_spaces" not in found:
        m = re.search(r"(\d+)\s*vagas?\b", text, re.IGNORECASE)
        if m:
            found["parking_spaces"] = int(m.group(1))
    if "condo_fee" not in found:
        m = re.search(r"condom[íi]nio[:\s]*R\$\s*[\d\.\,]+", text, re.IGNORECASE)
        if m:
            found["condo_fee"] = parse_brl_price(m.group(0))
    if "property_tax" not in found:
        m = re.search(r"IPTU[:\s]*R\$\s*[\d\.\,]+", text, re.IGNORECASE)
        if m:
            found["property_tax"] = parse_brl_price(m.group(0))
    if "suites" not in found:
        m = re.search(r"(\d+)\s*su[íi]tes?\b", text, re.IGNORECASE)
        if m:
            found["suites"] = int(m.group(1))

    return {k: v for k, v in found.items() if v is not None}
