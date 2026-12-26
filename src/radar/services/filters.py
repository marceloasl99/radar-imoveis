"""Filtros do usuário (dicionário serializável) -> argumentos de `ListingRepository.search`.

Usado pelo dashboard (Explorar, Mapa, Mercado) e pelas buscas salvas/alertas.
"""

from datetime import timedelta

from ..models import utcnow

TIPOS: dict[str, list[str]] = {
    "Apartamento": ["apartamento"],
    "Casa": ["casa", "sobrado"],
    "Cobertura": ["cobertura"],
    "Studio/Kitnet": ["studio", "kitnet", "flat"],
    "Comercial": ["comercial", "sala", "loja", "galpao", "predio"],
    "Terreno": ["terreno"],
}

ORDERS: dict[str, str] = {
    "Oportunidade": "opportunity", "Preço/m² ↑": "m2_asc", "Preço/m² ↓": "m2_desc", "Preço ↑": "price_asc",
    "Preço ↓": "price_desc", "Mais recentes": "recent", "Área ↓": "area_desc", "Qualidade": "quality",
    "Bairro": "neighborhood",
}

ATALHOS = ["Abaixo da mediana", "Novos (7 dias)", "Caíram de preço", "Alta qualidade", "Em várias fontes"]

DEFAULT_FILTERS: dict = {
    "op": "Todas", "tipos": [], "bairros": [], "pmin": 0, "pmax": 0, "amin": 0, "amax": 0, "qto": None, "vg": None,
    "qual": 0.0, "opp": 0.0, "ord": "Oportunidade", "busca": "", "fonte": None, "region_id": None,
    "approx": True, "hide_discarded": True, "atalhos": [],
}


def normalize_filters(raw: dict | None) -> dict:
    """Completa chaves ausentes (compatibilidade com buscas salvas antigas)."""
    out = dict(DEFAULT_FILTERS)
    out.update({k: v for k, v in (raw or {}).items() if k in DEFAULT_FILTERS})
    return out


def active_filter_labels(f: dict, region_names: dict[int, str] | None = None) -> dict[str, str]:
    """Rótulos legíveis dos filtros diferentes do padrão (chave do filtro -> texto)."""
    labels: dict[str, str] = {}
    d = DEFAULT_FILTERS
    if f["op"] != d["op"]:
        labels["op"] = f"Operação: {f['op']}"
    if f["tipos"]:
        labels["tipos"] = "Tipo: " + ", ".join(f["tipos"])
    if f["bairros"]:
        shown = ", ".join(f["bairros"][:3]) + (f" +{len(f['bairros']) - 3}" if len(f["bairros"]) > 3 else "")
        labels["bairros"] = f"Bairro: {shown}"
    if f["pmin"] or f["pmax"]:
        labels["preco"] = f"Preço: {f['pmin'] or 0} a {f['pmax'] or '∞'} mil"
    if f["amin"] or f["amax"]:
        labels["area"] = f"Área: {f['amin'] or 0} a {f['amax'] or '∞'} m²"
    if f["qto"]:
        labels["qto"] = f"{f['qto']}+ quartos"
    if f["vg"]:
        labels["vg"] = f"{f['vg']}+ vagas"
    if f["qual"]:
        labels["qual"] = f"Qualidade ≥ {f['qual']:.2f}"
    if f["opp"]:
        labels["opp"] = f"Score ≥ {f['opp']:.0f}"
    if f["busca"].strip():
        labels["busca"] = f"Busca: {f['busca'].strip()}"
    if f["fonte"]:
        labels["fonte"] = f"Fonte: {f['fonte']}"
    if f["region_id"]:
        labels["region_id"] = f"Região: {(region_names or {}).get(f['region_id'], f['region_id'])}"
    for a in f["atalhos"]:
        labels[f"atalho:{a}"] = a
    return labels


def clear_filter(f: dict, key: str) -> dict:
    """Remove um filtro (chave de `active_filter_labels`)."""
    f = dict(f)
    d = DEFAULT_FILTERS
    groups = {"preco": ("pmin", "pmax"), "area": ("amin", "amax")}
    if key.startswith("atalho:"):
        f["atalhos"] = [a for a in f["atalhos"] if a != key.split(":", 1)[1]]
    else:
        for k in groups.get(key, (key,)):
            f[k] = d[k]
    return f


def filters_to_query(f: dict, source_ids: dict[str, int] | None = None, region_geojson: str | None = None) -> dict:
    """Converte filtros em kwargs de `search` (sem limit/offset)."""
    f = normalize_filters(f)
    types: list[str] = []
    for label in f["tipos"]:
        types.extend(TIPOS.get(label, []))
    at = set(f["atalhos"])
    now = utcnow()
    q = {
        "operation": {"Venda": "sale", "Aluguel": "rent"}.get(f["op"]),
        "property_types": types or None,
        "neighborhoods": f["bairros"] or None,
        "price_min": f["pmin"] * 100_000 if f["pmin"] else None,
        "price_max": f["pmax"] * 100_000 if f["pmax"] else None,
        "area_min": f["amin"] or None,
        "area_max": f["amax"] or None,
        "bedrooms_min": f["qto"],
        "parking_min": f["vg"],
        "source_id": (source_ids or {}).get(f["fonte"]) if f["fonte"] else None,
        "text_query": f["busca"].strip() or None,
        "min_quality": max(f["qual"], 0.8 if "Alta qualidade" in at else 0.0) or None,
        "min_opportunity": f["opp"] or None,
        "order_by": ORDERS.get(f["ord"], "opportunity"),
        "max_vs_median": -10.0 if "Abaixo da mediana" in at else None,
        "new_since": now - timedelta(days=7) if "Novos (7 dias)" in at else None,
        "price_dropped_since": now - timedelta(days=30) if "Caíram de preço" in at else None,
        "min_sources": 2 if "Em várias fontes" in at else None,
        "exclude_discarded": bool(f["hide_discarded"]),
    }
    if region_geojson:
        q["region_geojson"] = region_geojson
        q["include_approx"] = bool(f["approx"])
    return q
