import tempfile
from pathlib import Path

from sqlalchemy import select

from radar.db import engine as engine_mod
from radar.db.engine import get_session, init_db
from radar.db.repositories import ListingRepository, SourceRepository
from radar.domain.scoring import rescore_all
from radar.models import Listing, ListingSnapshot
from radar.models.source import SourceStatus
from radar.services.collection_service import CollectionService
from radar.services.export_service import export_listings_to_csv
from radar.services.maintenance_service import renormalize_all


def _fresh_session(tmpdir):
    engine_mod.reset_engine()
    db_file = Path(tmpdir) / "test_radar.db"
    init_db(db_file)
    return get_session(db_file)


def test_full_pipeline_with_fixture():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        session = _fresh_session(tmpdir)
        source_repo = SourceRepository(session)
        src = source_repo.create(name="Imobiliária Demonstração SP", domain="localhost", connector_type="fixture",
                                 status=SourceStatus.APPROVED, permission_notes="Fonte autorizada de demonstração local")

        service = CollectionService(session)
        res = service.execute_collection(src.id)
        assert res["status"] == "success" and res["found"] >= 3 and res["created"] >= 3

        res2 = service.execute_collection(src.id)
        assert res2["status"] == "success" and res2["created"] == 0 and res2["updated"] >= 3

        listing_repo = ListingRepository(session)
        items, total = listing_repo.search(city="São Paulo", bedrooms_min=2)
        assert total >= 2
        for it in items:
            assert it.city == "São Paulo" and it.bedrooms >= 2
            assert it.bathrooms is None or it.bathrooms > 0  # nunca inventado
            assert it.quality_score > 0

        # Busca livre via FTS
        _, total_fts = listing_repo.search(text_query="Pinheiros")
        assert total_fts >= 1

        csv_text = export_listings_to_csv(items)
        assert "Preço (R$)" in csv_text and "Score" in csv_text

        # Pontuação roda sem erro em base pequena (sem mediana suficiente -> score nulo)
        assert rescore_all(session) >= 3
        assert renormalize_all(session) >= 3
        src = source_repo.get_by_id(src.id)
        assert src.health == "ok" and src.last_yield >= 3


def test_upsert_by_external_id_and_price_history_and_lifecycle():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        session = _fresh_session(tmpdir)
        src = SourceRepository(session).create(name="F", domain="f.com", connector_type="fixture", status=SourceStatus.APPROVED)
        repo = ListingRepository(session)
        base = dict(source_id=src.id, external_id="REO1", canonical_url="https://f.com/imovel/REO1", title="Apartamento 2 quartos",
                    operation="sale", property_type="apartamento", price=50000000, area_useful_m2=50.0, bedrooms=2,
                    neighborhood="Pinheiros", city="São Paulo", state="SP")
        a, created = repo.upsert_listing(base)
        assert created
        # Mesmo código externo com URL diferente (caso Lopes) -> atualiza, não duplica; preço muda -> snapshot
        b, created = repo.upsert_listing(dict(base, canonical_url="https://f.com/imovel/REO1/venda-apartamento", price=48000000, bedrooms=None))
        assert not created and b.id == a.id
        assert b.price == 48000000 and b.bedrooms == 2  # None não apaga valor conhecido
        assert b.canonical_url.endswith("venda-apartamento")
        snaps = session.scalars(select(ListingSnapshot).where(ListingSnapshot.listing_id == a.id)).all()
        assert len(snaps) == 2 and "Preço alterado" in snaps[-1].change_summary

        # Ciclo de vida: anúncio não visto em coletas saudáveis
        svc = CollectionService(session)
        other = repo.upsert_listing(dict(base, external_id="REO2", canonical_url="https://f.com/imovel/REO2"))[0]
        assert svc._apply_lifecycle(src.id, touched_ids={other.id}) == 0  # 1 falta
        assert svc._apply_lifecycle(src.id, touched_ids={other.id}) == 1  # 2 faltas -> possibly_inactive
        assert session.get(Listing, a.id).status == "possibly_inactive"
        assert svc._apply_lifecycle(src.id, touched_ids={other.id}) == 1  # 3 faltas -> inactive
        assert session.get(Listing, a.id).status == "inactive"
        # Reaparece -> volta a ativo
        repo.upsert_listing(base)
        assert session.get(Listing, a.id).status == "active" and session.get(Listing, a.id).missed_runs == 0


def test_migration_upgrade_on_legacy_db():
    """Banco no esquema antigo (sem colunas novas, com duplicatas) migra e limpa os dados."""
    import sqlite3

    from radar.db.migrations import upgrade

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        db_file = Path(tmpdir) / "legacy.db"
        con = sqlite3.connect(db_file)
        con.executescript("""
        CREATE TABLE sources (id INTEGER PRIMARY KEY, name VARCHAR(200), domain VARCHAR(200), connector_type VARCHAR(50),
            status VARCHAR(17), terms_url TEXT, permission_notes TEXT, policy_reviewed_at DATETIME, default_delay_seconds FLOAT,
            max_concurrency INTEGER, last_success_at DATETIME, last_error_at DATETIME, last_error_message TEXT, created_at DATETIME, updated_at DATETIME);
        CREATE TABLE search_profiles (id INTEGER PRIMARY KEY, name VARCHAR(200));
        CREATE TABLE collection_runs (id INTEGER PRIMARY KEY, source_id INTEGER, search_profile_id INTEGER, status VARCHAR(9),
            started_at DATETIME, finished_at DATETIME, pages_visited INTEGER, items_found INTEGER, items_created INTEGER,
            items_updated INTEGER, items_rejected INTEGER, http_errors INTEGER, parse_errors INTEGER, summary TEXT, error_message TEXT, triggered_by VARCHAR(50));
        CREATE TABLE listings (id INTEGER PRIMARY KEY, source_id INTEGER, external_id VARCHAR(200), canonical_url TEXT, title VARCHAR(500),
            description_excerpt TEXT, operation VARCHAR(50), property_type VARCHAR(100), price INTEGER, rent_price INTEGER, condo_fee INTEGER,
            property_tax INTEGER, price_per_m2 INTEGER, area_useful_m2 FLOAT, area_total_m2 FLOAT, bedrooms INTEGER, bathrooms INTEGER,
            parking_spaces INTEGER, state VARCHAR(50), city VARCHAR(100), neighborhood VARCHAR(200), address_public VARCHAR(500),
            status VARCHAR(50), published_at DATETIME, first_seen_at DATETIME, last_seen_at DATETIME, data_completeness FLOAT,
            content_hash VARCHAR(64), created_at DATETIME, updated_at DATETIME);
        CREATE TABLE listing_snapshots (id INTEGER PRIMARY KEY, listing_id INTEGER, collection_run_id INTEGER, observed_at DATETIME,
            price INTEGER, rent_price INTEGER, condo_fee INTEGER, property_tax INTEGER, status_observed VARCHAR(50), content_hash VARCHAR(64), change_summary TEXT);
        INSERT INTO sources (id,name,domain,connector_type,status) VALUES (1,'Lopes','lopes.com.br','lopes','APPROVED');
        INSERT INTO listings (id,source_id,external_id,canonical_url,title,operation,property_type,price,area_useful_m2,bedrooms,bathrooms,neighborhood,status,first_seen_at,last_seen_at,published_at)
          VALUES (1,1,'REO1','https://www.lopes.com.br/imovel/REO1/','Imóvel em Pinheiros','sale','apartamento',50000000,50,2,2,'Rua Harmonia','active','2026-10-28 10:00:00','2026-10-28 10:00:00','2026-10-28 10:00:00'),
                 (2,1,'REO1','https://www.lopes.com.br/imovel/REO1/venda-apartamento','Imóvel em Pinheiros','sale','apartamento',50000000,50,2,2,'Pinheiros','active','2026-10-28 11:00:00','2026-10-28 11:00:00','2026-10-28 11:00:00');
        INSERT INTO listing_snapshots (listing_id, observed_at, price) VALUES (1,'2026-10-28 10:00:00',50000000),(2,'2026-10-28 11:00:00',50000000);
        INSERT INTO collection_runs (id, source_id, status, started_at) VALUES (1,1,'RUNNING','2026-10-01 10:00:00');
        """)
        con.commit()
        con.close()

        engine_mod.reset_engine()
        upgrade(db_file)
        con = sqlite3.connect(db_file)
        assert con.execute("select count(*) from listings").fetchone()[0] == 1
        row = con.execute("select id, bathrooms, street, neighborhood, published_at from listings").fetchone()
        assert row[0] == 2 and row[1] is None and row[4] is None
        assert con.execute("select count(*) from listing_snapshots where listing_id=2").fetchone()[0] == 2
        assert con.execute("select status from collection_runs").fetchone()[0] == "FAILED"
        assert con.execute("select count(*) from listings_fts").fetchone()[0] == 1
        assert con.execute("select version_num from alembic_version").fetchone()[0] == "0003_usability"
        con.close()
