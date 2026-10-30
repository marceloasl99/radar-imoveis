"""Validação de plausibilidade e pontuação de qualidade de um anúncio normalizado.

Não rejeita silenciosamente: registra `quality_flags` e calcula `quality_score` (0..1)
para que o usuário filtre pela confiança do dado.
"""

import json

from pydantic import BaseModel, ValidationError, field_validator

# Faixas plausíveis para a cidade de São Paulo (valores em centavos / m²)
SALE_PRICE_MIN = 30_000_00          # R$ 30 mil
SALE_PRICE_MAX = 200_000_000_00     # R$ 200 milhões
RENT_PRICE_MIN = 300_00             # R$ 300
RENT_PRICE_MAX = 500_000_00         # R$ 500 mil / mês
AREA_MIN = 8.0
AREA_MAX = 50_000.0
SALE_PPM2_MIN = 800_00              # R$ 800 / m²
SALE_PPM2_MAX = 80_000_00           # R$ 80 mil / m²
RENT_PPM2_MIN = 5_00                # R$ 5 / m² / mês
RENT_PPM2_MAX = 600_00              # R$ 600 / m² / mês

VALID_OPERATIONS = {"sale", "rent"}
VALID_TYPES = {
    "apartamento", "casa", "cobertura", "comercial", "terreno", "studio", "kitnet", "flat",
    "sobrado", "galpao", "sala", "loja", "predio", "chacara", "sitio", "outro",
}


class ListingInput(BaseModel):
    source_id: int
    canonical_url: str
    title: str
    operation: str = "sale"
    property_type: str = "apartamento"
    price: int | None = None
    rent_price: int | None = None
    area_useful_m2: float | None = None
    bedrooms: int | None = None
    bathrooms: int | None = None
    parking_spaces: int | None = None

    @field_validator("canonical_url")
    @classmethod
    def _url(cls, v: str) -> str:
        if not v or not v.startswith(("http://", "https://")):
            raise ValueError("URL inválida")
        return v

    @field_validator("operation")
    @classmethod
    def _op(cls, v: str) -> str:
        if v not in VALID_OPERATIONS:
            raise ValueError("operação inválida")
        return v


def validate_item(item: dict) -> tuple[bool, list[str]]:
    """Retorna (aceito, flags). `aceito=False` só para itens estruturalmente inválidos."""
    flags: list[str] = []
    try:
        ListingInput(**{k: item.get(k) for k in ListingInput.model_fields})
    except ValidationError as e:
        return False, [f"invalido:{err['loc'][0]}" for err in e.errors()]

    op = item.get("operation")
    price = item.get("price") if op == "sale" else item.get("rent_price")
    area = item.get("area_useful_m2")

    if price is None:
        flags.append("sem_preco")
    elif op == "sale" and not (SALE_PRICE_MIN <= price <= SALE_PRICE_MAX):
        flags.append("preco_fora_faixa")
    elif op == "rent" and not (RENT_PRICE_MIN <= price <= RENT_PRICE_MAX):
        flags.append("aluguel_fora_faixa")

    if area is None:
        flags.append("sem_area")
    elif not (AREA_MIN <= area <= AREA_MAX):
        flags.append("area_fora_faixa")

    ppm2 = item.get("price_per_m2")
    if ppm2 is not None and price is not None and area:
        lo, hi = (SALE_PPM2_MIN, SALE_PPM2_MAX) if op == "sale" else (RENT_PPM2_MIN, RENT_PPM2_MAX)
        if not (lo <= ppm2 <= hi):
            flags.append("preco_m2_implausivel")

    if item.get("bedrooms") is None:
        flags.append("sem_quartos")
    elif item["bedrooms"] > 15:
        flags.append("quartos_implausivel")

    if item.get("property_type") not in VALID_TYPES:
        flags.append("tipo_desconhecido")

    if not item.get("neighborhood") or item.get("neighborhood") in ("Desconhecido", "São Paulo"):
        flags.append("sem_bairro")

    if item.get("city") and item["city"] != "São Paulo":
        flags.append("fora_de_sao_paulo")

    title = (item.get("title") or "").strip()
    if len(title) < 8 or title.lower().startswith(("cód", "cod", "ref")):
        flags.append("titulo_fraco")

    return True, flags


_FLAG_WEIGHTS = {
    "sem_preco": 0.30,
    "preco_fora_faixa": 0.30,
    "aluguel_fora_faixa": 0.30,
    "preco_m2_implausivel": 0.25,
    "sem_area": 0.20,
    "area_fora_faixa": 0.20,
    "sem_quartos": 0.08,
    "quartos_implausivel": 0.10,
    "sem_bairro": 0.12,
    "tipo_desconhecido": 0.05,
    "titulo_fraco": 0.03,
    "fora_de_sao_paulo": 0.40,
}


def quality_score(flags: list[str], completeness: float) -> float:
    penalty = sum(_FLAG_WEIGHTS.get(f, 0.05) for f in flags)
    score = 0.6 * max(0.0, 1.0 - penalty) + 0.4 * completeness
    return round(max(0.0, min(1.0, score)), 3)


def flags_to_json(flags: list[str]) -> str | None:
    return json.dumps(flags, ensure_ascii=False) if flags else None


def flags_from_json(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        return list(json.loads(raw))
    except Exception:
        return []
