from ..models.source import Source
from .base import BaseCollector
from .chavesnamao_collector import ChavesNaMaoCollector
from .fixture_source import FixtureCollector
from .lopes_collector import LopesCollector
from .tecimob_collector import TecimobCollector


def get_collector_for_source(source: Source) -> BaseCollector:
    connector = (source.connector_type or "").lower()
    domain = (source.domain or "").lower()

    if connector == "lopes" or "lopes.com.br" in domain:
        return LopesCollector(source)
    elif connector == "chavesnamao" or "chavesnamao.com.br" in domain:
        return ChavesNaMaoCollector(source)
    elif connector == "tecimob":
        return TecimobCollector(source)
    elif connector == "fixture":
        return FixtureCollector(source)
    elif connector == "http_html":
        # Se for http_html genérico, usa o TecimobCollector que testa os padrões das imobiliárias brasileiras
        return TecimobCollector(source)
    else:
        return FixtureCollector(source)
