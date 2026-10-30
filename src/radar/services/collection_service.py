import inspect
import logging

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..collectors.registry import get_collector_for_source
from ..db.repositories import CollectionRunRepository, ListingRepository, SourceRepository
from ..domain.deduplication import detect_for_listings
from ..domain.policies import BlockedError, PolicyViolationError
from ..models import Listing, RunStatus, SourceHealth, SourceStatus, utcnow
from ..settings import settings

logger = logging.getLogger(__name__)


class CollectionService:
    def __init__(self, session: Session):
        self.session = session
        self.source_repo = SourceRepository(session)
        self.run_repo = CollectionRunRepository(session)
        self.listing_repo = ListingRepository(session)

    # ------------------------------------------------------------------ util
    def _persist_batch(self, items: list[dict], run_id: int, counters: dict, touched_ids: set[int], new_ids: list[int]):
        for item_data in items:
            try:
                listing, created = self.listing_repo.upsert_listing(item_data, run_id=run_id, commit=False)
            except Exception as e:  # um item ruim não derruba o lote
                self.session.rollback()
                counters["rejected"] += 1
                logger.debug("Falha ao persistir %s: %s", item_data.get("canonical_url"), e)
                continue
            touched_ids.add(listing.id)
            if created:
                counters["created"] += 1
                new_ids.append(listing.id)
            else:
                counters["updated"] += 1
        self.session.commit()

    def _apply_lifecycle(self, source_id: int, touched_ids: set[int]) -> int:
        """Anúncios da fonte não vistos nesta coleta saudável acumulam faltas e mudam de status."""
        stmt = select(Listing).where(Listing.source_id == source_id, Listing.status != "inactive")
        changed = 0
        for lst in self.session.scalars(stmt).all():
            if lst.id in touched_ids:
                continue
            lst.missed_runs = (lst.missed_runs or 0) + 1
            if lst.missed_runs >= settings.missed_runs_inactive:
                if lst.status != "inactive":
                    lst.status = "inactive"
                    changed += 1
            elif lst.missed_runs >= settings.missed_runs_possibly_inactive and lst.status == "active":
                lst.status = "possibly_inactive"
                changed += 1
        self.session.commit()
        return changed

    def _update_health(self, source, found: int, valid: int, failed: bool = False):
        if failed:
            source.health = SourceHealth.ERROR.value
            source.last_error_at = utcnow()
            return
        prev = self.run_repo.previous_yields(source.id, limit=5)
        avg_prev = (sum(prev) / len(prev)) if prev else 0
        if valid == 0:
            source.consecutive_empty_runs = (source.consecutive_empty_runs or 0) + 1
            source.health = SourceHealth.EMPTY.value
        else:
            source.consecutive_empty_runs = 0
            source.health = SourceHealth.LOW.value if (avg_prev and valid < 0.5 * avg_prev) else SourceHealth.OK.value
        source.last_yield = valid

    # ------------------------------------------------------------------ main
    def execute_collection(
        self,
        source_id: int,
        search_profile_id: int | None = None,
        dry_run: bool = False,
        triggered_by: str = "manual",
        use_browser: bool = False,
        max_pages: int | None = None,
        log_callback=None,
    ) -> dict:
        source = self.source_repo.get_by_id(source_id)
        if not source:
            raise ValueError(f"Fonte {source_id} não encontrada.")

        run = self.run_repo.create_run(source.id, search_profile_id, triggered_by=triggered_by)
        counters = {"created": 0, "updated": 0, "rejected": 0}
        touched: set[int] = set()
        new_ids: list[int] = []

        def on_batch(items: list[dict]):
            if not dry_run:
                self._persist_batch(items, run.id, counters, touched, new_ids)

        try:
            collector = get_collector_for_source(source, use_browser=use_browser)
            sig = inspect.signature(collector.collect)
            kwargs = {"dry_run": dry_run}
            if "log_callback" in sig.parameters:
                kwargs["log_callback"] = log_callback
            if "on_batch" in sig.parameters:
                kwargs["on_batch"] = on_batch
            if "max_pages" in sig.parameters and max_pages:
                kwargs["max_pages"] = max_pages
            result = collector.collect(**kwargs)

            streamed = "on_batch" in sig.parameters
            if not dry_run and not streamed:
                self._persist_batch(result.items_valid, run.id, counters, touched, new_ids)

            inactivated = 0
            dup_pairs = 0
            if not dry_run:
                valid = len(result.items_valid)
                healthy = valid > 0 and result.http_errors == 0
                if healthy:
                    inactivated = self._apply_lifecycle(source.id, touched)
                if new_ids:
                    new_listings = list(self.session.scalars(select(Listing).where(Listing.id.in_(new_ids[:3000]))).all())
                    dup_pairs = detect_for_listings(self.session, new_listings)
                    self.session.commit()
                source.last_success_at = run.started_at
                self._update_health(source, result.items_found, valid)
                self.session.commit()

            status = RunStatus.SUCCESS
            if result.items_found > 0 and not result.items_valid or result.http_errors > 0 and not result.items_valid:
                status = RunStatus.PARTIAL

            summary = result.summary or ""
            if dup_pairs:
                summary += f" {dup_pairs} possíveis duplicatas entre fontes."
            if inactivated:
                summary += f" {inactivated} anúncios marcados como possivelmente inativos/inativos."

            self.run_repo.finish_run(
                run_id=run.id, status=status, pages=result.pages_visited, found=result.items_found,
                created=counters["created"], updated=counters["updated"],
                rejected=len(result.items_rejected) + counters["rejected"],
                http_errors=result.http_errors, parse_errors=result.parse_errors,
                summary=summary, inactivated=inactivated,
            )
            return {
                "status": "success" if status == RunStatus.SUCCESS else "partial",
                "run_id": run.id, "found": result.items_found, "created": counters["created"],
                "updated": counters["updated"], "rejected": len(result.items_rejected) + counters["rejected"],
                "inactivated": inactivated, "duplicates": dup_pairs, "summary": summary,
            }

        except (PolicyViolationError, BlockedError) as e:
            self.session.rollback()
            logger.warning("Execução impedida por política ou bloqueio: %s", e)
            msg = str(e)
            # 429 (limite de taxa) pausa a fonte; 403 ou violação de política bloqueia.
            source.status = SourceStatus.PAUSED if "429" in msg else SourceStatus.BLOCKED_BY_POLICY
            source.last_error_message = msg
            self._update_health(source, 0, 0, failed=True)
            self.session.commit()
            self.run_repo.finish_run(run_id=run.id, status=RunStatus.FAILED, error_message=msg,
                                     summary="Interrompido por política de conformidade ou bloqueio.")
            return {"status": "blocked", "error": msg, "run_id": run.id}

        except Exception as e:
            self.session.rollback()
            logger.error("Erro inesperado durante a coleta: %s", e, exc_info=True)
            source.last_error_message = str(e)
            self._update_health(source, 0, 0, failed=True)
            self.session.commit()
            self.run_repo.finish_run(run_id=run.id, status=RunStatus.FAILED, error_message=str(e), summary="Falha durante a extração.")
            return {"status": "error", "error": str(e), "run_id": run.id}

    def reset_missed_runs_for_inactive(self):
        self.session.execute(update(Listing).where(Listing.status == "inactive").values(missed_runs=0))
        self.session.commit()
