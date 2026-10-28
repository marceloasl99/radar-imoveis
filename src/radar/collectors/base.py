from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from ..domain.policies import PolicyViolationError, can_collect
from ..models.search_profile import SearchProfile
from ..models.source import Source


@dataclass
class CollectionResult:
    items_found: int = 0
    items_valid: list[dict] = field(default_factory=list)
    items_rejected: list[dict] = field(default_factory=list)
    pages_visited: int = 0
    http_errors: int = 0
    parse_errors: int = 0
    error_message: str | None = None
    summary: str | None = None


class BaseCollector(ABC):
    def __init__(self, source: Source):
        self.source = source

    def check_permissions(self):
        allowed, reason = can_collect(self.source)
        if not allowed:
            raise PolicyViolationError(reason)

    @abstractmethod
    def collect(self, profile: SearchProfile | None = None, dry_run: bool = False) -> CollectionResult:
        """Executa a coleta e retorna resultados padronizados."""
