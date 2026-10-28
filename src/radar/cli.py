import sys

import click

from .db.engine import get_session, init_db
from .db.repositories import CollectionRunRepository, ListingRepository, SourceRepository
from .logging_config import setup_logging
from .models.source import SourceStatus
from .services.collection_service import CollectionService
from .settings import settings


@click.group()
def main():
    """Radar Imobiliário — Coletor e Monitor Local de Imóveis"""
    setup_logging()


@main.group()
def db():
    """Gerenciamento de banco de dados"""


@db.command("init")
def db_init():
    """Inicializa as tabelas do banco SQLite com modo WAL"""
    init_db()
    click.echo(f"✓ Banco SQLite inicializado com sucesso em: {settings.db_path}")


@main.group()
def sources():
    """Gerenciamento de fontes e políticas de conformidade"""


@sources.command("list")
def sources_list():
    """Lista todas as fontes cadastradas e seus estados de conformidade"""
    session = get_session()
    repo = SourceRepository(session)
    items = repo.list_all()
    if not items:
        click.echo("Nenhuma fonte cadastrada.")
        return

    click.echo(f"{'ID':<4} {'Nome':<25} {'Domínio':<25} {'Tipo':<12} {'Status':<18}")
    click.echo("-" * 88)
    for s in items:
        status_color = "green" if s.status == SourceStatus.APPROVED else "yellow"
        if s.status in (SourceStatus.BLOCKED_BY_POLICY, SourceStatus.BROKEN):
            status_color = "red"
        status_text = click.style(s.status.value, fg=status_color)
        click.echo(f"{s.id:<4} {s.name:<25} {s.domain:<25} {s.connector_type:<12} {status_text:<18}")


@sources.command("add")
@click.option("--name", required=True, help="Nome da fonte")
@click.option("--domain", required=True, help="Domínio base")
@click.option("--type", "connector_type", default="fixture", help="Tipo: fixture, http_html")
@click.option("--terms-url", default=None, help="URL dos termos de uso")
@click.option("--notes", default=None, help="Notas de permissão")
def sources_add(name, domain, connector_type, terms_url, notes):
    """Cadastra uma nova fonte com status inicial 'pending_review'"""
    session = get_session()
    repo = SourceRepository(session)
    existing = repo.get_by_name(name)
    if existing:
        click.echo(f"Erro: Fonte '{name}' já existe.")
        sys.exit(1)

    source = repo.create(
        name=name,
        domain=domain,
        connector_type=connector_type,
        status=SourceStatus.PENDING_REVIEW,
        terms_url=terms_url,
        permission_notes=notes,
    )
    click.echo(f"✓ Fonte '{source.name}' cadastrada com status 'pending_review' (ID: {source.id})")


@sources.command("approve")
@click.option("--id", "source_id", type=int, required=True, help="ID da fonte")
@click.option("--notes", required=True, help="Justificativa da aprovação / termos verificados")
def sources_approve(source_id, notes):
    """Aprova explicitamente uma fonte após revisão técnica e legal"""
    session = get_session()
    repo = SourceRepository(session)
    source = repo.update_status(source_id, SourceStatus.APPROVED, notes)
    if not source:
        click.echo(f"Erro: Fonte {source_id} não encontrada.")
        sys.exit(1)
    click.echo(f"✓ Fonte '{source.name}' aprovada para coleta. Notas: {notes}")


@main.command("collect")
@click.option("--source", "source_id", type=int, default=None, help="ID da fonte")
@click.option("--dry-run", is_flag=True, help="Executa sem persistir resultados no banco")
def collect_command(source_id, dry_run):
    """Executa a coleta de dados de uma fonte aprovada"""
    session = get_session()
    service = CollectionService(session)
    source_repo = SourceRepository(session)

    if source_id is None:
        # Pega a primeira fonte aprovada
        approved = [s for s in source_repo.list_all() if s.status == SourceStatus.APPROVED]
        if not approved:
            click.echo("Nenhuma fonte com status 'approved' disponível para coleta.")
            sys.exit(1)
        source_id = approved[0].id

    source = source_repo.get_by_id(source_id)
    click.echo(f"Iniciando coleta para fonte '{source.name}' (dry-run={dry_run})...")
    result = service.execute_collection(source_id, dry_run=dry_run, triggered_by="cli")
    click.echo(f"Resultado: {result}")


@main.command("runs")
def runs_list():
    """Lista as execuções de coleta recentes"""
    session = get_session()
    repo = CollectionRunRepository(session)
    runs = repo.list_recent(limit=20)
    if not runs:
        click.echo("Nenhuma execução registrada.")
        return

    click.echo(f"{'ID':<4} {'Fonte ID':<10} {'Status':<10} {'Início':<20} {'Criados':<8} {'Atualizados':<12}")
    click.echo("-" * 70)
    for r in runs:
        start_str = r.started_at.strftime("%Y-%m-%d %H:%M:%S")
        click.echo(f"{r.id:<4} {r.source_id:<10} {r.status.value:<10} {start_str:<20} {r.items_created:<8} {r.items_updated:<12}")


@main.command("healthcheck")
def healthcheck():
    """Verifica integridade do banco e configurações"""
    try:
        session = get_session()
        listing_repo = ListingRepository(session)
        source_repo = SourceRepository(session)
        sources_count = len(source_repo.list_all())
        listings_count = listing_repo.count_total()
        click.echo("✓ Banco de dados SQLite operacional")
        click.echo(f"✓ Total de fontes cadastradas: {sources_count}")
        click.echo(f"✓ Total de anúncios armazenados: {listings_count}")
        click.echo(f"✓ Caminho do banco: {settings.db_path}")
        click.echo("Status do sistema: OK")
    except Exception as e:
        click.echo(f"✗ Falha no healthcheck: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
