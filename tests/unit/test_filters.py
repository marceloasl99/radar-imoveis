"""Testes unitários de filtros serializáveis (labels, limpeza, conversão para query)."""

from radar.services.filters import (
    DEFAULT_FILTERS,
    active_filter_labels,
    clear_filter,
    filters_to_query,
    normalize_filters,
)


def test_normalize_fills_missing_keys():
    out = normalize_filters({"op": "Venda", "desconhecida": 123})
    assert out["op"] == "Venda"
    assert out["bairros"] == []
    assert "desconhecida" not in out


def test_active_labels_and_clear():
    f = normalize_filters({
        "op": "Venda",
        "tipos": ["Studio/Kitnet"],
        "bairros": ["Pinheiros", "Moema", "Itaim Bibi", "Vila Mariana"],
        "pmin": 500,
        "pmax": 1200,
        "qto": 2,
        "region_id": 7,
        "atalhos": ["Novos (7 dias)"],
    })
    labels = active_filter_labels(f, {7: "Perto do metrô"})
    assert labels["op"] == "Operação: Venda"
    assert "+1" in labels["bairros"]
    assert labels["region_id"] == "Região: Perto do metrô"
    assert "atalho:Novos (7 dias)" in labels

    f2 = clear_filter(f, "preco")
    assert f2["pmin"] == 0 and f2["pmax"] == 0
    f3 = clear_filter(f2, "atalho:Novos (7 dias)")
    assert f3["atalhos"] == []
    assert clear_filter(f3, "region_id")["region_id"] is None


def test_filters_to_query_studio_group_and_shortcuts():
    f = normalize_filters({
        "op": "Venda",
        "tipos": ["Studio/Kitnet"],
        "pmin": 400,
        "pmax": 900,
        "atalhos": ["Abaixo da mediana", "Alta qualidade", "Em várias fontes", "Novos (7 dias)", "Caíram de preço"],
    })
    q = filters_to_query(f, {"Fonte A": 10}, region_geojson='{"type":"FeatureCollection","features":[]}')
    assert q["operation"] == "sale"
    assert set(q["property_types"]) == {"studio", "kitnet", "flat"}
    assert q["price_min"] == 400 * 100_000
    assert q["price_max"] == 900 * 100_000
    assert q["max_vs_median"] == -10.0
    assert q["min_quality"] == 0.8
    assert q["min_sources"] == 2
    assert q["new_since"] is not None
    assert q["price_dropped_since"] is not None
    assert q["include_approx"] is True
    assert DEFAULT_FILTERS["hide_discarded"] is True
