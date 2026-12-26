"""Testes de integração para marcações, regiões, buscas salvas, alertas no app, filtro geográfico e importação CSV."""

import json
import tempfile
from datetime import timedelta
from pathlib import Path

from radar.db.engine import get_session, init_db, reset_engine
from radar.db.repositories import ListingRepository, SourceRepository
from radar.models import SourceStatus, utcnow
from radar.services import user_service as us
from radar.services.alert_service import run_alerts
from radar.services.import_service import (
    guess_mapping,
    import_items,
    load_demo,
    rows_to_items,
)


def _fresh_session(tmpdir: str):
    reset_engine()
    db_path = Path(tmpdir) / "test.db"
    init_db(db_path)
    return get_session(db_path)


def test_marks_regions_searches_and_alerts():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        session = _fresh_session(tmpdir)
        try:
            src = SourceRepository(session).create(
                name="Fonte Teste", domain="teste.local", connector_type="fixture", status=SourceStatus.APPROVED,
            )
            repo = ListingRepository(session)
            lst, created = repo.upsert_listing({
                "source_id": src.id,
                "canonical_url": "https://teste.local/1",
                "title": "Apto 2 quartos em Pinheiros",
                "operation": "sale",
                "property_type": "apartamento",
                "price": 80000000,
                "area_useful_m2": 70.0,
                "price_per_m2": 1142857,
                "bedrooms": 2,
                "neighborhood": "Pinheiros",
                "latitude": -23.565,
                "longitude": -46.690,
                "quality_score": 0.9,
            })
            assert created is True

            # Região que inclui o imóvel
            gj = json.dumps({
                "type": "Polygon",
                "coordinates": [[
                    [-46.71, -23.58], [-46.67, -23.58], [-46.67, -23.55], [-46.71, -23.55], [-46.71, -23.58],
                ]],
            })
            region = us.save_region(session, "Pinheiros Oeste", gj)
            items, total = repo.search(region_geojson=region.geojson, include_approx=False)
            assert total == 1 and items[0].id == lst.id

            # Segundo imóvel ativo na mesma região para o alerta de busca salva
            lst2, _ = repo.upsert_listing({
                "source_id": src.id,
                "canonical_url": "https://teste.local/2",
                "title": "Apto 3 quartos em Pinheiros",
                "operation": "sale",
                "property_type": "apartamento",
                "price": 120000000,
                "area_useful_m2": 95.0,
                "price_per_m2": 1263157,
                "bedrooms": 3,
                "neighborhood": "Pinheiros",
                "latitude": -23.566,
                "longitude": -46.691,
                "quality_score": 0.9,
            })

            # Busca salva com alerta retroativo no passado para capturar os imóveis criados
            ss = us.save_search(session, "Pinheiros 2q", {
                "op": "Venda", "bairros": ["Pinheiros"], "qto": 2, "region_id": region.id,
            })
            ss.last_alert_at = utcnow() - timedelta(hours=1)
            lst.first_seen_at = utcnow()
            lst2.first_seen_at = utcnow()
            session.commit()

            # Marcação e alteração de preço + inativação
            mark = us.set_mark(session, lst.id, "interested", note="Bom potencial", tags="metrô, varanda")
            mark.created_at = utcnow() - timedelta(hours=2)
            mark.last_notified_at = utcnow() - timedelta(hours=1)
            session.commit()

            repo.upsert_listing({
                "source_id": src.id,
                "canonical_url": "https://teste.local/1",
                "operation": "sale",
                "price": 75000000,
                "price_per_m2": 1071428,
            })
            lst.status = "possibly_inactive"
            session.commit()

            res = run_alerts(session)
            assert res["searches"] == 1
            assert res["marked"] == 2  # 1 queda de preço + 1 possível inativação

            notes = us.list_notifications(session)
            kinds = {n.kind for n in notes}
            assert kinds == {"new_in_search", "price_drop", "inactive"}
            assert us.unread_count(session) == 3

            # Não repete notificações ao rodar novamente
            res2 = run_alerts(session)
            assert res2 == {"searches": 0, "marked": 0}

            us.mark_all_read(session)
            assert us.unread_count(session) == 0

            # Filtro exclude_discarded (lst2 continua visível; lst está descartado)
            us.set_mark(session, lst.id, "discarded")
            items_excl, total_excl = repo.search(status=None, exclude_discarded=True)
            assert total_excl == 1 and items_excl[0].id == lst2.id
        finally:
            session.close()


def test_import_csv_mapping_and_demo():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        session = _fresh_session(tmpdir)
        try:
            src = SourceRepository(session).create(
                name="Import Teste", domain="local", connector_type="manual", status=SourceStatus.PAUSED,
            )
            rows = [
                {"Título": "Apto em Moema", "Preço": "R$ 950.000", "Área": "80 m²", "Bairro": "Moema", "Quartos": "2"},
                {"Título": "Inválido sem preço nem área", "Preço": "", "Área": "", "Bairro": "Moema", "Quartos": ""},
            ]
            mapping = guess_mapping(list(rows[0].keys()))
            assert mapping["title"] == "Título" and mapping["price"] == "Preço" and mapping["neighborhood"] == "Bairro"
            items, rejected = rows_to_items(rows, mapping, src.id, "sale")
            assert len(items) == 1 and rejected == 1
            created, updated = import_items(session, items)
            assert (created, updated) == (1, 0)
            created2, updated2 = import_items(session, items)
            assert (created2, updated2) == (0, 1)

            n = load_demo(session, n=40, seed=1)
            assert n == 40
            assert ListingRepository(session).count_total("active") >= 40
        finally:
            session.close()
