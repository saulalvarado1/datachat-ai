"""Pruebas unitarias del guardia de seguridad SQL."""

import pytest

from app.sql_guard import SQLSecurityError, validate_sql


def test_allows_select_and_strips_fences():
    validated = validate_sql("```sql\nSELECT * FROM productos;\n```")
    assert validated.operation == "SELECT"
    assert validated.sql == "SELECT * FROM productos"
    assert not validated.is_write
    assert not validated.is_destructive


def test_allows_insert_and_update_with_where():
    ins = validate_sql("INSERT INTO productos (nombre, categoria, precio, stock, activo) VALUES ('A', 'B', 10, 5, 1)")
    assert ins.operation == "INSERT"
    assert ins.is_write
    assert not ins.is_destructive

    upd = validate_sql("UPDATE productos SET precio = 50 WHERE id = 1")
    assert upd.operation == "UPDATE"
    assert upd.is_write
    assert not upd.is_destructive


def test_flags_destructive_delete_and_unbounded_update():
    del_q = validate_sql("DELETE FROM productos WHERE id = 3")
    assert del_q.operation == "DELETE"
    assert del_q.is_destructive
    assert del_q.warning is not None

    upd_all = validate_sql("UPDATE productos SET precio = 10")
    assert upd_all.operation == "UPDATE"
    assert upd_all.is_destructive
    assert "WHERE" in (upd_all.warning or "")


@pytest.mark.parametrize(
    "malicious_sql",
    [
        "DROP TABLE productos",
        "ALTER TABLE productos ADD COLUMN x TEXT",
        "TRUNCATE TABLE productos",
        "CREATE TABLE hack (id INT)",
        "PRAGMA table_info(productos)",
        "SELECT * FROM productos; DROP TABLE clientes",
        "DELETE FROM productos WHERE id = 1; DELETE FROM clientes",
        "WITH cte AS (SELECT 1) DELETE FROM productos",
        "",
    ],
)
def test_blocks_forbidden_or_stacked_sql(malicious_sql: str):
    with pytest.raises(SQLSecurityError):
        validate_sql(malicious_sql)


def test_allows_semicolon_inside_string_literal():
    validated = validate_sql("SELECT * FROM productos WHERE nombre = 'Mouse; Pro'")
    assert validated.operation == "SELECT"
