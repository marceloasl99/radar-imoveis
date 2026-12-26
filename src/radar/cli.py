import sys
from datetime import timedelta

import click

from .db.engine import get_session, init_db
from .db.repositories import CollectionRunRepository, ListingRepository, SourceRepository
from .logging_config import setup_logging
from .models import utcnow
from .models.base import as_utc
from .models.source import SourceStatus
from .services.collection_service import CollectionService
from .settings import settings


@click.group()
def main():
    """Radar Imobiliário — Coletor e Monitor Local de Imóveis"""
    setup_logging()


# ----------------------------------------------------------------------------- db
@main.group()
def db():
    """Gerenciamento de banco de dados"""


@db.command("init")
def db_init():
    """Cria as tabelas em um banco novo (desenvolvimento/testes)."""
    init_db()
    click.echo(f"✓ Banco SQLite inicializado em: {settings.db_path}")


@db.command("upgrade")
def db_upgrade():
    """Aplica as migrações Alembic pendentes (uso em produção)."""
    from .db.migrations import upgrade

    rev = upgrade()
    click.echo(f"✓ Migrações aplicadas (revisão: {rev}) em {settings.db_path}")


# ------------------------------------------------------------------------ sources
@main.group()
def sources():
    """Gerenciamento de fontes e políticas de conformidade"""


@sources.command("list")
def sources_list():
    """Lista fontes, estado de conformidade e saúde da coleta"""
    session = get_session()
    items = SourceRepository(session).list_all()
    if not items:
        click.echo("Nenhuma fonte cadastrada.")
        return
    click.echo(f"{'ID':<4} {'Nome':<30} {'Domínio':<28} {'Status':<18} {'Saúde':<8} {'Últ.rend.':<9}")
    click.echo("-" * 100)
    for s in items:
        color = "green" if s.status == SourceStatus.APPROVED else "yellow"
        if s.status in (SourceStatus.BLOCKED_BY_POLICY, SourceStatus.BROKEN):
            color = "red"
        st = click.style(f"{s.status.value:<18}", fg=color)
        click.echo(f"{s.id:<4} {s.name[:29]:<30} {s.domain[:27]:<28} {st} {s.health:<8} {s.last_yield:<9}")


@sources.command("add")
@click.option("--name", required=True, help="Nome da fonte")
@click.option("--domain", required=True, help="Domínio base")
@click.option("--type", "connector_type", default="http_html", help="Tipo: http_html, lopes, chavesnamao, browser, fixture")
@click.option("--terms-url", default=None, help="URL dos termos de uso")
@click.option("--notes", default=None, help="Notas de permissão")
def sources_add(name, domain, connector_type, terms_url, notes):
    """Cadastra uma nova fonte com status inicial 'pending_review'"""
    session = get_session()
    repo = SourceRepository(session)
    if repo.get_by_name(name):
        click.echo(f"Erro: Fonte '{name}' já existe.")
        sys.exit(1)
    source = repo.create(name=name, domain=domain, connector_type=connector_type,
                         status=SourceStatus.PENDING_REVIEW, terms_url=terms_url, permission_notes=notes)
    click.echo(f"✓ Fonte '{source.name}' cadastrada com status 'pending_review' (ID: {source.id})")


@sources.command("approve")
@click.option("--id", "source_id", type=int, required=True, help="ID da fonte")
@click.option("--notes", required=True, help="Justificativa da aprovação / termos verificados")
def sources_approve(source_id, notes):
    """Aprova explicitamente uma fonte após revisão técnica e legal"""
    session = get_session()
    source = SourceRepository(session).update_status(source_id, SourceStatus.APPROVED, notes)
    if not source:
        click.echo(f"Erro: Fonte {source_id} não encontrada.")
        sys.exit(1)
    source.policy_reviewed_at = utcnow()
    session.commit()
    click.echo(f"✓ Fonte '{source.name}' aprovada para coleta.")


@sources.command("pause")
@click.option("--id", "source_id", type=int, required=True)
@click.option("--notes", default=None)
def sources_pause(source_id, notes):
    """Pausa uma fonte (não será coletada até nova aprovação)"""
    session = get_session()
    source = SourceRepository(session).update_status(source_id, SourceStatus.PAUSED, notes)
    click.echo(f"✓ Fonte '{source.name}' pausada." if source else "Fonte não encontrada.")


# -------------------------------------------------------------------------- collect
@main.command("collect")
@click.option("--source", "source_id", type=int, default=None, help="ID da fonte específica")
@click.option("--all", "collect_all", is_flag=True, help="Varre todas as fontes aprovadas (mais produtivas primeiro)")
@click.option("--browser", is_flag=True, help="Usa o navegador oculto Chromium")
@click.option("--limit", type=int, default=100, help="Máximo de fontes ao usar --all")
@click.option("--max-pages", type=int, default=None, help="Páginas por consulta (sobrepõe a configuração)")
@click.option("--skip-recent-hours", type=float, default=0, help="Pula fontes coletadas com sucesso há menos de N horas")
@click.option("--skip-empty", type=int, default=0, help="Pula fontes com N ou mais execuções vazias consecutivas")
@click.option("--no-post", is_flag=True, help="Não executa pontuação/limpeza ao final")
@click.option("--dry-run", is_flag=True, help="Executa sem persistir resultados no banco")
def collect_command(source_id, collect_all, browser, limit, max_pages, skip_recent_hours, skip_empty, no_post, dry_run):
    """Executa a coleta de uma fonte ou de todas as aprovadas"""
    session = get_session()
    service = CollectionService(session)
    source_repo = SourceRepository(session)

    if source_id is not None:
        s = source_repo.get_by_id(source_id)
        if not s:
            click.echo(f"Erro: Fonte {source_id} não encontrada.")
            sys.exit(1)
        targets = [s]
    else:
        targets = source_repo.list_approved_by_priority()
        if not collect_all:
            targets = targets[:1]
        if skip_recent_hours:
            cutoff = utcnow() - timedelta(hours=skip_recent_hours)
            targets = [t for t in targets if not t.last_success_at or as_utc(t.last_success_at) < cutoff]
        if skip_empty:
            targets = [t for t in targets if (t.consecutive_empty_runs or 0) < skip_empty]
        targets = targets[:limit]
        if not targets:
            click.echo("Nenhuma fonte aprovada elegível.")
            sys.exit(0)

    click.echo(f"Iniciando coleta em {len(targets)} fonte(s) | Browser: {browser} | Dry-run: {dry_run}")
    click.echo("=" * 70)
    totals = {"created": 0, "updated": 0, "found": 0, "inactivated": 0, "duplicates": 0}
    for idx, s in enumerate(targets, 1):
        click.echo(f"[{idx}/{len(targets)}] {s.name} ({s.domain})")
        try:
            res = service.execute_collection(s.id, dry_run=dry_run, triggered_by="cli", use_browser=browser,
                                             max_pages=max_pages, log_callback=lambda m: click.echo(f"   ↳ {m}"))
            for k in totals:
                totals[k] += res.get(k, 0) or 0
            if res.get("status") in ("success", "partial"):
                click.echo(f"   ✓ {res['created']} novos, {res['updated']} atualizados, {res['found']} analisados [{res['status']}]")
            else:
                click.echo(f"   ✗ {res.get('status')}: {res.get('error')}")
        except Exception as err:
            click.echo(f"   ✗ Erro: {err}")
    click.echo("=" * 70)
    click.echo(f"Varredura finalizada: {totals['created']} novos, {totals['updated']} atualizados, "
               f"{totals['inactivated']} inativados, {totals['duplicates']} duplicatas entre fontes.")
    if not dry_run and not no_post:
        from .services.maintenance_service import run_post_collection

        run_post_collection(session, log=lambda m: click.echo(m))
        from .services.alert_service import run_alerts

        res = run_alerts(session)
        click.echo(f"Alertas: {res['searches']} de buscas salvas, {res['marked']} de imóveis marcados")


@main.command("enrich")
@click.option("--limit", type=int, default=None, help="Páginas de detalhe a visitar")
@click.option("--source", "source_id", type=int, default=None)
def enrich_command(limit, source_id):
    """Visita páginas de detalhe para completar campos ausentes (JSON-LD/meta)"""
    from .services.enrichment_service import enrich_listings

    session = get_session()
    stats = enrich_listings(session, limit=limit, source_id=source_id, log=lambda m: click.echo(m))
    click.echo(f"✓ Enriquecimento: {stats['visited']} visitados, {stats['improved']} melhorados, {stats['errors']} erros")


@main.command("maintain")
@click.option("--renormalize", is_flag=True, help="Reaplica normalização de bairro/tipo/título/qualidade a todos os anúncios")
@click.option("--dedup", is_flag=True, help="Procura duplicatas entre fontes em toda a base")
@click.option("--score", is_flag=True, help="Recalcula o score de oportunidade")
@click.option("--all", "do_all", is_flag=True, help="Executa todas as rotinas")
def maintain_command(renormalize, dedup, score, do_all):
    """Rotinas de manutenção da base (normalização, duplicatas, pontuação)"""
    from .services.maintenance_service import dedup_all, renormalize_all, run_post_collection

    session = get_session()
    if renormalize or do_all:
        n = renormalize_all(session, log=lambda m: click.echo(m))
        click.echo(f"✓ {n} anúncios renormalizados")
    if dedup or do_all:
        n = dedup_all(session, log=lambda m: click.echo(m))
        click.echo(f"✓ {n} novos pares de duplicatas")
    if score or do_all or not (renormalize or dedup):
        res = run_post_collection(session, log=lambda m: click.echo(m))
        click.echo(f"✓ Pontuação concluída: {res}")


@main.command("runs")
@click.option("--limit", type=int, default=20)
def runs_list(limit):
    """Lista as execuções de coleta recentes"""
    session = get_session()
    runs = CollectionRunRepository(session).list_recent(limit=limit)
    if not runs:
        click.echo("Nenhuma execução registrada.")
        return
    click.echo(f"{'ID':<5} {'Fonte':<6} {'Status':<9} {'Início':<20} {'Achados':<8} {'Novos':<7} {'Atual.':<7} {'Inat.':<6}")
    click.echo("-" * 80)
    for r in runs:
        click.echo(f"{r.id:<5} {r.source_id:<6} {r.status.value:<9} {r.started_at.strftime('%Y-%m-%d %H:%M:%S'):<20} "
                   f"{r.items_found:<8} {r.items_created:<7} {r.items_updated:<7} {r.items_inactivated:<6}")


@main.command("healthcheck")
def healthcheck():
    """Verifica integridade do banco e configurações"""
    try:
        session = get_session()
        listing_repo = ListingRepository(session)
        sources_count = len(SourceRepository(session).list_all())
        active = listing_repo.count_total("active")
        total = listing_repo.count_total(None)
        click.echo("✓ Banco de dados SQLite operacional")
        click.echo(f"✓ Fontes cadastradas: {sources_count}")
        click.echo(f"✓ Anúncios ativos: {active} (total incluindo inativos: {total})")
        flags = listing_repo.quality_flag_counts()
        if flags:
            click.echo("✓ Alertas de qualidade: " + ", ".join(f"{k}={v}" for k, v in list(flags.items())[:6]))
        click.echo(f"✓ Caminho do banco: {settings.db_path}")
        click.echo("Status do sistema: OK")
    except Exception as e:
        click.echo(f"✗ Falha no healthcheck: {e}")
        sys.exit(1)


@main.group()
def alerts():
    """Alertas dentro do app"""


@alerts.command("run")
def alerts_run():
    """Gera notificações: novos imóveis em buscas salvas, quedas de preço e anúncios fora do ar"""
    from .services.alert_service import run_alerts

    res = run_alerts(get_session())
    click.echo(f"✓ Alertas gerados: {res['searches']} de buscas salvas, {res['marked']} de imóveis marcados")


@main.command("demo")
@click.option("--n", type=int, default=600, help="Quantidade de anúncios fictícios")
def demo_command(n):
    """Cria um banco com anúncios fictícios para testar o app (sem coletar da internet)"""
    from .db.migrations import upgrade
    from .services.import_service import load_demo
    from .services.maintenance_service import dedup_all, run_post_collection

    upgrade()
    session = get_session()
    total = load_demo(session, n=n)
    dedup_all(session)
    run_post_collection(session)
    click.echo(f"✓ {total} anúncios fictícios carregados em {settings.db_path}")
    click.echo("Abra o painel com: radar dashboard")


@main.command("dashboard")
@click.option("--port", type=int, default=8501)
@click.option("--no-browser", is_flag=True)
def dashboard_command(port, no_browser):
    """Inicia o painel web (Streamlit)"""
    import subprocess
    from pathlib import Path

    app = Path(__file__).parent / "dashboard" / "app.py"
    cmd = [sys.executable, "-m", "streamlit", "run", str(app), "--server.port", str(port)]
    if no_browser:
        cmd += ["--server.headless", "true"]
    sys.exit(subprocess.call(cmd))


if __name__ == "__main__":
    main()
