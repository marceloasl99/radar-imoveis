import os
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=os.environ.get("RADAR_ENV_FILE", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    db_path: Path = Path("/var/lib/radar-imobiliario/radar.db")
    log_level: str = "INFO"
    streamlit_host: str = "127.0.0.1"
    streamlit_port: int = 8501
    base_url_path: str = "/radar"
    collect_delay_seconds: float = 2.0
    demo_city: str = "São Paulo"
    demo_state: str = "SP"

    @property
    def database_url(self) -> str:
        return f"sqlite:///{self.db_path.resolve()}"


settings = Settings()
