from ..models.source import Source, SourceStatus


class PolicyViolationError(Exception):
    """Lançado quando uma fonte não tem permissão para ser coletada."""


class BlockedError(Exception):
    """Lançado quando uma resposta 403, 429 ou anti-bot é detectada."""


ALLOWED_RUN_STATUSES = {SourceStatus.APPROVED}


def can_collect(source: Source) -> tuple[bool, str]:
    if source.status not in ALLOWED_RUN_STATUSES:
        return (
            False,
            f"Fonte '{source.name}' está com status '{source.status.value}'. Coleta não permitida.",
        )
    return True, "Permitido"


def check_domain_allowed(domain: str, source: Source) -> bool:
    clean_domain = domain.lower().replace("www.", "")
    source_clean = source.domain.lower().replace("www.", "")
    return clean_domain == source_clean or clean_domain.endswith(f".{source_clean}")
