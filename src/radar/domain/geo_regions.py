"""Geometria de regiões desenhadas no mapa (GeoJSON) e posição aproximada por bairro.

Formatos aceitos (saída do `folium.plugins.Draw`):
- Feature/geometry `Polygon` (inclui retângulos);
- Feature `Point` com `properties.radius` em metros (círculo);
- `FeatureCollection` com várias formas (união: basta estar em uma delas).
"""

import json
import math
from functools import lru_cache

from .geo_sp import strip_accents

# Centroides aproximados (lat, lon) de distritos e bairros de mercado de São Paulo.
# Servem apenas para exibição aproximada de anúncios sem coordenadas exatas.
_CENTROIDS_RAW: dict[str, tuple[float, float]] = {
    "Água Rasa": (-23.5648, -46.5750), "Alto de Pinheiros": (-23.5470, -46.7110), "Anhanguera": (-23.4000, -46.7900),
    "Aricanduva": (-23.5600, -46.5120), "Artur Alvim": (-23.5430, -46.4750), "Barra Funda": (-23.5270, -46.6560),
    "Bela Vista": (-23.5590, -46.6450), "Belém": (-23.5440, -46.5930), "Bom Retiro": (-23.5290, -46.6350),
    "Brás": (-23.5440, -46.6150), "Brasilândia": (-23.4580, -46.6890), "Butantã": (-23.5710, -46.7230),
    "Cachoeirinha": (-23.4750, -46.6650), "Cambuci": (-23.5670, -46.6230), "Campo Belo": (-23.6220, -46.6680),
    "Campo Grande": (-23.6540, -46.6930), "Campo Limpo": (-23.6320, -46.7620), "Cangaíba": (-23.5160, -46.5200),
    "Capão Redondo": (-23.6600, -46.7800), "Carrão": (-23.5560, -46.5330), "Casa Verde": (-23.5110, -46.6540),
    "Cidade Ademar": (-23.6700, -46.6600), "Cidade Dutra": (-23.7200, -46.6900), "Cidade Líder": (-23.5700, -46.4900),
    "Cidade Tiradentes": (-23.5900, -46.4000), "Consolação": (-23.5520, -46.6620), "Cursino": (-23.6200, -46.6150),
    "Ermelino Matarazzo": (-23.4900, -46.4750), "Freguesia do Ó": (-23.4840, -46.6960), "Grajaú": (-23.7600, -46.6900),
    "Guaianases": (-23.5400, -46.4100), "Iguatemi": (-23.5900, -46.4400), "Ipiranga": (-23.5890, -46.6070),
    "Itaim Bibi": (-23.5850, -46.6780), "Itaim Paulista": (-23.4950, -46.3900), "Itaquera": (-23.5400, -46.4500),
    "Jabaquara": (-23.6460, -46.6400), "Jaçanã": (-23.4570, -46.5750), "Jaguara": (-23.5200, -46.7450),
    "Jaguaré": (-23.5450, -46.7500), "Jaraguá": (-23.4500, -46.7500), "Jardim Ângela": (-23.7100, -46.7700),
    "Jardim Helena": (-23.4950, -46.4250), "Jardim Paulista": (-23.5670, -46.6670), "Jardim São Luís": (-23.6700, -46.7300),
    "José Bonifácio": (-23.5500, -46.4200), "Lajeado": (-23.5500, -46.3900), "Lapa": (-23.5200, -46.7010),
    "Liberdade": (-23.5590, -46.6350), "Limão": (-23.5000, -46.6760), "Mandaqui": (-23.4780, -46.6280),
    "Marsilac": (-23.9000, -46.7200), "Moema": (-23.6020, -46.6650), "Mooca": (-23.5580, -46.5990),
    "Morumbi": (-23.6000, -46.7200), "Pari": (-23.5330, -46.6150), "Parelheiros": (-23.8300, -46.7300),
    "Parque do Carmo": (-23.5800, -46.4700), "Pedreira": (-23.6900, -46.6400), "Penha": (-23.5260, -46.5430),
    "Perdizes": (-23.5340, -46.6780), "Perus": (-23.4000, -46.7500), "Pinheiros": (-23.5670, -46.6920),
    "Pirituba": (-23.4850, -46.7250), "Ponte Rasa": (-23.5130, -46.4950), "Raposo Tavares": (-23.5900, -46.7800),
    "República": (-23.5440, -46.6420), "Rio Pequeno": (-23.5600, -46.7420), "Sacomã": (-23.6000, -46.6000),
    "Santa Cecília": (-23.5390, -46.6530), "Santana": (-23.5000, -46.6250), "Santo Amaro": (-23.6530, -46.7090),
    "São Domingos": (-23.4900, -46.7400), "São Lucas": (-23.5750, -46.5600), "São Mateus": (-23.6100, -46.4800),
    "São Miguel Paulista": (-23.4950, -46.4450), "São Rafael": (-23.6000, -46.4300), "Sapopemba": (-23.6050, -46.5000),
    "Saúde": (-23.6190, -46.6330), "Sé": (-23.5500, -46.6330), "Socorro": (-23.6700, -46.7000),
    "Tatuapé": (-23.5400, -46.5770), "Tremembé": (-23.4400, -46.6000), "Tucuruvi": (-23.4750, -46.6030),
    "Vila Andrade": (-23.6250, -46.7350), "Vila Curuçá": (-23.5000, -46.4300), "Vila Formosa": (-23.5600, -46.5450),
    "Vila Guilherme": (-23.5120, -46.6090), "Vila Jacuí": (-23.4900, -46.4650), "Vila Leopoldina": (-23.5270, -46.7280),
    "Vila Maria": (-23.5170, -46.5870), "Vila Mariana": (-23.5890, -46.6340), "Vila Matilde": (-23.5330, -46.5280),
    "Vila Medeiros": (-23.4800, -46.5900), "Vila Sônia": (-23.5900, -46.7350),
    "Aclimação": (-23.5720, -46.6290), "Alto da Boa Vista": (-23.6400, -46.7000), "Alto da Lapa": (-23.5300, -46.7100),
    "Alto da Mooca": (-23.5600, -46.5900), "Americanópolis": (-23.6700, -46.6330), "Anália Franco": (-23.5600, -46.5580),
    "Bosque da Saúde": (-23.6050, -46.6300), "Brooklin": (-23.6180, -46.6970), "Brooklin Novo": (-23.6150, -46.6950),
    "Brooklin Paulista": (-23.6200, -46.6900), "Campos Elíseos": (-23.5360, -46.6510), "Cerqueira César": (-23.5620, -46.6670),
    "Chácara Flora": (-23.6500, -46.7200), "Chácara Klabin": (-23.5950, -46.6250), "Chácara Santo Antônio": (-23.6450, -46.7100),
    "Cidade Jardim": (-23.5900, -46.7000), "Cidade Monções": (-23.6100, -46.6990), "Granja Julieta": (-23.6400, -46.7000),
    "Higienópolis": (-23.5430, -46.6580), "Indianópolis": (-23.6070, -46.6570), "Interlagos": (-23.6800, -46.6800),
    "Jardim América": (-23.5700, -46.6750), "Jardim Anália Franco": (-23.5600, -46.5600), "Jardim da Saúde": (-23.6200, -46.6200),
    "Jardim das Bandeiras": (-23.5650, -46.6800), "Jardim Europa": (-23.5700, -46.6850), "Jardim Guedala": (-23.6050, -46.7250),
    "Jardim Leonor": (-23.5900, -46.7150), "Jardim Luzitânia": (-23.5850, -46.6500), "Jardim Marajoara": (-23.6700, -46.6900),
    "Jardim Paulistano": (-23.5700, -46.6920), "Jardim Prudência": (-23.6600, -46.6600), "Jardim Umuarama": (-23.6500, -46.6700),
    "Jardim Vila Mariana": (-23.5900, -46.6400), "Jardins": (-23.5680, -46.6650), "Lapa de Baixo": (-23.5230, -46.7150),
    "Mirandópolis": (-23.6100, -46.6400), "Nova Petrópolis": (-23.7000, -46.6400), "Pacaembu": (-23.5330, -46.6650),
    "Panamby": (-23.6200, -46.7200), "Paraíso": (-23.5750, -46.6480), "Paraíso do Morumbi": (-23.6050, -46.7300),
    "Parque da Mooca": (-23.5670, -46.5950), "Parque Ibirapuera": (-23.5870, -46.6580), "Planalto Paulista": (-23.6050, -46.6580),
    "Pompeia": (-23.5280, -46.6850), "Real Parque": (-23.6000, -46.7080), "Sumaré": (-23.5430, -46.6750),
    "Sumarezinho": (-23.5330, -46.6850), "Vila Alpina": (-23.5900, -46.5600), "Vila Anastácio": (-23.5150, -46.7200),
    "Vila Buarque": (-23.5440, -46.6500), "Vila Carrão": (-23.5560, -46.5350), "Vila Clementino": (-23.5980, -46.6420),
    "Vila Congonhas": (-23.6300, -46.6600), "Vila Cordeiro": (-23.6130, -46.6920), "Vila Ema": (-23.5900, -46.5700),
    "Vila Gertrudes": (-23.6250, -46.7000), "Vila Gomes Cardim": (-23.5500, -46.5600), "Vila Gumercindo": (-23.6000, -46.6350),
    "Vila Hamburguesa": (-23.5250, -46.7300), "Vila Ipojuca": (-23.5300, -46.6970), "Vila Madalena": (-23.5530, -46.6900),
    "Vila Mascote": (-23.6350, -46.6600), "Vila Nova Conceição": (-23.5850, -46.6650), "Vila Olímpia": (-23.5950, -46.6850),
    "Vila Pompeia": (-23.5250, -46.6900), "Vila Progredior": (-23.5400, -46.7300), "Vila Regente Feijó": (-23.5600, -46.5600),
    "Vila Romana": (-23.5300, -46.6930), "Vila Santa Catarina": (-23.6500, -46.6500), "Vila Suzana": (-23.6200, -46.7250),
    "Vila Uberabinha": (-23.6000, -46.6700), "Água Branca": (-23.5190, -46.6830), "Água Fria": (-23.4800, -46.6050),
    "Imirim": (-23.4830, -46.6200), "Jardim São Paulo": (-23.4850, -46.6150), "Lauzane Paulista": (-23.4700, -46.6300),
    "Parada Inglesa": (-23.4850, -46.6050), "Vila Nova Cachoeirinha": (-23.4900, -46.6700), "Belenzinho": (-23.5430, -46.5950),
    "Catumbi": (-23.5360, -46.6030), "Canindé": (-23.5260, -46.6180), "Vila Zelina": (-23.5900, -46.5900),
    "Alto do Ipiranga": (-23.5950, -46.6100), "Vila Monumento": (-23.5900, -46.6100),
}

_CENTROIDS = {strip_accents(k).lower(): v for k, v in _CENTROIDS_RAW.items()}
SP_CENTER = (-23.5505, -46.6333)


def neighborhood_centroid(name: str | None) -> tuple[float, float] | None:
    """Posição aproximada (lat, lon) de um bairro canônico, ou None."""
    if not name:
        return None
    return _CENTROIDS.get(strip_accents(name).lower())


def approx_point(listing_id: int, name: str | None) -> tuple[float, float] | None:
    """Centroide do bairro com pequeno espalhamento determinístico (evita pontos sobrepostos)."""
    c = neighborhood_centroid(name)
    if c is None:
        return None
    ang = ((listing_id * 2654435761) % 360) * math.pi / 180
    rad = 0.0008 + ((listing_id * 40503) % 100) / 100 * 0.0050  # ~90 m a ~650 m
    return c[0] + rad * math.sin(ang), c[1] + rad * math.cos(ang)


# ----------------------------------------------------------------- geometria
def _haversine_m(lat1, lon1, lat2, lon2) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _point_in_ring(lat: float, lon: float, ring: list[list[float]]) -> bool:
    """Ray casting. `ring` em pares GeoJSON [lon, lat]."""
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-18) + xi:
            inside = not inside
        j = i
    return inside


class Shape:
    """Uma forma simples: polígono (com furos) ou círculo."""

    def __init__(self, kind: str, rings=None, center=None, radius=None):
        self.kind, self.rings, self.center, self.radius = kind, rings or [], center, radius

    def contains(self, lat: float, lon: float) -> bool:
        if self.kind == "circle":
            return _haversine_m(self.center[0], self.center[1], lat, lon) <= self.radius
        if not self.rings or not _point_in_ring(lat, lon, self.rings[0]):
            return False
        return not any(_point_in_ring(lat, lon, hole) for hole in self.rings[1:])

    def bbox(self) -> tuple[float, float, float, float]:
        """(lat_min, lat_max, lon_min, lon_max)"""
        if self.kind == "circle":
            dlat = self.radius / 111320.0
            dlon = self.radius / (111320.0 * max(math.cos(math.radians(self.center[0])), 0.01))
            return self.center[0] - dlat, self.center[0] + dlat, self.center[1] - dlon, self.center[1] + dlon
        lats = [p[1] for p in self.rings[0]]
        lons = [p[0] for p in self.rings[0]]
        return min(lats), max(lats), min(lons), max(lons)


def parse_shapes(geojson: str | dict | None) -> list[Shape]:
    if not geojson:
        return []
    data = json.loads(geojson) if isinstance(geojson, str) else geojson
    feats = data.get("features") if data.get("type") == "FeatureCollection" else [data]
    shapes: list[Shape] = []
    for f in feats or []:
        geom = f.get("geometry", f) if f.get("type") == "Feature" else f
        props = f.get("properties") or {}
        gtype, coords = geom.get("type"), geom.get("coordinates")
        if gtype == "Point" and coords:
            radius = props.get("radius")
            if radius:
                shapes.append(Shape("circle", center=(coords[1], coords[0]), radius=float(radius)))
        elif gtype == "Polygon" and coords:
            shapes.append(Shape("polygon", rings=coords))
        elif gtype == "MultiPolygon" and coords:
            shapes.extend(Shape("polygon", rings=poly) for poly in coords)
    return shapes


@lru_cache(maxsize=64)
def _cached_shapes(geojson: str) -> tuple[Shape, ...]:
    return tuple(parse_shapes(geojson))


def point_in_region(lat: float | None, lon: float | None, geojson: str) -> bool:
    if lat is None or lon is None:
        return False
    return any(s.contains(lat, lon) for s in _cached_shapes(geojson))


def region_bbox(geojson: str) -> tuple[float, float, float, float] | None:
    shapes = _cached_shapes(geojson)
    if not shapes:
        return None
    boxes = [s.bbox() for s in shapes]
    return min(b[0] for b in boxes), max(b[1] for b in boxes), min(b[2] for b in boxes), max(b[3] for b in boxes)


def listing_in_region(lat, lon, neighborhood, listing_id, geojson: str, include_approx: bool) -> bool:
    """Regra única usada pelo SQL e pelo Python: coordenada exata; senão, posição aproximada opcional."""
    if lat is not None and lon is not None:
        return point_in_region(lat, lon, geojson)
    if include_approx:
        p = approx_point(listing_id, neighborhood)
        return bool(p) and point_in_region(p[0], p[1], geojson)
    return False
