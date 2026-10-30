import hashlib
import re
from datetime import datetime
from decimal import Decimal


def parse_brl_price(text: str | None) -> int | None:
    """
    Converte texto de moeda brasileira para centavos (int).
    Exemplos suportados:
    'R$ 520.000' -> 52000000
    'R$ 2.500,50' -> 250050
    'R$ 2.500/mês' -> 250000
    '500 mil' -> 50000000
    '1,2 milhão' -> 120000000
    'Casa com 3 dorms por R$ 450.000' -> 45000000
    Retorna None se o campo for vazio ou inválido.
    """
    if not text:
        return None
    raw = str(text).strip()
    if not raw or raw.lower() in ("consulte", "sob consulta", "a consultar", "preço sob consulta"):
        return None

    # 1. Se tem R$ ou RS explícito, captura o valor numérico que vem IMEDIATAMENTE após
    m_rs = re.search(r"(?:r\$|\brs)\s*([\d\.,]+(?:\s*(?:milh[õo]es|milh[aã]o|mil|mi|k))?)", raw, re.IGNORECASE)
    if m_rs:
        target = m_rs.group(1).strip()
    else:
        # 2. Padrão com 'milhão' ou 'mil' (ex: '1,5 milhão', '500 mil')
        m_word = re.search(r"(\d+(?:[\.,]\d+)?\s*(?:milh[õo]es|milh[aã]o|mil|mi|k))", raw, re.IGNORECASE)
        if m_word:
            target = m_word.group(1).strip()
        else:
            # 3. Número simples isolado (ex: '520.000' ou '2.500,50')
            cleaned = re.sub(r"(r\$|\brs|reais|/mês|/mes|/ano|\s)", "", raw, flags=re.IGNORECASE)
            m_num = re.search(r"[\d\.,]+", cleaned)
            if not m_num:
                return None
            target = m_num.group(0)

    multiplier = 1
    lower_target = target.lower()
    if re.search(r"\b(milh[õo]es|milh[aã]o|mi)\b", lower_target):
        multiplier = 1_000_000
    elif re.search(r"\b(mil|k)\b", lower_target) or lower_target.endswith("k"):
        multiplier = 1_000

    num_match = re.search(r"[\d\.,]+", target)
    if not num_match:
        return None
    num_str = num_match.group(0)

    # Tratamento de pontuação brasileira: 500.000,00 ou 500,00 ou 500.000
    if "," in num_str and "." in num_str:
        num_str = num_str.replace(".", "").replace(",", ".")
    elif "." in num_str:
        parts = num_str.split(".")
        if len(parts[-1]) == 3:  # Separador de milhar: 500.000
            num_str = num_str.replace(".", "")
        elif len(parts[-1]) == 2:  # Decimal: 500.00
            pass
        else:
            num_str = num_str.replace(".", "")
    elif "," in num_str:
        num_str = num_str.replace(",", ".")

    try:
        dec = Decimal(num_str) * multiplier
        return int(dec * 100)
    except Exception:
        return None


def parse_area_m2(text: str | None) -> float | None:
    """
    Converte texto de área para float em metros quadrados.
    Exemplos: '72 m²', '72,5m2', '120 m2 úteis' -> 72.0, 72.5, 120.0
    """
    if not text:
        return None
    raw = str(text).strip().lower()
    match = re.search(r"(\d+(?:[,\.]\d+)?)\s*(?:m²|m2|metros)", raw)
    if not match:
        # Tenta pegar apenas o primeiro número se houver
        match = re.search(r"(\d+(?:[,\.]\d+)?)", raw)
        if not match:
            return None
    num_str = match.group(1).replace(",", ".")
    try:
        val = float(num_str)
        return val if val > 0 else None
    except Exception:
        return None


def parse_integer(text: str | None) -> int | None:
    """Extrai primeiro número inteiro encontrado (para quartos, banheiros, vagas)."""
    if text is None:
        return None
    match = re.search(r"\b(\d+)\b", str(text))
    if match:
        try:
            return int(match.group(1))
        except ValueError:
            return None
    return None


def compute_price_per_m2(price_cents: int | None, area_m2: float | None) -> int | None:
    """Calcula preço por m² em centavos. Retorna None se qualquer valor for ausente ou inválido."""
    if price_cents is None or area_m2 is None or area_m2 <= 0:
        return None
    return int(price_cents / area_m2)


def extract_publication_date(soup_or_text) -> datetime | None:
    """
    Extrai data de publicação/adicionado do anúncio a partir do HTML ou schema.org.
    Procura campos como datePosted, datePublished, dateCreated, createdat, ou texto 'publicado em'.
    """
    if not soup_or_text:
        return None
    raw = str(soup_or_text)

    # 1. Busca por padrões de schema.org / JSON
    m = re.search(r'"(?:datePosted|datePublished|uploadDate|dateCreated|createdat)"\s*:\s*"([^"]+)"', raw, re.IGNORECASE)
    if m:
        raw_date = m.group(1)[:19]  # até segundos
        for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d", "%d/%m/%Y"):
            try:
                return datetime.strptime(raw_date, fmt)
            except ValueError:
                pass

    # 2. Busca por texto visível (ex: 'publicado em 15/03/2026', 'cadastrado em: 10/02/2026')
    m_txt = re.search(r'(?:publicado|cadastrado|adicionado)\s*(?:em|:)?\s*(\d{2}/\d{2}/\d{4})', raw, re.IGNORECASE)
    if m_txt:
        try:
            return datetime.strptime(m_txt.group(1), "%d/%m/%Y")
        except ValueError:
            pass

    return None


def compute_completeness(item: dict) -> float:
    """Calcula completude de dados de 0.0 a 1.0 considerando apenas valores reais (não defaults)."""
    fields = ["area_useful_m2", "bedrooms", "bathrooms", "parking_spaces", "street", "canonical_url"]
    filled = sum(1 for f in fields if item.get(f) is not None)
    price = item.get("price") if item.get("operation", "sale") == "sale" else item.get("rent_price")
    if price is None and item.get("operation") is None:
        price = item.get("price")
    if price is not None:
        filled += 1
    bairro = item.get("neighborhood")
    if bairro and bairro not in ("Desconhecido", "São Paulo"):
        filled += 1
    return round(filled / (len(fields) + 2), 2)


def compute_content_hash(canonical_url: str, title: str, price: int | None) -> str:
    content = f"{canonical_url}|{title}|{price or 0}"
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Tipo de imóvel, título padronizado e identificadores
# ---------------------------------------------------------------------------

_TYPE_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("cobertura", ("cobertura", "penthouse", "duplex cobertura")),
    ("kitnet", ("kitnet", "kitchenette", "quitinete", "kit ")),
    ("studio", ("studio", "stúdio", "estúdio")),
    ("flat", ("flat", "apart-hotel", "apart hotel")),
    ("galpao", ("galpão", "galpao", "armazém", "armazem", "industrial")),
    ("loja", ("loja", "ponto comercial")),
    ("sala", ("sala comercial", "conjunto comercial", "salas", "sala ", "laje corporativa", "lajes corporativas", "andar corporativo")),
    ("predio", ("prédio", "predio", "edifício inteiro", "edificio inteiro")),
    ("terreno", ("terreno", "lote", "área ", "area ", "gleba")),
    ("chacara", ("chácara", "chacara", "sítio", "sitio", "fazenda")),
    ("sobrado", ("sobrado",)),
    ("casa", ("casa", "residência", "residencia", "condomínio fechado casa")),
    ("comercial", ("comercial", "escritório", "escritorio", "consultório", "consultorio", "clínica")),
    ("apartamento", ("apartamento", "apto", "ap ", "apartamentos")),
]

_TYPE_LABELS = {
    "apartamento": "Apartamento", "casa": "Casa", "sobrado": "Sobrado", "cobertura": "Cobertura",
    "comercial": "Imóvel comercial", "terreno": "Terreno", "studio": "Studio", "kitnet": "Kitnet",
    "flat": "Flat", "galpao": "Galpão", "sala": "Sala comercial", "loja": "Loja", "predio": "Prédio",
    "chacara": "Chácara", "sitio": "Sítio", "outro": "Imóvel",
}


def infer_property_type(*texts: str | None, default: str = "apartamento") -> str:
    """Infere o tipo a partir de título, URL e rótulo da fonte (ordem de prioridade por especificidade)."""
    blob = " ".join(t for t in texts if t).lower()
    blob = blob.replace("-", " ").replace("_", " ")
    if not blob.strip():
        return default
    for ptype, keys in _TYPE_RULES:
        if any(k in blob for k in keys):
            return ptype
    return default


def is_weak_title(title: str | None) -> bool:
    if not title:
        return True
    t = title.strip()
    if len(t) < 8:
        return True
    low = t.lower()
    if low.startswith(("cód", "cod", "ref", "r$", "total r$", "imóvel em", "imóvel à venda em", "imovel em")):
        return True
    return bool(re.fullmatch(r"[\w\-]+", t))  # códigos como AP2054-SABEL


def build_standard_title(item: dict) -> str:
    """Título padronizado: 'Apartamento 2 quartos, 65 m², Pinheiros'."""
    label = _TYPE_LABELS.get(item.get("property_type") or "", "Imóvel")
    parts = [label]
    bed = item.get("bedrooms")
    if bed:
        parts[0] = f"{label} {bed} quarto{'s' if bed != 1 else ''}"
    area = item.get("area_useful_m2")
    if area:
        parts.append(f"{round(area)} m²")
    bairro = item.get("neighborhood")
    if bairro and bairro not in ("Desconhecido", "São Paulo"):
        parts.append(bairro)
    elif item.get("street"):
        parts.append(item["street"])
    op = "para alugar" if item.get("operation") == "rent" else "à venda"
    return f"{', '.join(parts)} {op}"


def parse_bedrooms_text(text) -> int | None:
    """'1 a 2' -> 1 (mínimo); '3' -> 3; '2 quartos' -> 2; '$undefined' -> None."""
    if text is None:
        return None
    if isinstance(text, (int, float)):
        return int(text) if text >= 0 else None
    return parse_integer(str(text))


def canonicalize_url(url: str) -> str:
    """Remove query string de rastreamento e barra final para comparação estável."""
    if not url:
        return url
    base = url.split("#")[0]
    if "?" in base:
        path, q = base.split("?", 1)
        keep = [kv for kv in q.split("&") if kv and not kv.lower().startswith(("utm_", "gclid", "fbclid", "ref=", "origem="))]
        base = path + ("?" + "&".join(keep) if keep else "")
    return base.rstrip("/") if base.count("/") > 3 else base


def clean_external_id(value) -> str | None:
    if value is None:
        return None
    v = str(value).strip()
    return v or None
