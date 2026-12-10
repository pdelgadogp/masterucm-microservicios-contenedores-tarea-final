# Aplicaciones basadas en Contenedores - Tarea Final
### Autor: Pablo Delgado García de Polavieja
### Diciembre 2026

---
Arquitectura de 3 servicios desplegada con **Docker Compose**:

```
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│   Gateway   │────▶│  Almacén    │────▶│  Database   │
│  (nginx)    │     │  (FastAPI)  │     │ (PostgreSQL)│
│  Puerto 1234│     │  Puerto 8080│     │  Puerto 5432│
└─────────────┘     └─────────────┘     └─────────────┘
       │                   │                   │
       └───────────────────┴───────────────────┘
                    Red privada (interna)
```

---

## 📦 Estructura del proyecto

```
.
├── docker-compose.yaml
├── microservicios/
│   ├── gateway/
│   │   └── nginx.conf               # Reverse proxy → /almacen/ → almacen:8080
│   ├── database/
│   │   └── db.env                   # Credenciales PostgreSQL
│   └── almacen/                     # Microservicio principal
│       ├── app.py                   # FastAPI: CRUD productos + stock atómico
│       ├── Dockerfile               # Python 3.10 slim + uvicorn
│       ├── requirements.txt         # Dependencias + testing
│       ├── ms.env                   # DATABASE_URL → postgres://database:5432
│       ├── pytest.ini               # Configuración tests
│       └── tests/                   # 35 tests, 100% coverage
│           ├── conftest.py          # Fixtures: SQLite en memoria, TestClient
│           ├── test_app.py          # Tests organizados en 8 clases
│           └── README.md            # Detalle de tests
```

---

## 🐋 Levantar el proyecto completo

### 1. Configurar variables de entorno (obligatorio)

Los archivos `.env` con credenciales **no se suben al repo** (están en `.gitignore`). Cópialos desde los ejemplos y edita los valores:

```bash
# Base de datos
cp microservicios/database/db.env.example microservicios/database/db.env
# Edita: POSTGRES_USER, POSTGRES_PASSWORD, POSTGRES_DB

# Microservicio Almacén
cp microservicios/almacen/ms.env.example microservicios/almacen/ms.env
# Edita: DATABASE_URL (usuario, password, host, base de datos)
```

> **En Docker Compose** el host de la BD es `database` (nombre del servicio).
> Ejemplo `ms.env`: `DATABASE_URL=postgresql+psycopg2://mi_user:mi_pass@database:5432/mi_db`

### 2. Levantar la pila

```bash
# Desde la raíz del proyecto
docker compose up --build -d

# Ver logs
docker compose logs -f

# Verificar disponibilidad microservicio Almacén
curl http://localhost:1234/almacen/health
# {"status":"healthy","service":"almacen","database":"connected"}
```

**Endpoints disponibles vía Gateway (puerto 1234):**

| Método | Ruta | Descripción |
|--------|------|-------------|
| `GET` | `/almacen/health` | Health check |
| `GET` | `/almacen/productos` | Listar (query `?solo_disponibles=true`) |
| `GET` | `/almacen/productos/{id}` | Obtener por ID |
| `POST` | `/almacen/productos` | Crear (SKU único) |
| `PUT` | `/almacen/productos/{id}` | Actualizar completo |
| `DELETE` | `/almacen/productos/{id}` | Borrar |
| `PATCH` | `/almacen/productos/{id}/stock` | Ajuste atómico `{"delta": -2}` |

**Docs Swagger:** `http://localhost:1234/almacen/`

---

## 🧪 Tests locales (sin contenedores levantados)

```bash
cd microservicios/almacen
python -m pytest                              # 35 tests, ~0.8s
python -m pytest --cov=app                    # Coverage terminal
python -m pytest --cov=app --cov-report=html  # HTML en htmlcov/
```

- **100% coverage** en `app.py`
- **BD aislada**: SQLite en memoria por test
- **Sin dependencias externas**: no requiere `docker compose up`

Ver detalle en `microservicios/almacen/tests/README.md`

---

## 🔧 Desarrollo local (sin contenedores)

```bash
cd microservicios/almacen
pip install -r requirements.txt
uvicorn app:app --port 8080 --reload
# API en http://localhost:8080
# Docs en http://localhost:8080/
```

Variables de entorno (`.env` o export):
```bash
DATABASE_URL=sqlite:///almacen.db  # Por defecto
ROOT_PATH=                         # Vacío en local
```

---

## 🏗️ Detalles técnicos

### Almacén (`app.py`)
- **FastAPI** + **SQLAlchemy 2.0** (ORM declarativo)
- **Pydantic v2** para validación (precio ≥ 0.01, stock ≥ 0, SKU único)
- **Stock atómico**: `UPDATE ... WHERE stock + delta >= 0` evita race conditions
- **Health check** verifica conexión real a BD

### Gateway (nginx)
- Proxy inverso simple: `/almacen/` → `http://almacen:8080/`
- Headers de forwarding (`X-Real-IP`, `X-Forwarded-For`)
- Health check propio (`nginx -t`)

### Base de datos
- **PostgreSQL 15 Alpine** con volume persistente `db_data`
- Health check `pg_isready` antes de arrancar dependientes
- Red **privada interna** (sin acceso externo)

### Redes Docker
| Red | Tipo | Servicios |
|-----|------|-----------|
| `mi_red_privada` | `internal: true` | almacen ↔ database |
| `mi_red_publica` | `bridge` | gateway (expone puerto 1234) |

---

## 🛠️ Comandos útiles

```bash
# Rebuild solo almacen
docker compose build almacen && docker compose up -d almacen

# Limpiar todo (volúmenes incluidos)
docker compose down -v

# Entrar al contenedor almacen
docker compose exec almacen sh

# Ver BD PostgreSQL
docker compose exec database psql -U mi_pg_user -d mi_pg_db

# Tests con verbose
cd microservicios/almacen && python -m pytest -vv
```

---

## ⭐ Mejoras y extras implementados

Además del CRUD básico con persistencia en PostgreSQL detrás de Nginx solicitado:

### 1. Ajuste atómico de inventario (`PATCH /productos/{id}/stock`)
- **Evita race conditions** delegando a PostgreSQL: `UPDATE ... WHERE stock + delta >= 0`
- Garantiza consistencia transaccional; devuelve **409 Conflict** si stock insuficiente.

### 2. Control de unicidad por SKU e idempotencia
- **PK interna (`id`)** separada de **identificador de catálogo inmutable (`sku` único + indexado)**.
- `POST` rechaza duplicados (409); `PUT` protege `sku` para no romper integridad referencial.

### 3. Monitorización activa y healthchecks en cadena
- **`GET /health`** ejecuta `SELECT 1` real → **503** si BD caída.
- **Healthchecks Docker**: `pg_isready` (DB), `/health` (Almacén), `nginx -t` (Gateway) + `depends_on: condition: service_healthy` para arranque ordenado sin errores de conexión.

### 4. Filtrado de catálogo y resiliencia de conexiones
- **`?solo_disponibles=true`** filtra en SQL (no en Python) productos con stock > 0.
- **`pool_pre_ping=True`** en SQLAlchemy: detecta y reconecta conexiones muertas tras reinicios/inactividad.
