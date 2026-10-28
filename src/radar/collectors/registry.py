from ..models.source import Source
from .base import BaseCollector
from .fixture_source import FixtureCollector
from .http_html import HttpHtmlCollector


def get_collector_for_source(source: Source) -> BaseCollector:
    if source.connector_type == "fixture":
        return FixtureCollector(source)
    elif source.connector_type == "http_html":
        return HttpHtmlCollector(source)
    else:
        return FixtureCollector(source)
