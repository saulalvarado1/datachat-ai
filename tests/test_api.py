"""Pruebas de integración de la API FastAPI y ciclo completo CRUD en lenguaje natural."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture()
def client(tmp_path: Path):
    db_file = tmp_path / "test_tienda.db"
    settings = Settings(
        app_name="DataChat AI Test",
        app_version="1.0.0-test",
        database_url=f"sqlite:///{db_file.as_posix()}",
        gemini_api_key="",
        gemini_model="gemini-2.5-flash",
        max_rows=100,
    )
    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client


def test_health_and_schema(client: TestClient):
    res_health = client.get("/api/health")
    assert res_health.status_code == 200
    body = res_health.json()
    assert body["status"] == "ok"
    assert body["database"] == "connected"
    assert body["dialect"] == "SQLite"

    res_schema = client.get("/api/schema")
    assert res_schema.status_code == 200
    table_names = {t["name"] for t in res_schema.json()["tables"]}
    assert {"productos", "clientes", "pedidos"} <= table_names


def test_full_natural_language_crud_flow(client: TestClient):
    # 1. SELECT
    res_sel = client.post("/api/chat", json={"message": "Mostrar todos los productos"})
    assert res_sel.status_code == 200
    data_sel = res_sel.json()
    assert data_sel["status"] == "executed"
    assert data_sel["operation"] == "SELECT"
    assert data_sel["row_count"] == 8

    # 2. INSERT
    res_ins = client.post(
        "/api/chat",
        json={"message": "Agregar producto Tablet Pro categoría Tablets precio 450 stock 12"},
    )
    assert res_ins.status_code == 200
    data_ins = res_ins.json()
    assert data_ins["status"] == "executed"
    assert data_ins["operation"] == "INSERT"
    assert data_ins["affected_rows"] == 1

    # Verificar que se insertó
    res_check = client.post("/api/chat", json={"message": "Buscar producto Tablet Pro"})
    assert res_check.status_code == 200
    assert res_check.json()["row_count"] == 1
    assert res_check.json()["rows"][0]["precio"] == 450.0

    # 3. UPDATE
    res_upd = client.post(
        "/api/chat",
        json={"message": "Actualizar precio de Tablet Pro a 499.5"},
    )
    assert res_upd.status_code == 200
    assert res_upd.json()["status"] == "executed"
    assert res_upd.json()["affected_rows"] == 1

    # 4. DELETE con confirmación requerida
    res_del_pending = client.post(
        "/api/chat",
        json={"message": "Eliminar producto Tablet Pro", "require_confirmation": True},
    )
    assert res_del_pending.status_code == 200
    pending_data = res_del_pending.json()
    assert pending_data["status"] == "needs_confirmation"
    assert pending_data["operation"] == "DELETE"

    # Confirmar ejecución destructiva
    res_del_confirm = client.post(
        "/api/execute-confirmed",
        json={"sql": pending_data["sql"], "explanation": pending_data["explanation"]},
    )
    assert res_del_confirm.status_code == 200
    assert res_del_confirm.json()["status"] == "executed"
    assert res_del_confirm.json()["affected_rows"] == 1


def test_blocks_sql_injection_via_chat(client: TestClient):
    res = client.post("/api/chat", json={"message": "SQL: DROP TABLE productos"})
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "blocked"
    assert body["operation"] == "BLOCKED"


def test_preview_and_reset_database(client: TestClient):
    # Insertar un producto extra y luego restaurar BD
    client.post(
        "/api/chat",
        json={"message": "Agregar producto Cámara 4K categoría Video precio 600 stock 3"},
    )
    res_preview = client.get("/api/tables/productos")
    assert res_preview.status_code == 200
    assert res_preview.json()["row_count"] == 9

    res_reset = client.post("/api/reset")
    assert res_reset.status_code == 200
    res_after = client.get("/api/tables/productos")
    assert res_after.json()["row_count"] == 8

    res_missing = client.get("/api/tables/tabla_inexistente")
    assert res_missing.status_code == 404


def test_serves_frontend_html(client: TestClient):
    res = client.get("/")
    assert res.status_code == 200
    assert "DataChat AI" in res.text
