import tempfile
from pathlib import Path

from radar.db.engine import get_session, init_db
from radar.db.repositories import ListingRepository, SourceRepository
from radar.models.source import SourceStatus
from radar.services.collection_service import CollectionService
from radar.services.export_service import export_listings_to_csv


def test_full_pipeline_with_fixture():
    with tempfile.TemporaryDirectory() as tmpdir:
        db_file = Path(tmpdir) / "test_radar.db"
        init_db(db_file)
        session = get_session(db_file)

        # 1. Cadastra e aprova fonte de demonstração
        source_repo = SourceRepository(session)
        src = source_repo.create(
            name="Imobiliária Demonstração SP",
            domain="localhost",
            connector_type="fixture",
            status=SourceStatus.APPROVED,
            permission_notes="Fonte autorizada de demonstração local",
        )

        # 2. Executa coleta
        service = CollectionService(session)
        res = service.execute_collection(src.id)
        assert res["status"] == "success"
        assert res["found"] >= 3
        assert res["created"] >= 3

        # 3. Verifica idempotência (segunda coleta não duplica anúncios)
        res2 = service.execute_collection(src.id)
        assert res2["status"] == "success"
        assert res2["created"] == 0
        assert res2["updated"] >= 3

        # 4. Busca e filtros
        listing_repo = ListingRepository(session)
        items, total = listing_repo.search(city="São Paulo", bedrooms_min=2)
        assert total >= 2
        for it in items:
            assert it.city == "São Paulo"
            assert it.bedrooms >= 2

        # 5. Exportação segura CSV
        csv_text = export_listings_to_csv(items)
        assert "Preço (R$)" in csv_text
        assert "Pinheiros" in csv_text or "Moema" in csv_text
