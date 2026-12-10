import datetime
from contextlib import asynccontextmanager
from typing import List, Optional, cast

import uvicorn
from fastapi import FastAPI, Depends, HTTPException, status
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings
from sqlalchemy import String, DateTime, Integer, create_engine, select, Numeric, text, update, CursorResult
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, Session


class BaseEntity(DeclarativeBase):
    pass

class Producto(BaseEntity):
    __tablename__ = 'productos'

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)   # Identificador interno de la database
    sku: Mapped[str] = mapped_column(String(50), unique=True, index=True)   # Identificador inmutable de catálogo
    nombre: Mapped[str] = mapped_column(String(150))
    descripcion: Mapped[str] = mapped_column(String(350), default="")
    precio: Mapped[float] = mapped_column(Numeric(10, 2))
    stock: Mapped[int] = mapped_column(Integer(), default=0)
    categoria: Mapped[str | None] = mapped_column(nullable=True)
    actualizado: Mapped[datetime.datetime] = mapped_column(
        DateTime(),
        default=datetime.datetime.now,
        onupdate=datetime.datetime.now
    )

    def __repr__(self) -> str:
        return (f"Producto(id={self.id}, "
                f"sku={self.sku}, "
                f"nombre={self.nombre}, "
                f"descripcion={self.descripcion}, "
                f"precio={self.precio}, "
                f"stock={self.stock}, "
                f"categoria={self.categoria}, "
                f"actualizado={self.actualizado})")


# --- DTOs (Pydantic) ---

class ProductoCreateRequest(BaseModel):
    sku: str = Field(max_length=50, examples=["SKU-001"])
    nombre: str = Field(min_length=5, max_length=150)
    descripcion: str = Field(default="", max_length=350)
    precio: float = Field(ge=0.01, examples=[79.99])
    stock: int = Field(default=0, ge=0, examples=[25])
    categoria: str | None = Field(default=None, max_length=200)


class ProductoUpdateRequest(BaseModel):
    nombre: str = Field(min_length=5, max_length=150)
    descripcion: str = Field(default="", max_length=350)
    precio: float = Field(ge=0.01)
    stock: int = Field(default=0, ge=0)
    categoria: str | None = Field(default=None, max_length=200)


class AjusteStockRequest(BaseModel):
    delta: int = Field(
        description="Cantidad a sumar (positivo) o descontar (negativo) del stock actual",
        examples=[-2],
    )


class ProductoDTO(BaseModel):
    id: int
    sku: str
    nombre: str
    descripcion: str
    precio: float
    stock: int
    categoria: str | None = None
    actualizado: datetime.datetime


class ListaProductosResponse(BaseModel):
    total: int
    productos: List[ProductoDTO]


def entity_to_dto(entity: Producto) -> ProductoDTO:
    return ProductoDTO(
        id=entity.id,
        sku=entity.sku,
        nombre=entity.nombre,
        descripcion=entity.descripcion,
        precio=float(entity.precio),
        stock=entity.stock,
        categoria=entity.categoria,
        actualizado=entity.actualizado,
    )


# --- Configuración y BD ---

class APPSettings(BaseSettings):
    database_url: str = "sqlite:///almacen.db" # Por defecto en fichero local
    root_path: str = ""


settings = APPSettings()
db_engine = create_engine(settings.database_url, echo=False, pool_pre_ping=True)


def get_db_session():
    with Session(db_engine) as session:
        yield session


@asynccontextmanager
async def lifespan(_: FastAPI):
    print("🚀 Iniciando Microservicio de Almacén y verificando tablas en BD...")
    BaseEntity.metadata.create_all(db_engine)
    yield
    print("🛑 Apagando Microservicio de Almacén...")


app = FastAPI(
    title="Microservicio de Almacén",
    description="Gestión de catálogo de productos e inventario con persistencia en PostgreSQL",
    version="1.0.0",
    root_path=settings.root_path,
    docs_url="/",
    lifespan=lifespan,
)


# --- Endpoints ---

@app.get("/health", tags=["Monitorización"])
def healthcheck(session: Session = Depends(get_db_session)):
    try:
        session.execute(text("SELECT 1"))
        return {"status": "healthy", "service": "almacen", "database": "connected"}
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Base de datos no disponible: {exc}",
        )


@app.get("/productos", response_model=ListaProductosResponse, tags=["Productos"])
def listar_productos(solo_disponibles: Optional[bool] = False,
                     session: Session = Depends(get_db_session)) -> ListaProductosResponse:
    query = select(Producto).order_by(Producto.id.asc())
    if solo_disponibles:
        query = query.where(Producto.stock > 0)
    productos_db = session.scalars(query).all()
    dtos = [entity_to_dto(c) for c in productos_db]
    return ListaProductosResponse(total=len(dtos), productos=dtos)


@app.get("/productos/{id_producto}", response_model=ProductoDTO, tags=["Productos"])
def obtener_producto(id_producto: int, session: Session = Depends(get_db_session)) -> ProductoDTO:
    producto_db = session.get(Producto, id_producto)
    if producto_db is None:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    return entity_to_dto(producto_db)


@app.post("/productos", response_model=ProductoDTO, status_code=status.HTTP_201_CREATED, tags=["Productos"])
def crear_producto(body: ProductoCreateRequest, session: Session = Depends(get_db_session)) -> ProductoDTO:
    # Se realiza un comprobación por SKU, para no duplicar productos en el almacén
    existe = session.scalars(select(Producto).where(Producto.sku == body.sku)).one_or_none()
    if existe is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Ya existe un producto con SKU '{body.sku}'",
        )

    nuevo_producto = Producto(
        sku=body.sku,
        nombre=body.nombre,
        descripcion=body.descripcion,
        precio=body.precio,
        stock=body.stock,
        categoria=body.categoria,
    )
    session.add(nuevo_producto)
    session.commit()
    session.refresh(nuevo_producto)
    return entity_to_dto(nuevo_producto)


@app.put("/productos/{id_producto}", status_code=status.HTTP_204_NO_CONTENT, tags=["Productos"])
def actualizar_producto(id_producto: int, body: ProductoUpdateRequest, session: Session = Depends(get_db_session)):
    producto_db = session.get(Producto, id_producto)
    if producto_db is None:
        raise HTTPException(status_code=404, detail="Producto no encontrado")

    producto_db.nombre = body.nombre
    producto_db.descripcion = body.descripcion
    producto_db.precio = body.precio
    producto_db.stock = body.stock
    producto_db.categoria = body.categoria
    session.commit()


@app.delete("/productos/{id_producto}", status_code=status.HTTP_204_NO_CONTENT, tags=["Productos"])
def borrar_producto(id_producto: int, session: Session = Depends(get_db_session)):
    producto_db = session.get(Producto, id_producto)
    if producto_db is None:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    session.delete(producto_db)
    session.commit()


# Extra: endpoint para actualizar el stock de un produto determinado (caso de uso para microservicio Pedidos)
@app.patch("/productos/{id_producto}/stock", response_model=ProductoDTO, tags=["Inventario"])
def ajustar_stock(id_producto: int,
                  ajuste: AjusteStockRequest,
                  session: Session = Depends(get_db_session)) -> ProductoDTO:
    """Actualización atómica en SQL para evitar condiciones de carrera y stock negativo."""
    producto_db = session.get(Producto, id_producto)
    if producto_db is None:
        raise HTTPException(status_code=404, detail="Producto no encontrado")

    # Sentencia SQL atómica: evitamos dos peticiones simultáneas delegando a PostgreSQL el UPDATE
    statement = (
        update(Producto)
        .where(Producto.id == id_producto, Producto.stock + ajuste.delta >= 0)
        .values(
            stock=Producto.stock + ajuste.delta,
            actualizado=datetime.datetime.now()
        )
    )

    result = cast(CursorResult, session.execute(statement))
    if result.rowcount == 0:
        # Rollback para recuperar el stock original
        session.rollback()
        raise HTTPException(
            status_code=409,
            detail="Stock insuficiente para realizar la operación"
        )

    session.commit()
    session.refresh(producto_db)
    return entity_to_dto(producto_db)


if __name__ == "__main__":
    uvicorn.run("app:app", host="0.0.0.0", port=8080, reload=True)