# Tests del Microservicio de Almacén

Suite de tests con **100% coverage** para `app.py` (35 tests).

---

## 🚀 Ejecutar tests

```bash
# Desde la carpeta microservicios/almacen
cd microservicios/almacen

# Solo tests
python -m pytest

# Con coverage en terminal
python -m pytest --cov=app

# Con reporte HTML (se abre en navegador)
python -m pytest --cov=app --cov-report=html
# Abre: htmlcov/index.html
```

---

## 📁 Estructura

```
tests/
├── conftest.py      # Fixtures compartidas (BD, cliente, helpers)
├── test_app.py      # 35 tests organizados en 8 clases
└── README.md        # Este archivo
```

---

## 🎯 Qué se testea (Resumen)

| Clase | Tests | Endpoints / Lógica |
|-------|-------|-------------------|
| `TestHealthCheck` | 2 | `GET /health` OK + fallo BD |
| `TestListarProductos` | 3 | `GET /productos` (vacío, con datos, filtro `solo_disponibles`) |
| `TestObtenerProducto` | 2 | `GET /productos/{id}` (éxito / 404) |
| `TestCrearProducto` | 7 | `POST /productos` (válido, SKU duplicado, validaciones Pydantic) |
| `TestActualizarProducto` | 3 | `PUT /productos/{id}` (completo, 404, validaciones) |
| `TestBorrarProducto` | 2 | `DELETE /productos/{id}` (éxito / 404) |
| `TestAjustarStock` | 7 | `PATCH /productos/{id}/stock` (sumar, restar, stock insuficiente, **concurrencia atómica**) |
| `TestEdgeCases` | 6 | Campos opcionales, límites longitud, descripciones largas |
| `TestLifespanAndMain` | 2 | `get_db_session` original + bloque `if __name__ == "__main__"` |
| `TestModeloProducto` | 2 | `__repr__` y `entity_to_dto` |

---

## 🔑 Puntos clave de la implementación

1. **BD aislada por test**: SQLite en memoria (`:memory:`) con fixtures `function-scoped` → cada test tiene su BD limpia.

2. **TestClient real de FastAPI**: Prueba endpoints completos (routing, validación Pydantic, serialización JSON, códigos HTTP).

3. **Race condition cubierto**: `test_concurrencia_stock_atomico` verifica la lógica SQL atómica:
   ```sql
   UPDATE ... WHERE stock + delta >= 0
   ```
   Solo una petición concurrente puede restar el último stock.

4. **Mocks mínimos**: Solo para:
   - Simular fallo de BD en health check
   - Ejecutar el bloque `if __name__ == "__main__"` sin levantar servidor

5. **Validaciones Pydantic probadas**: Precio ≥ 0.01, stock ≥ 0, nombre ≥ 5 chars, SKU ≤ 50, descripción ≤ 350.

---

## 📊 Ver coverage detallado

```bash
python -m pytest --cov=app --cov-report=html
# Abre htmlcov/index.html en el navegador
```

Verás línea a línea qué está cubierto (verde) y qué no (rojo). Actualmente **100%**.