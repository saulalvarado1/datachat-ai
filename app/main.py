"""API FastAPI y servidor de interfaz web para DataChat AI."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy.exc import SQLAlchemyError

from app.config import Settings, get_settings
from app.database import DatabaseManager
from app.nl2sql import HybridNL2SQLEngine
from app.sql_guard import SQLSecurityError, validate_sql

STATIC_DIR = Path(__file__).resolve().parent / "static"


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=1000)
    require_confirmation: bool = True
    confirm_destructive: bool = False
    history: list[dict[str, str]] = Field(default_factory=list)


class ConfirmSQLRequest(BaseModel):
    sql: str = Field(..., min_length=1, max_length=2000)
    explanation: str = ""


def _build_result_summary(operation: str, row_count: int, affected_rows: int) -> str:
    if operation == "SELECT":
        if row_count == 0:
            return "La consulta se ejecutó correctamente, pero no devolvió registros."
        return f"Se encontraron {row_count} registro(s)."
    if operation == "INSERT":
        return f"Inserción completada correctamente ({affected_rows} fila(s) afectada(s))."
    if operation == "UPDATE":
        if affected_rows == 0:
            return "No se modificó ningún registro (ninguna fila coincidió con la condición)."
        return f"Actualización completada correctamente ({affected_rows} fila(s) modificada(s))."
    if operation == "DELETE":
        if affected_rows == 0:
            return "No se eliminó ningún registro (ninguna fila coincidió con la condición)."
        return f"Eliminación completada correctamente ({affected_rows} fila(s) eliminada(s))."
    return "Operación completada."


def create_app(custom_settings: Settings | None = None) -> FastAPI:
    settings = custom_settings or get_settings()
    db = DatabaseManager(settings)
    nl_engine = HybridNL2SQLEngine(settings)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        db.init_db()
        yield

    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        lifespan=lifespan,
    )

    # Exponer referencias en app.state para inspección y pruebas
    application.state.settings = settings
    application.state.db = db
    application.state.nl_engine = nl_engine

    application.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @application.get("/", include_in_schema=False)
    async def serve_index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @application.get("/api/health")
    async def healthcheck() -> dict[str, Any]:
        db_ok = db.ping()
        return {
            "status": "ok" if db_ok else "degraded",
            "database": "connected" if db_ok else "error",
            "dialect": settings.dialect_name,
            "ai_engine": "gemini" if settings.gemini_api_key else "local",
            "version": settings.app_version,
        }

    @application.get("/api/schema")
    async def get_schema() -> dict[str, Any]:
        return {
            "dialect": settings.dialect_name,
            "ai_engine": "gemini" if settings.gemini_api_key else "local",
            "gemini_model": settings.gemini_model if settings.gemini_api_key else None,
            "tables": db.get_schema_info(),
        }

    @application.get("/api/tables/{table_name}")
    async def preview_table(table_name: str, limit: int = 50) -> dict[str, Any]:
        try:
            return db.get_table_preview(table_name, limit=limit)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @application.post("/api/chat")
    async def chat_endpoint(payload: ChatRequest) -> dict[str, Any]:
        schema_prompt = db.get_schema_prompt_text()
        nl_result = await nl_engine.translate(
            message=payload.message,
            schema_text=schema_prompt,
            history=payload.history,
        )

        try:
            validated = validate_sql(nl_result.sql)
        except SQLSecurityError as exc:
            return {
                "status": "blocked",
                "explanation": str(exc),
                "sql": nl_result.sql,
                "engine": nl_result.engine,
                "operation": "BLOCKED",
                "columns": [],
                "rows": [],
                "row_count": 0,
                "affected_rows": 0,
                "execution_ms": 0,
                "schema": db.get_schema_info(),
            }

        if validated.is_destructive and payload.require_confirmation and not payload.confirm_destructive:
            return {
                "status": "needs_confirmation",
                "explanation": nl_result.explanation,
                "warning": validated.warning,
                "sql": validated.sql,
                "engine": nl_result.engine,
                "fallback_note": nl_result.fallback_note,
                "operation": validated.operation,
                "columns": [],
                "rows": [],
                "row_count": 0,
                "affected_rows": 0,
                "execution_ms": 0,
                "schema": db.get_schema_info(),
            }

        try:
            exec_result = db.execute_validated_sql(validated)
        except SQLAlchemyError as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Error al ejecutar SQL en la base de datos: {exc._message() if hasattr(exc, '_message') else str(exc)}",
            ) from exc

        summary = _build_result_summary(
            exec_result["operation"],
            exec_result["row_count"],
            exec_result["affected_rows"],
        )

        return {
            "status": "executed",
            "explanation": nl_result.explanation,
            "summary": summary,
            "fallback_note": nl_result.fallback_note,
            "engine": nl_result.engine,
            "schema": db.get_schema_info(),
            **exec_result,
        }

    @application.post("/api/execute-confirmed")
    async def execute_confirmed(payload: ConfirmSQLRequest) -> dict[str, Any]:
        try:
            validated = validate_sql(payload.sql)
        except SQLSecurityError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        try:
            exec_result = db.execute_validated_sql(validated)
        except SQLAlchemyError as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Error al ejecutar SQL confirmado: {exc._message() if hasattr(exc, '_message') else str(exc)}",
            ) from exc

        summary = _build_result_summary(
            exec_result["operation"],
            exec_result["row_count"],
            exec_result["affected_rows"],
        )
        return {
            "status": "executed",
            "explanation": payload.explanation or "Operación confirmada por el usuario.",
            "summary": summary,
            "engine": "confirmado",
            "schema": db.get_schema_info(),
            **exec_result,
        }

    @application.post("/api/reset")
    async def reset_database() -> dict[str, Any]:
        db.reset_db()
        return {
            "status": "ok",
            "message": "Base de datos restaurada con los datos iniciales de demostración.",
            "schema": db.get_schema_info(),
        }

    return application


app = create_app()
