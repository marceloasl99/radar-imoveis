"""Testes de fumaça das páginas do dashboard via streamlit.testing.v1.AppTest."""

import os
import tempfile
from pathlib import Path

from streamlit.testing.v1 import AppTest

from radar.db.engine import get_session, init_db, reset_engine
from radar.services.import_service import load_demo
from radar.services.maintenance_service import run_post_collection
from radar.settings import settings

VIEWS_DIR = Path(__file__).resolve().parents[2] / "src" / "radar" / "dashboard" / "views"


def test_dashboard_pages_render_without_exceptions():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        db_path = Path(tmpdir) / "smoke.db"
        old_db = settings.db_path
        old_env = os.environ.get("RADAR_DB_PATH")
        try:
            settings.db_path = db_path
            os.environ["RADAR_DB_PATH"] = str(db_path)
            reset_engine()
            init_db(db_path)
            session = get_session(db_path)
            load_demo(session, n=30, seed=3)
            run_post_collection(session)
            session.close()

            for name in ("explorar.py", "minha_lista.py", "buscas.py", "mercado.py", "comparar.py", "admin.py"):
                at = AppTest.from_file(str(VIEWS_DIR / name), default_timeout=30)
                at.run()
                assert not at.exception, f"{name} lançou exceção: {at.exception}"
        finally:
            settings.db_path = old_db
            if old_env is None:
                os.environ.pop("RADAR_DB_PATH", None)
            else:
                os.environ["RADAR_DB_PATH"] = old_env
            reset_engine()
