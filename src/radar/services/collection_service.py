import logging

from sqlalchemy.orm import Session

from ..collectors.registry import get_collector_for_source
from ..db.repositories import CollectionRunRepository, ListingRepository, SourceRepository
from ..domain.policies import BlockedError, PolicyViolationError
from ..models import RunStatus, SourceStatus

logger = logging.getLogger(__name__)


class CollectionService:
    def __init__(self, session: Session):
        self.session = session
        self.source_repo = SourceRepository(session)
        self.run_repo = CollectionRunRepository(session)
        self.listing_repo = ListingRepository(session)

    def execute_collection(
        self,
        source_id: int,
        search_profile_id: int | None = None,
        dry_run: bool = False,
        triggered_by: str = "manual",
    ) -> dict:
        source = self.source_repo.get_by_id(source_id)
        if not source:
            raise ValueError(f"Fonte {source_id} não encontrada.")

        run = self.run_repo.create_run(source.id, search_profile_id, triggered_by=triggered_by)

        try:
            collector = get_collector_for_source(source)
            result = collector.collect(dry_run=dry_run)

            created_count = 0
            updated_count = 0

            if not dry_run:
                for item_data in result.items_valid:
                    _, is_created = self.listing_repo.upsert_listing(item_data, run_id=run.id)
                    if is_created:
                        created_count += 1
                    else:
                        updated_count += 1

                source.last_success_at = run.started_at
                self.session.commit()

            self.run_repo.finish_run(
                run_id=run.id,
                status=RunStatus.SUCCESS,
                pages=result.pages_visited,
                found=result.items_found,
                created=created_count,
                updated=updated_count,
                rejected=len(result.items_rejected),
                http_errors=result.http_errors,
                parse_errors=result.parse_errors,
                summary=result.summary,
            )

            return {
                "status": "success",
                "run_id": run.id,
                "found": result.items_found,
                "created": created_count,
                "updated": updated_count,
                "rejected": len(result.items_rejected),
                "summary": result.summary,
            }

        except (PolicyViolationError, BlockedError) as e:
            logger.warning("Execução impedida por política ou bloqueio: %s", e)
            source.status = SourceStatus.BLOCKED_BY_POLICY
            source.last_error_message = str(e)
            self.session.commit()

            self.run_repo.finish_run(
                run_id=run.id,
                status=RunStatus.FAILED,
                error_message=str(e),
                summary="Interrompido por política de conformidade ou bloqueio.",
            )
            return {"status": "blocked", "error": str(e)}

        except Exception as e:
            logger.error("Erro inesperado durante a coleta: %s", e, exc_info=True)
            source.last_error_message = str(e)
            self.session.commit()

            self.run_repo.finish_run(
                run_id=run.id,
                status=RunStatus.FAILED,
                error_message=str(e),
                summary="Falha durante a extração.",
            )
            return {"status": "error", "error": str(e)}
