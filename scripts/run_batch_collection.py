import logging
from radar.db.engine import get_session
from radar.db.repositories import SourceRepository
from radar.models.source import SourceStatus
from radar.services.collection_service import CollectionService

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("batch_collect")

def main():
    session = get_session()
    source_repo = SourceRepository(session)
    service = CollectionService(session)

    # Fontes aprovadas (excluindo fixture de demo)
    approved_sources = [
        s for s in source_repo.list_all()
        if s.status == SourceStatus.APPROVED and s.id != 1
    ]

    print(f"=== INICIANDO COLETA EM LOTE: {len(approved_sources)} FONTES APROVADAS ===")
    
    total_found = 0
    total_created = 0
    total_updated = 0
    successful_sources = 0

    for s in approved_sources:
        print(f"\n-> Coletando da fonte #{s.id}: {s.name} ({s.domain})...")
        try:
            res = service.execute_collection(s.id, dry_run=False, triggered_by="batch_cli")
            if res.get("status") == "success":
                found = res.get("found", 0)
                created = res.get("created", 0)
                updated = res.get("updated", 0)
                total_found += found
                total_created += created
                total_updated += updated
                if created > 0 or updated > 0 or found > 0:
                    successful_sources += 1
                print(f"   ✓ Sucesso: {found} encontrados, {created} novos cadastrados, {updated} atualizados.")
            else:
                print(f"   - Concluído com aviso: {res.get('error') or res.get('summary')}")
        except Exception as e:
            print(f"   x Erro na fonte {s.name}: {e}")

    print("\n" + "=" * 60)
    print("=== RESUMO FINAL DA COLETA GENERALIZADA ===")
    print(f"Fontes processadas: {len(approved_sources)}")
    print(f"Fontes com anúncios capturados: {successful_sources}")
    print(f"Total de anúncios encontrados: {total_found}")
    print(f"Novos anúncios cadastrados: {total_created}")
    print(f"Anúncios atualizados: {total_updated}")
    print("=" * 60)

if __name__ == "__main__":
    main()
