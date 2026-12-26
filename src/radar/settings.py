import os
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=os.environ.get("RADAR_ENV_FILE", ".env"),
        env_file_encoding="utf-8",
        env_prefix="RADAR_",
        extra="ignore",
    )

    # Linux (produção): /var/lib/...; demais sistemas: ./data/radar.db
    db_path: Path = (
        Path("/var/lib/radar-imobiliario/radar.db") if os.name == "posix" else Path("data/radar.db")
    )
    log_level: str = "INFO"
    streamlit_host: str = "127.0.0.1"
    streamlit_port: int = 8501
    base_url_path: str = "/radar"
    collect_delay_seconds: float = 2.0
    demo_city: str = "São Paulo"
    demo_state: str = "SP"

    # Identificação honesta do coletor (princípio do README)
    user_agent: str = "RadarImobiliario/1.0 (+http://10.0.0.120/radar; coleta local; contato tecnico)"
    http_timeout_seconds: float = 20.0

    # Limites de coleta por execução (mantêm o tempo de cada rodada previsível)
    max_pages_per_query: int = 60       # páginas por combinação rota x operação
    max_items_per_source: int = 20000   # teto de anúncios válidos por fonte por execução
    enrich_limit_per_run: int = 150     # páginas de detalhe consultadas por execução
    commit_batch_size: int = 200

    # Ciclo de vida: coletas saudáveis consecutivas sem ver o anúncio
    missed_runs_possibly_inactive: int = 2
    missed_runs_inactive: int = 3

    @property
    def database_url(self) -> str:
        return f"sqlite:///{self.db_path.resolve()}"


settings = Settings()
