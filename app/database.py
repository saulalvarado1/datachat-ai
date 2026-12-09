"""Capa de acceso a base de datos con soporte dual SQLite y PostgreSQL."""

from __future__ import annotations

import time
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Column,
    Float,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    create_engine,
    func,
    inspect,
    select,
    text,
)
from sqlalchemy.engine import Engine

from app.config import Settings
from app.sql_guard import ValidatedSQL, validate_sql

metadata = MetaData()

productos_table = Table(
    "productos",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("nombre", String(120), nullable=False),
    Column("categoria", String(80), nullable=False),
    Column("precio", Float, nullable=False),
    Column("stock", Integer, nullable=False),
    Column("activo", Integer, nullable=False, default=1),
)

clientes_table = Table(
    "clientes",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("nombre", String(120), nullable=False),
    Column("email", String(150), nullable=False, unique=True),
    Column("ciudad", String(80), nullable=False),
    Column("creado_en", String(30), nullable=False),
)

pedidos_table = Table(
    "pedidos",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("cliente_id", Integer, ForeignKey("clientes.id", ondelete="CASCADE"), nullable=False),
    Column("producto_id", Integer, ForeignKey("productos.id", ondelete="CASCADE"), nullable=False),
    Column("cantidad", Integer, nullable=False),
    Column("total", Float, nullable=False),
    Column("estado", String(40), nullable=False),
    Column("fecha", String(30), nullable=False),
)

SEED_PRODUCTOS = [
    {"nombre": "Laptop Pro 15", "categoria": "Computadoras", "precio": 1299.90, "stock": 8, "activo": 1},
    {"nombre": "Mouse Inalámbrico", "categoria": "Periféricos", "precio": 29.50, "stock": 45, "activo": 1},
    {"nombre": "Teclado Mecánico RGB", "categoria": "Periféricos", "precio": 89.90, "stock": 18, "activo": 1},
    {"nombre": "Monitor 27 4K", "categoria": "Monitores", "precio": 379.00, "stock": 6, "activo": 1},
    {"nombre": "Audífonos Noise Cancelling", "categoria": "Audio", "precio": 159.00, "stock": 14, "activo": 1},
    {"nombre": "Webcam Full HD", "categoria": "Periféricos", "precio": 54.90, "stock": 22, "activo": 1},
    {"nombre": "SSD NVMe 1TB", "categoria": "Almacenamiento", "precio": 95.00, "stock": 5, "activo": 1},
    {"nombre": "Hub USB-C 7 en 1", "categoria": "Accesorios", "precio": 39.00, "stock": 30, "activo": 1},
]

SEED_CLIENTES = [
    {"nombre": "Ana Torres", "email": "ana.torres@correo.com", "ciudad": "Lima", "creado_en": "2026-01-12"},
    {"nombre": "Carlos Mendoza", "email": "carlos.mendoza@correo.com", "ciudad": "Tacna", "creado_en": "2026-02-04"},
    {"nombre": "Lucía Vargas", "email": "lucia.vargas@correo.com", "ciudad": "Arequipa", "creado_en": "2026-03-19"},
    {"nombre": "Diego Rojas", "email": "diego.rojas@correo.com", "ciudad": "Cusco", "creado_en": "2026-04-08"},
    {"nombre": "Sofía Paredes", "email": "sofia.paredes@correo.com", "ciudad": "Tacna", "creado_en": "2026-05-21"},
]

SEED_PEDIDOS = [
    {"cliente_id": 1, "producto_id": 1, "cantidad": 1, "total": 1299.90, "estado": "completado", "fecha": "2026-06-01"},
    {"cliente_id": 2, "producto_id": 2, "cantidad": 2, "total": 59.00, "estado": "completado", "fecha": "2026-06-03"},
    {"cliente_id": 2, "producto_id": 3, "cantidad": 1, "total": 89.90, "estado": "enviado", "fecha": "2026-06-05"},
    {"cliente_id": 3, "producto_id": 4, "cantidad": 1, "total": 379.00, "estado": "pendiente", "fecha": "2026-06-07"},
    {"cliente_id": 4, "producto_id": 5, "cantidad": 2, "total": 318.00, "estado": "completado", "fecha": "2026-06-09"},
    {"cliente_id": 5, "producto_id": 7, "cantidad": 3, "total": 285.00, "estado": "pendiente", "fecha": "2026-06-11"},
    {"cliente_id": 1, "producto_id": 8, "cantidad": 2, "total": 78.00, "estado": "enviado", "fecha": "2026-06-12"},
]


def _serialize_value(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    return value


class DatabaseManager:
    """Administra la conexión, esquema, carga inicial y ejecución segura de SQL."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.settings.ensure_sqlite_dir()
        connect_args = {"check_same_thread": False} if settings.is_sqlite else {}
        self.engine: Engine = create_engine(
            settings.database_url,
            connect_args=connect_args,
            future=True,
            pool_pre_ping=True,
        )

    def init_db(self) -> None:
        """Crea las tablas si no existen e inserta datos de ejemplo si la BD está vacía."""
        metadata.create_all(self.engine)
        with self.engine.begin() as conn:
            if self.settings.is_sqlite:
                conn.execute(text("PRAGMA foreign_keys = ON"))
            count = conn.execute(select(func.count()).select_from(productos_table)).scalar_one()
            if count == 0:
                self._seed_with_connection(conn)

    def reset_db(self) -> None:
        """Restaura completamente la base de datos a su estado inicial de demostración."""
        metadata.drop_all(self.engine)
        metadata.create_all(self.engine)
        with self.engine.begin() as conn:
            if self.settings.is_sqlite:
                conn.execute(text("PRAGMA foreign_keys = ON"))
            self._seed_with_connection(conn)

    def _seed_with_connection(self, conn: Any) -> None:
        conn.execute(productos_table.insert(), SEED_PRODUCTOS)
        conn.execute(clientes_table.insert(), SEED_CLIENTES)
        conn.execute(pedidos_table.insert(), SEED_PEDIDOS)

    def get_schema_info(self) -> list[dict[str, Any]]:
        """Devuelve metadatos y conteo de filas por tabla para el explorador y el prompt LLM."""
        inspector = inspect(self.engine)
        table_names = inspector.get_table_names()
        schema_info: list[dict[str, Any]] = []

        with self.engine.connect() as conn:
            for table_name in table_names:
                columns = [
                    {
                        "name": col["name"],
                        "type": str(col["type"]),
                        "nullable": bool(col.get("nullable", True)),
                        "primary_key": bool(col.get("primary_key", False)),
                    }
                    for col in inspector.get_columns(table_name)
                ]
                row_count = conn.execute(text(f'SELECT COUNT(*) FROM "{table_name}"')).scalar_one()
                schema_info.append(
                    {
                        "name": table_name,
                        "row_count": int(row_count),
                        "columns": columns,
                    }
                )
        return schema_info

    def get_schema_prompt_text(self) -> str:
        """Genera una representación concisa del esquema para inyectar en el LLM."""
        lines: list[str] = [f"Dialecto SQL: {self.settings.dialect_name}", "Tablas disponibles:"]
        for table in self.get_schema_info():
            col_desc = ", ".join(
                f"{c['name']} ({c['type']}{' PK' if c['primary_key'] else ''})" for c in table["columns"]
            )
            lines.append(f"- {table['name']} ({table['row_count']} filas): {col_desc}")
        lines.append("Relaciones: pedidos.cliente_id -> clientes.id, pedidos.producto_id -> productos.id")
        return "\n".join(lines)

    def get_table_preview(self, table_name: str, limit: int = 50) -> dict[str, Any]:
        """Obtiene una vista previa segura de una tabla existente."""
        inspector = inspect(self.engine)
        valid_tables = set(inspector.get_table_names())
        if table_name not in valid_tables:
            raise ValueError(f"La tabla '{table_name}' no existe en la base de datos.")

        safe_limit = max(1, min(limit, self.settings.max_rows))
        with self.engine.connect() as conn:
            result = conn.execute(text(f'SELECT * FROM "{table_name}" LIMIT :lim'), {"lim": safe_limit})
            columns = list(result.keys())
            rows = [{col: _serialize_value(val) for col, val in zip(columns, row)} for row in result.fetchall()]
        return {"table": table_name, "columns": columns, "rows": rows, "row_count": len(rows)}

    def execute_validated_sql(self, validated: ValidatedSQL) -> dict[str, Any]:
        """Ejecuta una sentencia SQL previamente validada y devuelve resultados estructurados."""
        start = time.perf_counter()
        with self.engine.begin() as conn:
            if self.settings.is_sqlite:
                conn.execute(text("PRAGMA foreign_keys = ON"))
            result = conn.execute(text(validated.sql))

            if validated.operation == "SELECT":
                columns = list(result.keys())
                raw_rows = result.fetchmany(self.settings.max_rows)
                rows = [{col: _serialize_value(val) for col, val in zip(columns, row)} for row in raw_rows]
                elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
                return {
                    "operation": validated.operation,
                    "sql": validated.sql,
                    "columns": columns,
                    "rows": rows,
                    "row_count": len(rows),
                    "affected_rows": 0,
                    "execution_ms": elapsed_ms,
                }

            affected = result.rowcount if result.rowcount is not None and result.rowcount >= 0 else 0
            elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
            return {
                "operation": validated.operation,
                "sql": validated.sql,
                "columns": [],
                "rows": [],
                "row_count": 0,
                "affected_rows": affected,
                "execution_ms": elapsed_ms,
            }

    def execute_raw_sql(self, raw_sql: str) -> dict[str, Any]:
        """Valida y ejecuta SQL en un solo paso."""
        validated = validate_sql(raw_sql)
        return self.execute_validated_sql(validated)

    def ping(self) -> bool:
        """Comprueba conectividad con la base de datos."""
        with self.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
