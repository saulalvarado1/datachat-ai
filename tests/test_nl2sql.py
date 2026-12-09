"""Pruebas del motor híbrido de traducción Lenguaje Natural a SQL."""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

from app.config import Settings
from app.nl2sql import HybridNL2SQLEngine, LocalSpanishNL2SQL


def test_local_select_queries():
    engine = LocalSpanishNL2SQL()

    res_all = engine.translate("Mostrar todos los productos")
    assert "SELECT" in res_all.sql.upper()
    assert "productos" in res_all.sql.lower()

    res_stock = engine.translate("Productos con stock menor a 10")
    assert "stock < 10" in res_stock.sql

    res_sales = engine.translate("Total de ventas por cliente")
    assert "JOIN pedidos" in res_sales.sql
    assert "GROUP BY" in res_sales.sql

    res_city = engine.translate("Clientes de Tacna")
    assert "Tacna" in res_city.sql


def test_local_insert_update_delete():
    engine = LocalSpanishNL2SQL()

    res_ins = engine.translate("Agregar producto Tablet Pro categoría Tablets precio 450 stock 12")
    assert res_ins.sql.startswith("INSERT INTO productos")
    assert "'Tablet Pro'" in res_ins.sql
    assert "'Tablets'" in res_ins.sql
    assert "450.0" in res_ins.sql

    res_upd = engine.translate("Actualizar precio de Mouse Inalámbrico a 35.5")
    assert res_upd.sql.startswith("UPDATE productos SET precio = 35.5")
    assert "Mouse Inalámbrico" in res_upd.sql

    res_ped = engine.translate("Marcar pedido 4 como completado")
    assert res_ped.sql == "UPDATE pedidos SET estado = 'completado' WHERE id = 4"

    res_del = engine.translate("Eliminar producto Hub USB-C")
    assert res_del.sql.startswith("DELETE FROM productos")
    assert "Hub USB-C" in res_del.sql


def test_hybrid_falls_back_when_no_api_key():
    settings = Settings(
        app_name="Test",
        app_version="1.0.0",
        database_url="sqlite:///:memory:",
        gemini_api_key="",
        gemini_model="gemini-2.5-flash",
        max_rows=100,
    )
    hybrid = HybridNL2SQLEngine(settings)
    result = asyncio.run(hybrid.translate("Productos con stock menor a 10", schema_text=""))
    assert result.engine == "local"
    assert "stock < 10" in result.sql


def test_hybrid_uses_gemini_when_configured():
    settings = Settings(
        app_name="Test",
        app_version="1.0.0",
        database_url="sqlite:///:memory:",
        gemini_api_key="fake-test-key",
        gemini_model="gemini-2.5-flash",
        max_rows=100,
    )
    mock_response = MagicMock()
    mock_response.raise_for_status.return_value = None
    mock_response.json.return_value = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {
                            "text": (
                                '{"sql": "SELECT nombre, precio FROM productos ORDER BY precio DESC LIMIT 3", '
                                '"explanation": "Top 3 productos más caros."}'
                            )
                        }
                    ]
                }
            }
        ]
    }

    mock_client = AsyncMock()
    mock_client.post.return_value = mock_response
    mock_client.__aenter__.return_value = mock_client
    mock_client.__aexit__.return_value = None

    hybrid = HybridNL2SQLEngine(settings)
    with patch("app.nl2sql.httpx.AsyncClient", return_value=mock_client):
        result = asyncio.run(hybrid.translate("Top 3 productos más caros", schema_text="productos"))

    assert result.engine == "gemini"
    assert "LIMIT 3" in result.sql


def test_hybrid_uses_vertex_express_endpoint_for_aq_keys():
    settings = Settings(
        app_name="Test",
        app_version="1.0.0",
        database_url="sqlite:///:memory:",
        gemini_api_key="AQ.fake-vertex-express-key",
        gemini_model="gemini-2.5-flash",
        max_rows=100,
    )
    mock_response = MagicMock()
    mock_response.raise_for_status.return_value = None
    mock_response.json.return_value = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {
                            "text": (
                                '{"sql": "SELECT COUNT(*) AS total FROM clientes", "explanation": "Total de clientes."}'
                            )
                        }
                    ]
                }
            }
        ]
    }

    mock_client = AsyncMock()
    mock_client.post.return_value = mock_response
    mock_client.__aenter__.return_value = mock_client
    mock_client.__aexit__.return_value = None

    hybrid = HybridNL2SQLEngine(settings)
    with patch("app.nl2sql.httpx.AsyncClient", return_value=mock_client):
        result = asyncio.run(hybrid.translate("Cuántos clientes hay", schema_text="clientes"))

    assert result.engine == "gemini"
    called_url = mock_client.post.call_args.args[0]
    assert "aiplatform.googleapis.com/v1/publishers/google/models/gemini-2.5-flash:generateContent" in called_url
