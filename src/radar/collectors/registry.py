from ..models.source import Source
from .base import BaseCollector
from .browser_collector import HeadlessBrowserCollector
from .chavesnamao_collector import ChavesNaMaoCollector
from .fixture_source import FixtureCollector
from .generic_collector import GenericCollector
from .lopes_collector import LopesCollector


def get_collector_for_source(source: Source, use_browser: bool = False) -> BaseCollector:
    connector = (source.connector_type or "").lower()
    domain = (source.domain or "").lower()

    if use_browser or connector in ("browser", "playwright", "headless"):
        return HeadlessBrowserCollector(source)
    if connector == "lopes" or "lopes.com.br" in domain:
        return LopesCollector(source)
    if connector == "chavesnamao" or "chavesnamao.com.br" in domain:
        return ChavesNaMaoCollector(source)
    if connector == "fixture":
        return FixtureCollector(source)
    return GenericCollector(source)
