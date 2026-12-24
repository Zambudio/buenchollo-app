"""Database connection and session management using SQLAlchemy."""

from typing import AsyncGenerator
import logging

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import declarative_base

from app.core.config import get_settings

logger = logging.getLogger(__name__)

settings = get_settings()

# Compatibilidad con PgBouncer en modo transacción (sin caché de sentencias
# preparadas). Compartido con los engines de los jobs (`core/jobs.py`).
# `command_timeout` (segundos): una consulta colgada (PgBouncer, red) lanza
# TimeoutError en vez de dejar el job o la petición esperando para siempre.
PGBOUNCER_CONNECT_ARGS = {
    "server_settings": {"jit": "off"},
    "statement_cache_size": 0,
    "command_timeout": 120,
}

# Avoid creating the engine if no database URL is provided (e.g. during simple tests)
engine = None
AsyncSessionLocal = None

if settings.database_url:
    try:
        engine = create_async_engine(
            settings.database_url,
            echo=settings.log_level == "DEBUG",
            future=True,
            hide_parameters=True,  # los errores de SQL no llevan los valores (tokens, datos personales)
            pool_pre_ping=True, # Verifica si la conexión sigue viva
            # Acotado explícitamente (TD-11): con --workers N, cada worker es un
            # proceso con su propio pool. 3+2 por proceso × 2 workers = máx. 10
            # conexiones simultáneas contra el pooler PgBouncer de Supabase.
            pool_size=3,
            max_overflow=2,
            pool_recycle=300,  # evita conexiones colgadas si PgBouncer cierra idles
            connect_args=PGBOUNCER_CONNECT_ARGS,
        )
        AsyncSessionLocal = async_sessionmaker(
            bind=engine, class_=AsyncSession, expire_on_commit=False
        )
        logger.info("Motor de base de datos SQLAlchemy (Async) inicializado.")
    except Exception as e:
        logger.error(f"Error al inicializar el motor de base de datos: {e}")
else:
    logger.warning("DATABASE_URL no configurada. SQLAlchemy no se inicializará.")

# Base para los modelos
Base = declarative_base()

async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Dependency que inyecta una sesión de BD asíncrona por request."""
    if AsyncSessionLocal is None:
        raise Exception("Database engine not initialized (DATABASE_URL missing)")
        
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()
