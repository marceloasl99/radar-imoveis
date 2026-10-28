from radar.domain.policies import can_collect, check_domain_allowed
from radar.models.source import Source, SourceStatus


def test_can_collect_statuses():
    src_approved = Source(name="Fonte Aprovada", domain="exemplo.com.br", status=SourceStatus.APPROVED)
    ok, _ = can_collect(src_approved)
    assert ok is True

    src_pending = Source(name="Fonte Pendente", domain="exemplo.com.br", status=SourceStatus.PENDING_REVIEW)
    ok, reason = can_collect(src_pending)
    assert ok is False
    assert "pending_review" in reason

    src_blocked = Source(name="Fonte Bloqueada", domain="exemplo.com.br", status=SourceStatus.BLOCKED_BY_POLICY)
    ok, reason = can_collect(src_blocked)
    assert ok is False
    assert "blocked_by_policy" in reason


def test_check_domain_allowed():
    src = Source(name="Imob SP", domain="imobiliariasp.com.br", status=SourceStatus.APPROVED)
    assert check_domain_allowed("imobiliariasp.com.br", src) is True
    assert check_domain_allowed("www.imobiliariasp.com.br", src) is True
    assert check_domain_allowed("outroportal.com", src) is False
