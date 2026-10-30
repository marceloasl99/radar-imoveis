"""Normalização de bairros e distritos da cidade de São Paulo.

Fontes sem padrão colocam rua, distrito, região ou texto livre no campo "bairro".
Este módulo separa rua de bairro e aproxima o nome a uma lista canônica.
"""

import re
import unicodedata

try:
    from rapidfuzz import fuzz, process  # type: ignore

    _HAS_RAPIDFUZZ = True
except Exception:  # pragma: no cover - fallback sem dependência
    import difflib

    _HAS_RAPIDFUZZ = False

# Distritos oficiais (96) + bairros de mercado mais usados em anúncios.
BAIRROS_SP: list[str] = [
    # Distritos oficiais
    "Água Rasa", "Alto de Pinheiros", "Anhanguera", "Aricanduva", "Artur Alvim", "Barra Funda",
    "Bela Vista", "Belém", "Bom Retiro", "Brás", "Brasilândia", "Butantã", "Cachoeirinha",
    "Cambuci", "Campo Belo", "Campo Grande", "Campo Limpo", "Cangaíba", "Capão Redondo",
    "Carrão", "Casa Verde", "Cidade Ademar", "Cidade Dutra", "Cidade Líder", "Cidade Tiradentes",
    "Consolação", "Cursino", "Ermelino Matarazzo", "Freguesia do Ó", "Grajaú", "Guaianases",
    "Iguatemi", "Ipiranga", "Itaim Bibi", "Itaim Paulista", "Itaquera", "Jabaquara", "Jaçanã",
    "Jaguara", "Jaguaré", "Jaraguá", "Jardim Ângela", "Jardim Helena", "Jardim Paulista",
    "Jardim São Luís", "José Bonifácio", "Lajeado", "Lapa", "Liberdade", "Limão", "Mandaqui",
    "Marsilac", "Moema", "Mooca", "Morumbi", "Pari", "Parelheiros", "Parque do Carmo",
    "Pedreira", "Penha", "Perdizes", "Perus", "Pinheiros", "Pirituba", "Ponte Rasa", "Raposo Tavares",
    "República", "Rio Pequeno", "Sacomã", "Santa Cecília", "Santana", "Santo Amaro", "São Domingos",
    "São Lucas", "São Mateus", "São Miguel Paulista", "São Rafael", "Sapopemba", "Saúde", "Sé",
    "Socorro", "Tatuapé", "Tremembé", "Tucuruvi", "Vila Andrade", "Vila Curuçá", "Vila Formosa",
    "Vila Guilherme", "Vila Jacuí", "Vila Leopoldina", "Vila Maria", "Vila Mariana", "Vila Matilde",
    "Vila Medeiros", "Vila Prudente", "Vila Sônia",
    # Bairros de mercado
    "Aclimação", "Alto da Boa Vista", "Alto da Lapa", "Alto da Mooca", "Americanópolis", "Anália Franco",
    "Bosque da Saúde", "Brooklin", "Brooklin Novo", "Brooklin Paulista", "Campo Belo", "Campos Elíseos",
    "Cerqueira César", "Chácara Flora", "Chácara Klabin", "Chácara Santo Antônio", "Cidade Jardim",
    "Cidade Monções", "Granja Julieta", "Higienópolis", "Indianópolis", "Interlagos", "Itaquera",
    "Jardim América", "Jardim Anália Franco", "Jardim da Saúde", "Jardim das Bandeiras", "Jardim Europa",
    "Jardim Guedala", "Jardim Leonor", "Jardim Luzitânia", "Jardim Marajoara", "Jardim Paulistano",
    "Jardim Prudência", "Jardim Umuarama", "Jardim Vila Mariana", "Jardins", "Lapa de Baixo",
    "Mirandópolis", "Nova Petrópolis", "Pacaembu", "Panamby", "Paraíso", "Paraíso do Morumbi",
    "Parque da Mooca", "Parque Ibirapuera", "Perdizes", "Planalto Paulista", "Pompeia", "Real Parque",
    "Santo Amaro", "Sumaré", "Sumarezinho", "Tatuapé", "Vila Alpina", "Vila Anastácio", "Vila Buarque",
    "Vila Carrão", "Vila Clementino", "Vila Congonhas", "Vila Cordeiro", "Vila Ema", "Vila Gertrudes",
    "Vila Gomes Cardim", "Vila Gumercindo", "Vila Hamburguesa", "Vila Ipojuca", "Vila Madalena",
    "Vila Mascote", "Vila Nova Conceição", "Vila Olímpia", "Vila Pompeia", "Vila Progredior",
    "Vila Regente Feijó", "Vila Romana", "Vila Santa Catarina", "Vila Suzana", "Vila Uberabinha",
    "Água Branca", "Água Fria", "Casa Verde Alta", "Imirim", "Jardim São Paulo", "Lauzane Paulista",
    "Parada Inglesa", "Vila Nova Cachoeirinha", "Vila Guilherme", "Belenzinho", "Catumbi", "Canindé",
    "Jardim Independência", "Vila Santa Clara", "Vila Zelina", "Vila Bertioga", "Jardim Avelino",
    "Alto do Ipiranga", "Vila Monumento", "Vila Dom Pedro I", "Jardim Marajoara", "Jardim Aeroporto",
    "Vila Santo Estevão", "Jardim Belcito", "Chácara Monte Alegre", "Balneário São José",
]

_ALIASES = {
    "cerqueira cesar": "Cerqueira César",
    "jardins": "Jardins",
    "jd paulista": "Jardim Paulista",
    "jd. paulista": "Jardim Paulista",
    "jd america": "Jardim América",
    "jd europa": "Jardim Europa",
    "vl mariana": "Vila Mariana",
    "vl madalena": "Vila Madalena",
    "vl olimpia": "Vila Olímpia",
    "v. olimpia": "Vila Olímpia",
    "brooklin paulista": "Brooklin",
    "brooklin novo": "Brooklin",
    "centro": "República",
    "sao paulo": None,
    "sp": None,
    "desconhecido": None,
}

STREET_PREFIXES = (
    "rua ", "r. ", "r ", "avenida ", "av. ", "av ", "alameda ", "al. ", "al ", "travessa ", "tv. ",
    "praça ", "pça ", "estrada ", "estr. ", "rodovia ", "rod. ", "largo ", "viela ", "passagem ",
)


def strip_accents(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")


def _key(text: str) -> str:
    return re.sub(r"\s+", " ", strip_accents(text).lower().strip())


_CANON_BY_KEY: dict[str, str] = {}
for _b in BAIRROS_SP:
    _CANON_BY_KEY.setdefault(_key(_b), _b)
_KEYS = list(_CANON_BY_KEY.keys())


def is_street(text: str | None) -> bool:
    if not text:
        return False
    t = _key(text)
    return t.startswith(STREET_PREFIXES) or bool(re.match(r"^(rua|av|avenida|alameda|al|r)\b", t))


def match_neighborhood(text: str | None, min_score: int = 88, fuzzy: bool = True) -> str | None:
    """Aproxima um texto livre ao nome canônico do bairro. None quando não há confiança.
    Com `fuzzy=False` só aceita nome exato ou alias (uso para distinguir cidade de bairro)."""
    if not text:
        return None
    raw = text.strip().strip(",-;/ ")
    if not raw:
        return None
    k = _key(raw)
    if k in _ALIASES:
        return _ALIASES[k]
    if k in _CANON_BY_KEY:
        return _CANON_BY_KEY[k]
    if is_street(raw) or not fuzzy:
        return None
    if _HAS_RAPIDFUZZ:
        best = process.extractOne(k, _KEYS, scorer=fuzz.WRatio, score_cutoff=min_score)
        if best:
            return _CANON_BY_KEY[best[0]]
    else:  # pragma: no cover
        cands = difflib.get_close_matches(k, _KEYS, n=1, cutoff=min_score / 100)
        if cands:
            return _CANON_BY_KEY[cands[0]]
    return None


def split_location(text: str | None) -> tuple[str | None, str | None]:
    """Separa (bairro, rua) de um texto de localização livre.

    Exemplos:
      'Rua Harmonia, Vila Madalena, São Paulo - SP' -> ('Vila Madalena', 'Rua Harmonia')
      'Pinheiros - São Paulo'                        -> ('Pinheiros', None)
      'Rua Gomes de Carvalho'                        -> (None, 'Rua Gomes de Carvalho')
    """
    if not text:
        return None, None
    parts = [p.strip() for p in re.split(r"[,\-–|/]", text) if p.strip()]
    street = None
    bairro = None
    for p in parts:
        if is_street(p) and street is None:
            street = p
            continue
        if bairro is None:
            m = match_neighborhood(p)
            if m:
                bairro = m
    if bairro is None and not street and parts:
        # Texto único que pode ser o bairro
        bairro = match_neighborhood(parts[0])
    return bairro, street
