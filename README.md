# DataChat AI — Chatbot para Consultar y Manipular Bases de Datos con Lenguaje Natural

Aplicación web full-stack construida con **Python (FastAPI)**, **SQLAlchemy (SQLite / PostgreSQL)**, **Google Gemini API** (con motor híbrido NL-a-SQL local en español como respaldo) y **despliegue automatizado (CI/CD)** mediante **GitHub Actions + Render**.

- **Demo en vivo (Render):** https://datachat-ai-m1cc.onrender.com
- **Healthcheck API:** https://datachat-ai-m1cc.onrender.com/api/health
- **Repositorio público:** https://github.com/saulalvarado1/datachat-ai

## Arquitectura del Sistema

```mermaid
flowchart LR
    U[Usuario Web UI] -->|Lenguaje Natural ES| API[FastAPI Backend]
    API --> NL[Motor Híbrido NL-a-SQL]
    NL -->|Si GEMINI_API_KEY| G[Google Gemini API]
    NL -->|Respaldo Offline| L[Motor NL Local ES]
    NL --> GUARD[SQL Security Guard]
    GUARD -->|Valida CRUD seguro| DB[(SQLite / PostgreSQL)]
    DB -->|Resultados JSON| API
    API -->|Tabla + SQL + CSV| U

    GH[GitHub Push a main] --> CI[GitHub Actions: Ruff + Pytest]
    CI -->|Tests OK| CD[Deploy Hook]
    CD --> R[Render Cloud SaaS]
```

## Funcionalidades Principales

- **Consultas en Lenguaje Natural (`SELECT`)**: filtros por precio, stock, categoría, ciudad, estado de pedidos, agregaciones (`SUM`, `AVG`, `COUNT`) y `JOIN` entre tablas.
- **Manipulación de Datos (`INSERT`, `UPDATE`, `DELETE`)**: agrega productos, clientes o pedidos; actualiza precios, stock o estados; elimina registros en español natural.
- **Guardia de Seguridad SQL (`app/sql_guard.py`)**:
  - Bloquea sentencias peligrosas (`DROP`, `ALTER`, `TRUNCATE`, `CREATE`, `PRAGMA`, etc.).
  - Impide inyección por múltiples sentencias (`; DROP TABLE ...`).
  - Solicita **confirmación explícita en la UI** antes de ejecutar operaciones destructivas (`DELETE` o `UPDATE` sin `WHERE`).
- **Motor Híbrido IA + Respaldo Local**: usa Google Gemini (`gemini-2.5-flash`) cuando `GEMINI_API_KEY` está configurada y cambia automáticamente a un motor NL-a-SQL local en español si no hay clave o cuota disponible.
- **Explorador de Base de Datos en Tiempo Real**: muestra tablas, columnas, conteo de filas, vista previa directa, exportación a **CSV** y botón de restauración de datos de ejemplo.
- **Soporte Dual SQLite / PostgreSQL**: funciona sin configuración con SQLite y soporta PostgreSQL administrado de Render cambiando únicamente `DATABASE_URL`.

## Esquema de Base de Datos (Tienda Tech)

| Tabla | Columnas principales |
| --- | --- |
| `productos` | `id`, `nombre`, `categoria`, `precio`, `stock`, `activo` |
| `clientes` | `id`, `nombre`, `email`, `ciudad`, `creado_en` |
| `pedidos` | `id`, `cliente_id`, `producto_id`, `cantidad`, `total`, `estado`, `fecha` |

## Ejecución Local

```bash
# 1. Crear entorno virtual e instalar dependencias
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# Linux / macOS:
# source .venv/bin/activate

pip install -r requirements-dev.txt

# 2. (Opcional) Configurar variables de entorno
copy .env.example .env
# Agrega tu GEMINI_API_KEY en .env si deseas usar Google Gemini

# 3. Iniciar la aplicación
uvicorn app.main:app --reload
```

Abre en tu navegador: `http://127.0.0.1:8000`

## Pruebas Automatizadas y Linting

```bash
ruff check app tests
pytest -v
```

## Despliegue Automatizado en Render con GitHub Actions

1. Sube este repositorio a **GitHub** (público).
2. En **Render**, crea un nuevo Blueprint (*New -> Blueprint*) apuntando a tu repositorio (detectará automáticamente `render.yaml`).
3. Opcionalmente agrega `GEMINI_API_KEY` en las variables de entorno del servicio en Render (y `DATABASE_URL` si conectas una base de datos Render PostgreSQL).
4. En Render, entra a **Settings -> Deploy Hook** y copia la URL del webhook.
5. En tu repositorio de GitHub, ve a **Settings -> Secrets and variables -> Actions** y agrega:
   - `RENDER_DEPLOY_HOOK_URL`: URL del Deploy Hook de Render.
   - `RENDER_SERVICE_URL`: URL pública de tu app en Render (ej. `https://datachat-ai.onrender.com`).
6. Cada `git push` a `main` ejecutará automáticamente `ruff` + `pytest`, disparará el despliegue en Render y validará `/api/health`.

## Ejemplos de Prompts en Español

- `Mostrar todos los productos`
- `Productos con stock menor a 10`
- `Total de ventas por cliente`
- `Agregar producto Tablet Pro categoría Tablets precio 450 stock 12`
- `Actualizar precio de Mouse Inalámbrico a 35`
- `Marcar pedido 4 como completado`
- `Eliminar producto Hub USB-C`
- `SQL: DROP TABLE productos` *(demostración del bloqueo de seguridad)*
