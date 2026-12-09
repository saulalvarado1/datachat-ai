"""Configuración centralizada de la aplicación."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


def normalize_database_url(raw_url: str) -> str:
    """Normaliza URLs de PostgreSQL (Render usa postgres:// o postgresql://) para SQLAlchemy + psycopg."""
    if raw_url.startswith("postgres://"):
        return raw_url.replace("postgres://", "postgresql+psycopg://", 1)
    if raw_url.startswith("postgresql://") and "+psycopg" not in raw_url:
        return raw_url.replace("postgresql://", "postgresql+psycopg://", 1)
    return raw_url


@dataclass(frozen=True)
class Settings:
    app_name: str
    app_version: str
    database_url: str
    gemini_api_key: str
    gemini_model: str
    max_rows: int

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def dialect_name(self) -> str:
        return "SQLite" if self.is_sqlite else "PostgreSQL"

    def ensure_sqlite_dir(self) -> None:
        if self.is_sqlite and self.database_url != "sqlite:///:memory:":
            db_path = self.database_url.replace("sqlite:///", "", 1)
            if db_path and not db_path.startswith(":"):
                Path(db_path).parent.mkdir(parents=True, exist_ok=True)


def get_settings() -> Settings:
    return Settings(
        app_name="DataChat AI — Chatbot SQL en Lenguaje Natural",
        app_version="1.0.0",
        database_url=normalize_database_url(os.getenv("DATABASE_URL", "sqlite:///./data/tienda.db")),
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip(),
        max_rows=int(os.getenv("MAX_ROWS", "200")),
    )
