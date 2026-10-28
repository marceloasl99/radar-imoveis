import hashlib
import re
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


def compute_completeness(item: dict) -> float:
    """Calcula completude de dados de 0.0 a 1.0."""
    fields = ["price", "area_useful_m2", "bedrooms", "neighborhood", "city", "canonical_url"]
    filled = sum(1 for f in fields if item.get(f) is not None)
    return round(filled / len(fields), 2)


def compute_content_hash(canonical_url: str, title: str, price: int | None) -> str:
    content = f"{canonical_url}|{title}|{price or 0}"
    return hashlib.sha256(content.encode("utf-8")).hexdigest()
