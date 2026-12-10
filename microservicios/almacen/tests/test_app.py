from fastapi import status
from httpx import Response

from app import Producto, app, get_db_session


# ============================================================
# HEALTH CHECK
# ============================================================
class TestHealthCheck:
    def test_health_ok(self, client):
        resp: Response = client.get("/health")
        assert resp.status_code == status.HTTP_200_OK
        data = resp.json()
        assert data["status"] == "healthy"
        assert data["service"] == "almacen"
        assert data["database"] == "connected"

    def test_health_falla_si_db_caida(self, client, monkeypatch):
        # Simular fallo de BD mockeando session.execute para que lance excepción

        def failing_session():
            class FailingSession:
                def execute(self, *args, **kwargs):
                    raise Exception("Conexión fallida")
                def __enter__(self):
                    return self
                def __exit__(self, *args):
                    pass
            return FailingSession()

        app.dependency_overrides[get_db_session] = lambda: failing_session()
        try:
            resp: Response = client.get("/health")
            assert resp.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
            assert "Base de datos no disponible" in resp.json()["detail"]
        finally:
            app.dependency_overrides.clear()


# ============================================================
# LISTAR PRODUCTOS
# ============================================================
class TestListarProductos:
    def test_lista_vacia(self, client):
        resp = client.get("/productos")
        assert resp.status_code == status.HTTP_200_OK
        data = resp.json()
        assert data["total"] == 0
        assert data["productos"] == []

    def test_lista_con_productos(self, client, varios_productos):
        resp = client.get("/productos")
        assert resp.status_code == status.HTTP_200_OK
        data = resp.json()
        assert data["total"] == 3
        assert len(data["productos"]) == 3
        # Verificar orden por id asc
        assert data["productos"][0]["sku"] == "SKU-001"
        assert data["productos"][2]["sku"] == "SKU-003"

    def test_filtro_solo_disponibles(self, client, varios_productos):
        # SKU-002 tiene stock=0
        resp = client.get("/productos?solo_disponibles=true")
        assert resp.status_code == status.HTTP_200_OK
        data = resp.json()
        assert data["total"] == 2
        skus = [p["sku"] for p in data["productos"]]
        assert "SKU-001" in skus
        assert "SKU-003" in skus
        assert "SKU-002" not in skus


# ============================================================
# OBTENER PRODUCTO POR ID
# ============================================================
class TestObtenerProducto:
    def test_existente(self, client, producto_ejemplo):
        resp = client.get(f"/productos/{producto_ejemplo.id}")
        assert resp.status_code == status.HTTP_200_OK
        data = resp.json()
        assert data["id"] == producto_ejemplo.id
        assert data["sku"] == "SKU-TEST-001"
        assert data["nombre"] == "Producto Test"
        assert data["precio"] == 99.99
        assert data["stock"] == 10
        assert data["categoria"] == "Test"

    def test_no_existente(self, client):
        resp = client.get("/productos/9999")
        assert resp.status_code == status.HTTP_404_NOT_FOUND
        assert resp.json()["detail"] == "Producto no encontrado"


# ============================================================
# CREAR PRODUCTO
# ============================================================
class TestCrearProducto:
    def test_crear_valido(self, client):
        payload = {
            "sku": "SKU-NEW-001",
            "nombre": "Nuevo Producto",
            "descripcion": "Descripción",
            "precio": 49.99,
            "stock": 20,
            "categoria": "Nueva",
        }
        resp = client.post("/productos", json=payload)
        assert resp.status_code == status.HTTP_201_CREATED
        data = resp.json()
        assert data["sku"] == "SKU-NEW-001"
        assert data["nombre"] == "Nuevo Producto"
        assert data["precio"] == 49.99
        assert data["stock"] == 20
        assert data["categoria"] == "Nueva"
        assert "id" in data
        assert "actualizado" in data

    def test_crear_sku_duplicado(self, client, producto_ejemplo):
        payload = {
            "sku": "SKU-TEST-001",  # Mismo SKU
            "nombre": "Otro Producto",
            "precio": 10.0,
        }
        resp = client.post("/productos", json=payload)
        assert resp.status_code == status.HTTP_409_CONFLICT
        assert "Ya existe un producto con SKU" in resp.json()["detail"]

    def test_crear_campos_obligatorios(self, client):
        # Falta sku y nombre (obligatorios)
        resp = client.post("/productos", json={"precio": 10.0})
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY

    def test_crear_validacion_precio_negativo(self, client):
        payload = {"sku": "SKU-BAD", "nombre": "Producto Malo", "precio": -5.0}
        resp = client.post("/productos", json=payload)
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY

    def test_crear_validacion_stock_negativo(self, client):
        payload = {"sku": "SKU-BAD", "nombre": "Producto Malo", "precio": 10.0, "stock": -1}
        resp = client.post("/productos", json=payload)
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY

    def test_crear_validacion_nombre_corto(self, client):
        payload = {"sku": "SKU-BAD", "nombre": "Cort", "precio": 10.0}  # min 5 chars, "Cort" = 4
        resp = client.post("/productos", json=payload)
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY


# ============================================================
# ACTUALIZAR PRODUCTO (PUT)
# ============================================================
class TestActualizarProducto:
    def test_actualizar_existente(self, client, producto_ejemplo):
        payload = {
            "nombre": "Nombre Actualizado",
            "descripcion": "Desc actualizada",
            "precio": 149.99,
            "stock": 25,
            "categoria": "Actualizada",
        }
        resp = client.put(f"/productos/{producto_ejemplo.id}", json=payload)
        assert resp.status_code == status.HTTP_204_NO_CONTENT

        # Verificar que se actualizó
        resp_get = client.get(f"/productos/{producto_ejemplo.id}")
        data = resp_get.json()
        assert data["nombre"] == "Nombre Actualizado"
        assert data["precio"] == 149.99
        assert data["stock"] == 25
        assert data["categoria"] == "Actualizada"
        # SKU no cambia
        assert data["sku"] == "SKU-TEST-001"

    def test_actualizar_no_existente(self, client):
        payload = {
            "nombre": "Fantasma",
            "descripcion": "",
            "precio": 10.0,
            "stock": 0,
        }
        resp = client.put("/productos/9999", json=payload)
        assert resp.status_code == status.HTTP_404_NOT_FOUND

    def test_actualizar_validacion_campos(self, client, producto_ejemplo):
        # nombre demasiado corto (min 5)
        payload = {"nombre": "Cort", "precio": 10.0, "stock": 0}
        resp = client.put(f"/productos/{producto_ejemplo.id}", json=payload)
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY

        # precio negativo
        payload = {"nombre": "Válido", "precio": -1.0, "stock": 0}
        resp = client.put(f"/productos/{producto_ejemplo.id}", json=payload)
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY


# ============================================================
# BORRAR PRODUCTO (DELETE)
# ============================================================
class TestBorrarProducto:
    def test_borrar_existente(self, client, producto_ejemplo):
        resp = client.delete(f"/productos/{producto_ejemplo.id}")
        assert resp.status_code == status.HTTP_204_NO_CONTENT

        # Verificar que ya no existe
        resp_get = client.get(f"/productos/{producto_ejemplo.id}")
        assert resp_get.status_code == status.HTTP_404_NOT_FOUND

    def test_borrar_no_existente(self, client):
        resp = client.delete("/productos/9999")
        assert resp.status_code == status.HTTP_404_NOT_FOUND


# ============================================================
# AJUSTAR STOCK (PATCH) - Lógica atómica crítica
# ============================================================
class TestAjustarStock:
    def test_sumar_stock_positivo(self, client, producto_ejemplo):
        # producto_ejemplo tiene stock=10
        resp = client.patch(f"/productos/{producto_ejemplo.id}/stock", json={"delta": 5})
        assert resp.status_code == status.HTTP_200_OK
        data = resp.json()
        assert data["stock"] == 15

    def test_restar_stock_valido(self, client, producto_ejemplo):
        # producto_ejemplo tiene stock=10
        resp = client.patch(f"/productos/{producto_ejemplo.id}/stock", json={"delta": -3})
        assert resp.status_code == status.HTTP_200_OK
        data = resp.json()
        assert data["stock"] == 7

    def test_restar_stock_insuficiente(self, client, producto_ejemplo):
        # producto_ejemplo tiene stock=10, intentamos restar 15
        resp = client.patch(f"/productos/{producto_ejemplo.id}/stock", json={"delta": -15})
        assert resp.status_code == status.HTTP_409_CONFLICT
        assert "Stock insuficiente" in resp.json()["detail"]
        # Verificar que el stock NO cambió (rollback)
        resp_get = client.get(f"/productos/{producto_ejemplo.id}")
        assert resp_get.json()["stock"] == 10

    def test_restar_stock_hasta_cero(self, client, producto_ejemplo):
        # Restar exactamente el stock disponible
        resp = client.patch(f"/productos/{producto_ejemplo.id}/stock", json={"delta": -10})
        assert resp.status_code == status.HTTP_200_OK
        assert resp.json()["stock"] == 0

    def test_ajustar_stock_producto_no_existente(self, client):
        resp = client.patch("/productos/9999/stock", json={"delta": 5})
        assert resp.status_code == status.HTTP_404_NOT_FOUND

    def test_ajustar_stock_delta_cero(self, client, producto_ejemplo):
        resp = client.patch(f"/productos/{producto_ejemplo.id}/stock", json={"delta": 0})
        assert resp.status_code == status.HTTP_200_OK
        assert resp.json()["stock"] == 10  # Sin cambios

    def test_concurrencia_stock_atomico(self, client, db_session, producto_ejemplo):
        """
        Test de race condition: dos peticiones simultáneas restando stock.
        Solo una debería tener éxito si el stock es justo.
        """
        # Poner stock en 1
        producto_ejemplo.stock = 1
        db_session.commit()

        # Simular dos peticiones concurrentes restando 1 cada una
        # En SQLite en memoria no hay concurrencia real, pero verificamos
        # que la lógica SQL atómica funciona (WHERE stock + delta >= 0)
        resp1 = client.patch(f"/productos/{producto_ejemplo.id}/stock", json={"delta": -1})
        resp2 = client.patch(f"/productos/{producto_ejemplo.id}/stock", json={"delta": -1})

        # Una debe tener éxito (200), la otra fallar (409)
        codigos = sorted([resp1.status_code, resp2.status_code])
        assert codigos == [status.HTTP_200_OK, status.HTTP_409_CONFLICT]

        # Stock final debe ser 0
        resp_final = client.get(f"/productos/{producto_ejemplo.id}")
        assert resp_final.json()["stock"] == 0


# ============================================================
# EDGE CASES Y COBERTURA ADICIONAL
# ============================================================
class TestEdgeCases:
    def test_crear_sin_categoria(self, client):
        """categoria es opcional"""
        payload = {"sku": "SKU-NOCAT", "nombre": "Sin Categoria", "precio": 10.0}
        resp = client.post("/productos", json=payload)
        assert resp.status_code == status.HTTP_201_CREATED
        assert resp.json()["categoria"] is None

    def test_actualizar_sin_categoria(self, client, producto_ejemplo):
        """Poner categoria a null"""
        payload = {
            "nombre": "Con Categoria",
            "precio": 10.0,
            "stock": 5,
            "categoria": None,
        }
        resp = client.put(f"/productos/{producto_ejemplo.id}", json=payload)
        assert resp.status_code == status.HTTP_204_NO_CONTENT
        resp_get = client.get(f"/productos/{producto_ejemplo.id}")
        assert resp_get.json()["categoria"] is None

    def test_descripcion_larga_valida(self, client):
        """descripcion max 350 chars"""
        payload = {
            "sku": "SKU-LONG",
            "nombre": "Producto Descripcion Larga",
            "descripcion": "x" * 350,
            "precio": 10.0,
        }
        resp = client.post("/productos", json=payload)
        assert resp.status_code == status.HTTP_201_CREATED

    def test_descripcion_demasiado_larga(self, client):
        payload = {
            "sku": "SKU-LONG",
            "nombre": "Producto Descripcion Larga",
            "descripcion": "x" * 351,
            "precio": 10.0,
        }
        resp = client.post("/productos", json=payload)
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY

    def test_sku_largo_maximo(self, client):
        payload = {
            "sku": "X" * 50,  # max 50
            "nombre": "Producto SKU Largo",
            "precio": 10.0,
        }
        resp = client.post("/productos", json=payload)
        assert resp.status_code == status.HTTP_201_CREATED

    def test_sku_demasiado_largo(self, client):
        payload = {
            "sku": "X" * 51,
            "nombre": "Producto SKU Largo",
            "precio": 10.0,
        }
        resp = client.post("/productos", json=payload)
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY


# ============================================================
# LIFESPAN, GET_DB_SESSION Y MAIN BLOCK (cobertura 100%)
# ============================================================
class TestLifespanAndMain:
    def test_get_db_session_original(self, test_db_engine):
        """Cubre líneas 110-111: get_db_session original (no sobrescrita)."""
        from app import get_db_session as original_get_db_session

        # Llamar directamente al generador original
        gen = original_get_db_session()
        session = next(gen)  # Ejecuta: with Session(db_engine) as session:
        assert session is not None
        # Cerrar el generador (ejecuta el cleanup del with)
        try:
            next(gen)
        except StopIteration:
            pass

    def test_main_block(self):
        """Cubre línea 247: if __name__ == '__main__': uvicorn.run(...)."""
        import runpy
        from unittest.mock import patch

        # Ejecutar el módulo como __main__ con uvicorn.run mockeado
        with patch("app.uvicorn.run") as mock_run:
            runpy.run_module("app", run_name="__main__")
            mock_run.assert_called_once_with("app:app", host="0.0.0.0", port=8080, reload=True)


# ============================================================
# TESTS DE MODELO / ENTIDAD (cobertura de líneas de modelo)
# ============================================================
class TestModeloProducto:
    def test_repr_producto(self, db_session):
        p = Producto(sku="SKU-REPR", nombre="Test Repr", precio=1.0)
        db_session.add(p)
        db_session.commit()
        repr_str = repr(p)
        assert "SKU-REPR" in repr_str
        assert "Test Repr" in repr_str

    def test_entity_to_dto(self, db_session):
        from app import entity_to_dto
        p = Producto(sku="SKU-DTO", nombre="Test DTO", precio=99.99, stock=5, categoria="Cat")
        db_session.add(p)
        db_session.commit()
        db_session.refresh(p)

        dto = entity_to_dto(p)
        assert dto.id == p.id
        assert dto.sku == p.sku
        assert dto.nombre == p.nombre
        assert dto.precio == float(p.precio)
        assert dto.stock == p.stock
        assert dto.categoria == p.categoria
        assert dto.actualizado == p.actualizado