"""Validador y guardia de seguridad para consultas SQL generadas por el chatbot."""

from __future__ import annotations

import re
from dataclasses import dataclass


class SQLSecurityError(ValueError):
    """Error lanzado cuando una sentencia SQL viola las reglas de seguridad."""


@dataclass(frozen=True)
class ValidatedSQL:
    sql: str
    operation: str  # SELECT, INSERT, UPDATE, DELETE
    is_write: bool
    is_destructive: bool
    warning: str | None = None


FORBIDDEN_KEYWORDS = {
    "DROP",
    "ALTER",
    "TRUNCATE",
    "CREATE",
    "ATTACH",
    "DETACH",
    "PRAGMA",
    "VACUUM",
    "GRANT",
    "REVOKE",
    "EXEC",
    "EXECUTE",
    "COPY",
    "LOAD_EXTENSION",
    "REINDEX",
    "REPLACE",
}

ALLOWED_START_KEYWORDS = {"SELECT", "WITH", "INSERT", "UPDATE", "DELETE"}


def _strip_sql_fences(raw_sql: str) -> str:
    cleaned = raw_sql.strip()
    fence_match = re.match(r"^```(?:sql)?\s*(.*?)\s*```$", cleaned, re.DOTALL | re.IGNORECASE)
    if fence_match:
        cleaned = fence_match.group(1).strip()
    return cleaned


def _strip_string_literals_and_comments(sql: str) -> str:
    """Reemplaza literales entre comillas y comentarios para analizar tokens de forma segura."""
    # Eliminar comentarios -- ... y /* ... */
    no_block_comments = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    no_line_comments = re.sub(r"--[^\n]*", " ", no_block_comments)
    # Reemplazar literales de texto '...' y "..."
    no_single_quotes = re.sub(r"'(?:''|[^'])*'", "''", no_line_comments)
    no_double_quotes = re.sub(r'"(?:""|[^"])*"', '""', no_single_quotes)
    return no_double_quotes


def validate_sql(raw_sql: str) -> ValidatedSQL:
    """Valida que el SQL sea seguro, de una sola sentencia y dentro de CRUD permitido."""
    sql = _strip_sql_fences(raw_sql)
    if not sql:
        raise SQLSecurityError("La consulta SQL está vacía.")

    # Eliminar punto y coma final opcional
    sql_no_trailing = sql.rstrip()
    if sql_no_trailing.endswith(";"):
        sql_no_trailing = sql_no_trailing[:-1].rstrip()

    if not sql_no_trailing:
        raise SQLSecurityError("La consulta SQL está vacía.")

    sanitized = _strip_string_literals_and_comments(sql_no_trailing)

    # Prohibir múltiples sentencias (stacked queries)
    if ";" in sanitized:
        raise SQLSecurityError("Bloqueado por seguridad: solo se permite ejecutar una sentencia SQL a la vez.")

    tokens = re.findall(r"\b[A-Za-z_][A-Za-z0-9_]*\b", sanitized.upper())
    if not tokens:
        raise SQLSecurityError("No se pudo identificar una sentencia SQL válida.")

    first_token = tokens[0]
    if first_token not in ALLOWED_START_KEYWORDS:
        raise SQLSecurityError(
            f"Operación '{first_token}' no permitida. Solo se aceptan consultas SELECT, INSERT, UPDATE y DELETE."
        )

    # Verificar palabras clave prohibidas
    for token in tokens:
        if token in FORBIDDEN_KEYWORDS:
            raise SQLSecurityError(f"Bloqueado por seguridad: la instrucción '{token}' está prohibida.")

    # Determinar operación efectiva
    operation = first_token
    if first_token == "WITH":
        # Solo permitimos CTEs de lectura (SELECT)
        if any(op in tokens for op in ("INSERT", "UPDATE", "DELETE")):
            raise SQLSecurityError("Las consultas WITH (CTE) solo están permitidas para operaciones SELECT.")
        operation = "SELECT"

    is_write = operation in {"INSERT", "UPDATE", "DELETE"}
    has_where = "WHERE" in tokens

    is_destructive = False
    warning: str | None = None

    if operation == "DELETE":
        is_destructive = True
        if not has_where:
            warning = (
                "Atención: esta sentencia DELETE no tiene cláusula WHERE y eliminará todos los registros de la tabla."
            )
        else:
            warning = "Esta operación eliminará registros permanentemente de la base de datos."
    elif operation == "UPDATE" and not has_where:
        is_destructive = True
        warning = (
            "Atención: esta sentencia UPDATE no tiene cláusula WHERE y modificará todos los registros de la tabla."
        )

    return ValidatedSQL(
        sql=sql_no_trailing,
        operation=operation,
        is_write=is_write,
        is_destructive=is_destructive,
        warning=warning,
    )
