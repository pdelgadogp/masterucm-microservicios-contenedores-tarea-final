import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import app, BaseEntity, get_db_session, Producto


# --- Base de datos de prueba: SQLite en memoria ---
@pytest.fixture(scope="function")
def test_db_engine():
    """Crea un engine SQLite en memoria para cada test."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        echo=False,
    )
    BaseEntity.metadata.create_all(engine)
    yield engine
    BaseEntity.metadata.drop_all(engine)


@pytest.fixture(scope="function")
def db_session(test_db_engine):
    """Proporciona una sesión de BD limpia para cada test."""
    with Session(test_db_engine) as session:
        yield session


@pytest.fixture(scope="function")
def client(test_db_engine):
    """TestClient de FastAPI con override de la dependencia get_db_session."""
    def override_get_db():
        with Session(test_db_engine) as session:
            yield session

    app.dependency_overrides[get_db_session] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


# --- Helpers para crear datos de prueba ---
@pytest.fixture
def producto_ejemplo(db_session: Session) -> Producto:
    """Crea un producto de ejemplo en la BD."""
    p = Producto(
        sku="SKU-TEST-001",
        nombre="Producto Test",
        descripcion="Descripción de prueba",
        precio=99.99,
        stock=10,
        categoria="Test",
    )
    db_session.add(p)
    db_session.commit()
    db_session.refresh(p)
    return p


@pytest.fixture
def varios_productos(db_session: Session) -> list[Producto]:
    """Crea varios productos para tests de listado."""
    productos = [
        Producto(sku="SKU-001", nombre="Producto Uno", precio=10.0, stock=5, categoria="A"),
        Producto(sku="SKU-002", nombre="Producto Dos", precio=20.0, stock=0, categoria="B"),
        Producto(sku="SKU-003", nombre="Producto Tres", precio=30.0, stock=15, categoria="A"),
    ]
    db_session.add_all(productos)
    db_session.commit()
    for p in productos:
        db_session.refresh(p)
    return productos