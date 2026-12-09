"""Motor híbrido de Lenguaje Natural a SQL (Gemini API + motor local en español)."""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from datetime import date

import httpx

from app.config import Settings


@dataclass(frozen=True)
class NL2SQLResult:
    sql: str
    explanation: str
    engine: str  # "gemini" | "local" | "sql-directo"
    fallback_note: str | None = None


def _escape_sql_str(value: str) -> str:
    return value.replace("'", "''").strip()


def _normalize_text(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch)).strip()


class LocalSpanishNL2SQL:
    """Traductor determinístico en español para consultas y manipulaciones CRUD sin API key."""

    def translate(self, message: str) -> NL2SQLResult:
        raw = message.strip()
        norm = _normalize_text(raw)

        # 0. Soporte de SQL directo explícito (útil para pruebas de seguridad y demostraciones)
        direct_match = re.match(r"^sql\s*:\s*(.+)$", raw, re.IGNORECASE | re.DOTALL)
        if direct_match:
            return NL2SQLResult(
                sql=direct_match.group(1).strip(),
                explanation="Ejecutando sentencia SQL directa validada por el guardia de seguridad.",
                engine="sql-directo",
            )

        # 1. Operaciones de ELIMINACIÓN (DELETE)
        delete_result = self._try_delete(raw, norm)
        if delete_result:
            return delete_result

        # 2. Operaciones de INSERCIÓN (INSERT)
        insert_result = self._try_insert(raw, norm)
        if insert_result:
            return insert_result

        # 3. Operaciones de ACTUALIZACIÓN (UPDATE)
        update_result = self._try_update(raw, norm)
        if update_result:
            return update_result

        # 4. Operaciones de CONSULTA / ANALÍTICA (SELECT)
        select_result = self._try_select(raw, norm)
        if select_result:
            return select_result

        # Respuesta por defecto útil: resumen de productos si no se detecta intención específica
        return NL2SQLResult(
            sql="SELECT id, nombre, categoria, precio, stock FROM productos ORDER BY id ASC",
            explanation=(
                "No identifiqué un filtro específico en tu mensaje, así que muestro el catálogo "
                "actual de productos. Prueba comandos como 'productos con stock menor a 10', "
                "'agregar producto Tablet Pro categoría Tablets precio 450 stock 12', "
                "'actualizar precio de Mouse Inalámbrico a 35' o 'total de ventas por cliente'."
            ),
            engine="local",
        )

    def _try_delete(self, raw: str, norm: str) -> NL2SQLResult | None:
        if not re.search(r"\b(elimina\w*|borra\w*|quita\w*|remueve\w*|suprim\w*)\b", norm):
            return None

        # Eliminar pedido por ID
        m_ped_id = re.search(r"pedido\s*(?:id\s*|#\s*|numero\s*)?(\d+)", norm)
        if m_ped_id:
            pid = int(m_ped_id.group(1))
            return NL2SQLResult(
                sql=f"DELETE FROM pedidos WHERE id = {pid}",
                explanation=f"Se eliminará el pedido con ID {pid}.",
                engine="local",
            )

        # Eliminar cliente por ID o nombre
        m_cli_id = re.search(r"cliente\s*(?:id\s*|#\s*)?(\d+)", norm)
        if m_cli_id:
            cid = int(m_cli_id.group(1))
            return NL2SQLResult(
                sql=f"DELETE FROM clientes WHERE id = {cid}",
                explanation=f"Se eliminará el cliente con ID {cid} y sus pedidos asociados.",
                engine="local",
            )

        m_cli_name = re.search(
            r"cliente\s+(?:llamado\s+|con\s+nombre\s+)?['\"]?([A-Za-zÁÉÍÓÚÑáéíóúñ0-9\s\-]{2,60})['\"]?$",
            raw,
            re.IGNORECASE,
        )
        if m_cli_name and "cliente" in norm:
            nombre = _escape_sql_str(m_cli_name.group(1))
            return NL2SQLResult(
                sql=f"DELETE FROM clientes WHERE LOWER(nombre) LIKE LOWER('%{nombre}%')",
                explanation=f"Se eliminará el cliente cuyo nombre coincida con '{nombre}'.",
                engine="local",
            )

        # Eliminar producto por ID
        m_prod_id = re.search(r"producto\s*(?:id\s*|#\s*)?(\d+)", norm)
        if m_prod_id:
            pid = int(m_prod_id.group(1))
            return NL2SQLResult(
                sql=f"DELETE FROM productos WHERE id = {pid}",
                explanation=f"Se eliminará el producto con ID {pid}.",
                engine="local",
            )

        # Eliminar producto por nombre
        m_prod_name = re.search(
            r"producto\s+(?:llamado\s+|con\s+nombre\s+)?['\"]?([A-Za-zÁÉÍÓÚÑáéíóúñ0-9\s\-\.]{2,80})['\"]?$",
            raw,
            re.IGNORECASE,
        )
        if m_prod_name and "producto" in norm:
            nombre = _escape_sql_str(m_prod_name.group(1))
            return NL2SQLResult(
                sql=f"DELETE FROM productos WHERE LOWER(nombre) LIKE LOWER('%{nombre}%')",
                explanation=f"Se eliminará el producto cuyo nombre coincida con '{nombre}'.",
                engine="local",
            )

        return None

    def _try_insert(self, raw: str, norm: str) -> NL2SQLResult | None:
        if not re.search(r"\b(agrega\w*|inserta\w*|crea\w*|anade\w*|registra\w*|nuevo\b|nueva\b)\b", norm):
            return None

        # Insertar pedido: "crear pedido cliente 1 producto 2 cantidad 3"
        if "pedido" in norm or "venta" in norm or "orden" in norm:
            m_cli = re.search(r"cliente\s*(?:id\s*)?(\d+)", norm)
            m_prod = re.search(r"producto\s*(?:id\s*)?(\d+)", norm)
            m_cant = re.search(r"cantidad\s*(\d+)", norm)
            m_estado = re.search(r"estado\s+(pendiente|completado|enviado|cancelado)", norm)
            if m_cli and m_prod:
                cid = int(m_cli.group(1))
                pid = int(m_prod.group(1))
                cant = int(m_cant.group(1)) if m_cant else 1
                estado = m_estado.group(1) if m_estado else "pendiente"
                today = date.today().isoformat()
                return NL2SQLResult(
                    sql=(
                        f"INSERT INTO pedidos (cliente_id, producto_id, cantidad, total, estado, fecha) "
                        f"SELECT {cid}, {pid}, {cant}, ROUND(precio * {cant}, 2), '{estado}', '{today}' "
                        f"FROM productos WHERE id = {pid}"
                    ),
                    explanation=(
                        f"Se registrará un nuevo pedido para el cliente {cid}, producto {pid} "
                        f"(cantidad: {cant}, estado: '{estado}') calculando el total automáticamente."
                    ),
                    engine="local",
                )

        # Insertar cliente: "agregar cliente Pedro Quispe email pedro@mail.com ciudad Tacna"
        if "cliente" in norm:
            m_email = re.search(r"([a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,})", raw)
            m_ciudad = re.search(
                r"(?:ciudad|de)\s+([A-Za-zÁÉÍÓÚÑáéíóúñ\s]{2,40}?)(?=\s+(?:email|correo|$)|$)",
                raw,
                re.IGNORECASE,
            )
            m_nombre = re.search(
                r"cliente\s+(?:llamado\s+)?['\"]?([A-Za-zÁÉÍÓÚÑáéíóúñ\s]{2,60}?)['\"]?(?=\s+(?:con\s+)?(?:email|correo|ciudad|de)\b|$)",
                raw,
                re.IGNORECASE,
            )
            if m_nombre:
                nombre = _escape_sql_str(m_nombre.group(1))
                slug = re.sub(r"[^a-z0-9]+", ".", _normalize_text(nombre)).strip(".") or "cliente"
                email = _escape_sql_str(m_email.group(1)) if m_email else f"{slug}@correo.com"
                ciudad = _escape_sql_str(m_ciudad.group(1)) if m_ciudad else "Tacna"
                today = date.today().isoformat()
                return NL2SQLResult(
                    sql=(
                        "INSERT INTO clientes (nombre, email, ciudad, creado_en) "
                        f"VALUES ('{nombre}', '{email}', '{ciudad}', '{today}')"
                    ),
                    explanation=(f"Se registrará el cliente '{nombre}' ({email}) de la ciudad '{ciudad}'."),
                    engine="local",
                )

        # Insertar producto: "agregar producto Tablet Pro categoría Tablets precio 450 stock 12"
        if "producto" in norm:
            m_precio = re.search(r"precio\s*(?:de\s*)?(\d+(?:[.,]\d+)?)", norm)
            m_stock = re.search(r"stock\s*(?:de\s*)?(\d+)", norm)
            m_cat = re.search(
                r"categor[ií]a\s+['\"]?([A-Za-zÁÉÍÓÚÑáéíóúñ0-9\s\-]{2,40}?)['\"]?(?=\s+(?:con\s+)?(?:precio|stock)|$)",
                raw,
                re.IGNORECASE,
            )
            m_nombre = re.search(
                r"producto\s+(?:llamado\s+)?['\"]?([A-Za-zÁÉÍÓÚÑáéíóúñ0-9\s\-\.]{2,80}?)['\"]?(?=\s+(?:con\s+|de\s+)?(?:categor[ií]a|precio|stock)|$)",
                raw,
                re.IGNORECASE,
            )
            if m_nombre:
                nombre = _escape_sql_str(m_nombre.group(1))
                categoria = _escape_sql_str(m_cat.group(1)) if m_cat else "General"
                precio = float(m_precio.group(1).replace(",", ".")) if m_precio else 99.90
                stock = int(m_stock.group(1)) if m_stock else 10
                return NL2SQLResult(
                    sql=(
                        "INSERT INTO productos (nombre, categoria, precio, stock, activo) "
                        f"VALUES ('{nombre}', '{categoria}', {precio}, {stock}, 1)"
                    ),
                    explanation=(
                        f"Se insertará el producto '{nombre}' en la categoría '{categoria}' "
                        f"con precio {precio} y stock {stock}."
                    ),
                    engine="local",
                )

        return None

    def _try_update(self, raw: str, norm: str) -> NL2SQLResult | None:
        if not re.search(
            r"\b(actualiza\w*|cambia\w*|modifica\w*|edita\w*|sube\w*|aumenta\w*|baja\w*|reduce\w*|marca\w*|pon\w*)\b",
            norm,
        ):
            return None

        # Actualizar estado de pedido: "actualizar estado del pedido 2 a completado"
        m_ped = re.search(
            r"pedido\s*(?:id\s*|#\s*)?(\d+).*?\b(pendiente|completado|enviado|cancelado)\b",
            norm,
        )
        if m_ped:
            pid = int(m_ped.group(1))
            estado = m_ped.group(2)
            return NL2SQLResult(
                sql=f"UPDATE pedidos SET estado = '{estado}' WHERE id = {pid}",
                explanation=f"Se actualizará el estado del pedido #{pid} a '{estado}'.",
                engine="local",
            )

        # Actualizar ciudad de cliente
        m_cli_city = re.search(
            r"ciudad\s+del?\s+cliente\s+(?:id\s*)?(\d+)\s+a\s+['\"]?([A-Za-zÁÉÍÓÚÑáéíóúñ\s]{2,40})['\"]?",
            raw,
            re.IGNORECASE,
        )
        if m_cli_city:
            cid = int(m_cli_city.group(1))
            ciudad = _escape_sql_str(m_cli_city.group(2))
            return NL2SQLResult(
                sql=f"UPDATE clientes SET ciudad = '{ciudad}' WHERE id = {cid}",
                explanation=f"Se actualizará la ciudad del cliente #{cid} a '{ciudad}'.",
                engine="local",
            )

        m_cli_name_city = re.search(
            r"ciudad\s+del?\s+cliente\s+['\"]?([A-Za-zÁÉÍÓÚÑáéíóúñ\s]{2,60}?)['\"]?\s+a\s+['\"]?([A-Za-zÁÉÍÓÚÑáéíóúñ\s]{2,40})['\"]?",
            raw,
            re.IGNORECASE,
        )
        if m_cli_name_city:
            nombre = _escape_sql_str(m_cli_name_city.group(1))
            ciudad = _escape_sql_str(m_cli_name_city.group(2))
            return NL2SQLResult(
                sql=f"UPDATE clientes SET ciudad = '{ciudad}' WHERE LOWER(nombre) LIKE LOWER('%{nombre}%')",
                explanation=f"Se actualizará la ciudad del cliente '{nombre}' a '{ciudad}'.",
                engine="local",
            )

        # Actualizar precio por ID: "actualizar precio del producto 2 a 35"
        m_price_id = re.search(
            r"precio\s+(?:del\s+)?producto\s*(?:id\s*|#\s*)?(\d+)\s+(?:a|en)\s+(\d+(?:[.,]\d+)?)",
            norm,
        )
        if m_price_id:
            pid = int(m_price_id.group(1))
            precio = float(m_price_id.group(2).replace(",", "."))
            return NL2SQLResult(
                sql=f"UPDATE productos SET precio = {precio} WHERE id = {pid}",
                explanation=f"Se actualizará el precio del producto #{pid} a {precio}.",
                engine="local",
            )

        # Actualizar precio por nombre: "actualizar precio de Mouse Inalámbrico a 35"
        m_price_name = re.search(
            r"precio\s+(?:de(?:l)?\s+(?:producto\s+)?)?['\"]?([A-Za-zÁÉÍÓÚÑáéíóúñ0-9\s\-\.]{2,80}?)['\"]?\s+a\s+(\d+(?:[.,]\d+)?)",
            raw,
            re.IGNORECASE,
        )
        if m_price_name:
            nombre = _escape_sql_str(m_price_name.group(1))
            precio = float(m_price_name.group(2).replace(",", "."))
            return NL2SQLResult(
                sql=f"UPDATE productos SET precio = {precio} WHERE LOWER(nombre) LIKE LOWER('%{nombre}%')",
                explanation=f"Se actualizará el precio de '{nombre}' a {precio}.",
                engine="local",
            )

        # Actualizar stock por ID: "actualizar stock del producto 1 a 20"
        m_stock_id = re.search(
            r"stock\s+(?:del\s+)?producto\s*(?:id\s*|#\s*)?(\d+)\s+(?:a|en)\s+(\d+)",
            norm,
        )
        if m_stock_id:
            pid = int(m_stock_id.group(1))
            stock = int(m_stock_id.group(2))
            return NL2SQLResult(
                sql=f"UPDATE productos SET stock = {stock} WHERE id = {pid}",
                explanation=f"Se actualizará el stock del producto #{pid} a {stock} unidades.",
                engine="local",
            )

        # Actualizar stock por nombre: "actualizar stock de Webcam Full HD a 30"
        m_stock_name = re.search(
            r"stock\s+(?:de(?:l)?\s+(?:producto\s+)?)?['\"]?([A-Za-zÁÉÍÓÚÑáéíóúñ0-9\s\-\.]{2,80}?)['\"]?\s+a\s+(\d+)",
            raw,
            re.IGNORECASE,
        )
        if m_stock_name:
            nombre = _escape_sql_str(m_stock_name.group(1))
            stock = int(m_stock_name.group(2))
            return NL2SQLResult(
                sql=f"UPDATE productos SET stock = {stock} WHERE LOWER(nombre) LIKE LOWER('%{nombre}%')",
                explanation=f"Se actualizará el stock de '{nombre}' a {stock} unidades.",
                engine="local",
            )

        return None

    def _try_select(self, raw: str, norm: str) -> NL2SQLResult | None:
        # Analítica: ventas por cliente
        if ("venta" in norm or "gast" in norm or "total" in norm or "ingreso" in norm) and "cliente" in norm:
            return NL2SQLResult(
                sql=(
                    "SELECT c.id, c.nombre AS cliente, c.ciudad, "
                    "COUNT(p.id) AS total_pedidos, ROUND(COALESCE(SUM(p.total), 0), 2) AS total_gastado "
                    "FROM clientes c "
                    "LEFT JOIN pedidos p ON c.id = p.cliente_id "
                    "GROUP BY c.id, c.nombre, c.ciudad "
                    "ORDER BY total_gastado DESC"
                ),
                explanation="Resumen de pedidos y monto total gastado por cada cliente.",
                engine="local",
            )

        # Analítica: ventas por categoría o producto
        if ("venta" in norm or "ingreso" in norm or "total" in norm) and "categoria" in norm:
            return NL2SQLResult(
                sql=(
                    "SELECT pr.categoria, COUNT(pe.id) AS pedidos, "
                    "SUM(pe.cantidad) AS unidades_vendidas, ROUND(SUM(pe.total), 2) AS ingresos "
                    "FROM pedidos pe "
                    "JOIN productos pr ON pe.producto_id = pr.id "
                    "GROUP BY pr.categoria "
                    "ORDER BY ingresos DESC"
                ),
                explanation="Total de unidades vendidas e ingresos agrupados por categoría.",
                engine="local",
            )

        # Analítica: valor total del inventario
        if "inventario" in norm and ("valor" in norm or "total" in norm):
            return NL2SQLResult(
                sql=(
                    "SELECT COUNT(*) AS total_productos, SUM(stock) AS unidades_totales, "
                    "ROUND(SUM(precio * stock), 2) AS valor_inventario FROM productos"
                ),
                explanation="Cálculo del total de productos, unidades en stock y valor monetario del inventario.",
                engine="local",
            )

        # Analítica: precio promedio
        if "promedio" in norm and "precio" in norm:
            return NL2SQLResult(
                sql=(
                    "SELECT categoria, COUNT(*) AS productos, ROUND(AVG(precio), 2) AS precio_promedio "
                    "FROM productos GROUP BY categoria ORDER BY precio_promedio DESC"
                ),
                explanation="Precio promedio de los productos agrupados por categoría.",
                engine="local",
            )

        # Conteos simples
        if re.search(r"\b(cuantos|cantidad|contar|numero de)\b", norm):
            if "cliente" in norm:
                return NL2SQLResult(
                    sql="SELECT COUNT(*) AS total_clientes FROM clientes",
                    explanation="Conteo total de clientes registrados.",
                    engine="local",
                )
            if "pedido" in norm or "venta" in norm:
                return NL2SQLResult(
                    sql="SELECT estado, COUNT(*) AS cantidad, ROUND(SUM(total), 2) AS monto_total FROM pedidos GROUP BY estado",
                    explanation="Conteo de pedidos y monto acumulado agrupado por estado.",
                    engine="local",
                )
            if "producto" in norm:
                return NL2SQLResult(
                    sql="SELECT COUNT(*) AS total_productos, SUM(stock) AS stock_total FROM productos",
                    explanation="Conteo total de productos y suma de stock disponible.",
                    engine="local",
                )

        # Pedidos (por estado o detalle completo)
        if "pedido" in norm or "venta" in norm or "orden" in norm:
            m_estado = re.search(r"\b(pendiente|completado|enviado|cancelado)s?\b", norm)
            where_clause = f"WHERE pe.estado = '{m_estado.group(1)}' " if m_estado else ""
            desc_estado = f" con estado '{m_estado.group(1)}'" if m_estado else ""
            return NL2SQLResult(
                sql=(
                    "SELECT pe.id, c.nombre AS cliente, pr.nombre AS producto, "
                    "pe.cantidad, pe.total, pe.estado, pe.fecha "
                    "FROM pedidos pe "
                    "JOIN clientes c ON pe.cliente_id = c.id "
                    "JOIN productos pr ON pe.producto_id = pr.id "
                    f"{where_clause}ORDER BY pe.id DESC"
                ),
                explanation=f"Listado detallado de pedidos{desc_estado} con nombre de cliente y producto.",
                engine="local",
            )

        # Clientes (por ciudad o búsqueda)
        if "cliente" in norm:
            m_ciudad = re.search(
                r"(?:de|en)\s+(?:la\s+ciudad\s+de\s+)?([A-Za-zÁÉÍÓÚÑáéíóúñ]{3,30})", raw, re.IGNORECASE
            )
            if m_ciudad and _normalize_text(m_ciudad.group(1)) not in {"los", "las", "todos", "todas", "clientes"}:
                ciudad = _escape_sql_str(m_ciudad.group(1))
                return NL2SQLResult(
                    sql=f"SELECT id, nombre, email, ciudad, creado_en FROM clientes WHERE LOWER(ciudad) LIKE LOWER('%{ciudad}%') ORDER BY id",
                    explanation=f"Clientes registrados en la ciudad de '{ciudad}'.",
                    engine="local",
                )
            return NL2SQLResult(
                sql="SELECT id, nombre, email, ciudad, creado_en FROM clientes ORDER BY id ASC",
                explanation="Listado completo de clientes registrados en la base de datos.",
                engine="local",
            )

        # Productos con filtros
        if "stock" in norm:
            m_lt = re.search(r"(?:menor|menos|debajo|<)\s*(?:a|de|que)?\s*(\d+)", norm)
            m_gt = re.search(r"(?:mayor|mas|encima|>)\s*(?:a|de|que)?\s*(\d+)", norm)
            if m_lt:
                n = int(m_lt.group(1))
                return NL2SQLResult(
                    sql=f"SELECT id, nombre, categoria, precio, stock FROM productos WHERE stock < {n} ORDER BY stock ASC",
                    explanation=f"Productos con stock menor a {n} unidades.",
                    engine="local",
                )
            if m_gt:
                n = int(m_gt.group(1))
                return NL2SQLResult(
                    sql=f"SELECT id, nombre, categoria, precio, stock FROM productos WHERE stock > {n} ORDER BY stock DESC",
                    explanation=f"Productos con stock mayor a {n} unidades.",
                    engine="local",
                )
            if "bajo" in norm or "poco" in norm:
                return NL2SQLResult(
                    sql="SELECT id, nombre, categoria, precio, stock FROM productos WHERE stock <= 10 ORDER BY stock ASC",
                    explanation="Productos con stock bajo (10 unidades o menos).",
                    engine="local",
                )

        if "mas caro" in norm or "mayor precio" in norm or "caros" in norm:
            m_top = re.search(r"(?:top|primeros|los)\s+(\d+)", norm)
            limit = int(m_top.group(1)) if m_top else 5
            return NL2SQLResult(
                sql=f"SELECT id, nombre, categoria, precio, stock FROM productos ORDER BY precio DESC LIMIT {limit}",
                explanation=f"Top {limit} productos con mayor precio.",
                engine="local",
            )

        if "mas barato" in norm or "menor precio" in norm or "baratos" in norm or "economico" in norm:
            m_top = re.search(r"(?:top|primeros|los)\s+(\d+)", norm)
            limit = int(m_top.group(1)) if m_top else 5
            return NL2SQLResult(
                sql=f"SELECT id, nombre, categoria, precio, stock FROM productos ORDER BY precio ASC LIMIT {limit}",
                explanation=f"Top {limit} productos más económicos.",
                engine="local",
            )

        m_price_gt = re.search(r"precio\s*(?:mayor|mas|>)\s*(?:a|de|que)?\s*(\d+(?:[.,]\d+)?)", norm)
        if m_price_gt:
            val = float(m_price_gt.group(1).replace(",", "."))
            return NL2SQLResult(
                sql=f"SELECT id, nombre, categoria, precio, stock FROM productos WHERE precio > {val} ORDER BY precio DESC",
                explanation=f"Productos con precio superior a {val}.",
                engine="local",
            )

        m_price_lt = re.search(r"precio\s*(?:menor|menos|<)\s*(?:a|de|que)?\s*(\d+(?:[.,]\d+)?)", norm)
        if m_price_lt:
            val = float(m_price_lt.group(1).replace(",", "."))
            return NL2SQLResult(
                sql=f"SELECT id, nombre, categoria, precio, stock FROM productos WHERE precio < {val} ORDER BY precio ASC",
                explanation=f"Productos con precio inferior a {val}.",
                engine="local",
            )

        m_cat = re.search(r"categor[ií]a\s+['\"]?([A-Za-zÁÉÍÓÚÑáéíóúñ0-9\s\-]{2,40})['\"]?", raw, re.IGNORECASE)
        if m_cat:
            cat = _escape_sql_str(m_cat.group(1))
            return NL2SQLResult(
                sql=f"SELECT id, nombre, categoria, precio, stock FROM productos WHERE LOWER(categoria) LIKE LOWER('%{cat}%') ORDER BY id",
                explanation=f"Productos filtrados por la categoría '{cat}'.",
                engine="local",
            )

        m_search = re.search(
            r"buscar\s+(?:producto\s+)?['\"]?([A-Za-zÁÉÍÓÚÑáéíóúñ0-9\s\-]{2,50})['\"]?", raw, re.IGNORECASE
        )
        if m_search:
            term = _escape_sql_str(m_search.group(1))
            return NL2SQLResult(
                sql=(
                    "SELECT id, nombre, categoria, precio, stock FROM productos "
                    f"WHERE LOWER(nombre) LIKE LOWER('%{term}%') OR LOWER(categoria) LIKE LOWER('%{term}%')"
                ),
                explanation=f"Resultados de búsqueda para '{term}' en productos.",
                engine="local",
            )

        if "producto" in norm or "catalogo" in norm or "inventario" in norm:
            return NL2SQLResult(
                sql="SELECT id, nombre, categoria, precio, stock FROM productos ORDER BY id ASC",
                explanation="Listado completo de productos disponibles en la tienda.",
                engine="local",
            )

        return None


class HybridNL2SQLEngine:
    """Usa Google Gemini cuando hay API key configurada y cae al motor local si no está disponible."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.local_engine = LocalSpanishNL2SQL()

    async def translate(
        self,
        message: str,
        schema_text: str,
        history: list[dict[str, str]] | None = None,
    ) -> NL2SQLResult:
        # Si el usuario envía SQL directo, no llamamos al LLM
        if re.match(r"^\s*sql\s*:", message, re.IGNORECASE):
            return self.local_engine.translate(message)

        if self.settings.gemini_api_key:
            try:
                return await self._translate_with_gemini(message, schema_text, history or [])
            except Exception as exc:
                fallback = self.local_engine.translate(message)
                return NL2SQLResult(
                    sql=fallback.sql,
                    explanation=fallback.explanation,
                    engine="local",
                    fallback_note=f"Gemini no respondió ({type(exc).__name__}); se usó el motor NL local.",
                )

        return self.local_engine.translate(message)

    async def _translate_with_gemini(
        self,
        message: str,
        schema_text: str,
        history: list[dict[str, str]],
    ) -> NL2SQLResult:
        system_prompt = (
            "Eres DataChat AI, un experto en bases de datos SQL que traduce instrucciones en español "
            "a UNA única sentencia SQL válida y segura.\n"
            f"{schema_text}\n\n"
            "Reglas estrictas:\n"
            "1. Solo genera sentencias SELECT, INSERT, UPDATE o DELETE.\n"
            "2. Nunca generes DROP, ALTER, TRUNCATE, CREATE, PRAGMA ni múltiples sentencias.\n"
            "3. Usa siempre nombres exactos de tablas y columnas del esquema.\n"
            "4. Responde exclusivamente en JSON con las claves: 'sql' y 'explanation' (en español breve y clara).\n"
            "5. Para fechas nuevas usa formato ISO YYYY-MM-DD."
        )

        recent_context = ""
        if history:
            snippets = [f"- {item.get('role', 'user')}: {item.get('content', '')}" for item in history[-4:]]
            recent_context = "Contexto reciente:\n" + "\n".join(snippets) + "\n\n"

        user_prompt = f"{recent_context}Instrucción del usuario: {message}"

        if self.settings.gemini_api_key.startswith("AQ."):
            endpoint = (
                f"https://aiplatform.googleapis.com/v1/publishers/google/models/"
                f"{self.settings.gemini_model}:generateContent"
            )
        else:
            endpoint = (
                f"https://generativelanguage.googleapis.com/v1beta/models/{self.settings.gemini_model}:generateContent"
            )

        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": 0.1,
                "responseMimeType": "application/json",
            },
        }

        async with httpx.AsyncClient(timeout=20.0) as client:
            response = await client.post(
                endpoint,
                headers={"x-goog-api-key": self.settings.gemini_api_key},
                json=payload,
            )
            response.raise_for_status()
            data = response.json()

        text_output = data["candidates"][0]["content"]["parts"][0]["text"]
        parsed = json.loads(text_output)
        sql = str(parsed["sql"]).strip()
        explanation = str(parsed.get("explanation", "Consulta SQL generada por Gemini AI.")).strip()

        return NL2SQLResult(sql=sql, explanation=explanation, engine="gemini")
