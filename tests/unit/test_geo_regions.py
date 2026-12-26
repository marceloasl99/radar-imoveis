"""Testes unitários de geometria de regiões (polígono, círculo, furos, bbox) e centroides de SP."""

import json

from radar.domain.geo_regions import (
    approx_point,
    listing_in_region,
    neighborhood_centroid,
    parse_shapes,
    point_in_region,
    region_bbox,
)

SQUARE_GEOJSON = json.dumps({
    "type": "FeatureCollection",
    "features": [{
        "type": "Feature",
        "properties": {},
        "geometry": {
            "type": "Polygon",
            "coordinates": [[
                [-46.70, -23.58],
                [-46.65, -23.58],
                [-46.65, -23.54],
                [-46.70, -23.54],
                [-46.70, -23.58],
            ]],
        },
    }],
})

CIRCLE_GEOJSON = json.dumps({
    "type": "Feature",
    "properties": {"radius": 1000},  # 1 km
    "geometry": {"type": "Point", "coordinates": [-46.665, -23.565]},
})


def test_polygon_contains_and_excludes():
    assert point_in_region(-23.56, -46.68, SQUARE_GEOJSON) is True
    assert point_in_region(-23.62, -46.68, SQUARE_GEOJSON) is False
    assert point_in_region(-23.56, -46.60, SQUARE_GEOJSON) is False
    assert point_in_region(None, -46.68, SQUARE_GEOJSON) is False


def test_polygon_with_hole():
    with_hole = json.dumps({
        "type": "Polygon",
        "coordinates": [
            [[-46.70, -23.60], [-46.60, -23.60], [-46.60, -23.50], [-46.70, -23.50], [-46.70, -23.60]],
            [[-46.66, -23.56], [-46.64, -23.56], [-46.64, -23.54], [-46.66, -23.54], [-46.66, -23.56]],
        ],
    })
    assert point_in_region(-23.58, -46.68, with_hole) is True
    assert point_in_region(-23.55, -46.65, with_hole) is False


def test_circle_radius_and_bbox():
    shapes = parse_shapes(CIRCLE_GEOJSON)
    assert len(shapes) == 1 and shapes[0].kind == "circle"
    # Centro está dentro; ponto ~5 km ao sul está fora
    assert point_in_region(-23.565, -46.665, CIRCLE_GEOJSON) is True
    assert point_in_region(-23.560, -46.665, CIRCLE_GEOJSON) is True  # ~550 m
    assert point_in_region(-23.610, -46.665, CIRCLE_GEOJSON) is False  # ~5 km
    box = region_bbox(CIRCLE_GEOJSON)
    assert box is not None and box[0] < -23.565 < box[1] and box[2] < -46.665 < box[3]


def test_centroids_and_approx_point():
    c = neighborhood_centroid("Pinheiros")
    assert c is not None
    assert neighborhood_centroid("pinheiros") == c
    assert neighborhood_centroid("Bairro Inexistente XYZ") is None

    p1 = approx_point(42, "Pinheiros")
    p2 = approx_point(42, "Pinheiros")
    p3 = approx_point(43, "Pinheiros")
    assert p1 == p2  # determinístico
    assert p1 != p3  # espalha pontos diferentes


def test_listing_in_region_exact_vs_approx():
    # Sem coordenadas: só entra se include_approx=True
    assert listing_in_region(None, None, "Jardins", 1, SQUARE_GEOJSON, include_approx=False) is False
    assert listing_in_region(None, None, "Jardins", 1, SQUARE_GEOJSON, include_approx=True) is True
    # Com coordenadas fora: nunca entra mesmo com include_approx=True
    assert listing_in_region(-23.70, -46.50, "Jardins", 1, SQUARE_GEOJSON, include_approx=True) is False
