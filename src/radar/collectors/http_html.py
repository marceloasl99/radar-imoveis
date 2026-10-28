import logging
import time

import httpx

from ..domain.policies import BlockedError
from .base import BaseCollector, CollectionResult

logger = logging.getLogger(__name__)


class HttpHtmlCollector(BaseCollector):
    """
    Coletor genérico para páginas HTML estáticas de fontes expressamente autorizadas.
    Usa HTTPX com delays conservadores e sem técnicas stealth de evasão de bloqueio.
    """

    def fetch_url(self, url: str) -> str:
        headers = {
            "User-Agent": "RadarImobiliario/1.0 (+http://10.0.0.120/radar; contato tecnico institucional)",
            "Accept": "text/html,application/xhtml+xml",
        }
        time.sleep(self.source.default_delay_seconds)
        try:
            with httpx.Client(timeout=15.0, follow_redirects=True, headers=headers) as client:
                resp = client.get(url)
                if resp.status_code in (403, 429):
                    logger.warning("Bloqueio recebido HTTP %s para %s", resp.status_code, url)
                    raise BlockedError(f"Acesso suspenso: recebido HTTP {resp.status_code} na fonte {self.source.name}")
                resp.raise_for_status()
                return resp.text
        except httpx.HTTPStatusError as e:
            if e.response.status_code in (403, 429):
                raise BlockedError(f"Bloqueio detectado HTTP {e.response.status_code}") from e
            raise

    def collect(self, profile=None, dry_run: bool = False) -> CollectionResult:
        self.check_permissions()
        result = CollectionResult()
        # Implementação extensível para fontes reais com seletores cadastrados
        return result
