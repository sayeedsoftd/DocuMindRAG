import logging

from sqlalchemy import inspect, text

from app.core.config import settings
from app.db.base import Base
from app.db.session import engine
import app.models  # noqa: F401  Ensure all ORM models are registered on Base.metadata

logger = logging.getLogger(__name__)


def ensure_runtime_directories() -> None:
    """Ensure local upload and FAISS index directories exist."""
    settings.resolved_upload_dir.mkdir(parents=True, exist_ok=True)
    settings.resolved_faiss_index_dir.mkdir(parents=True, exist_ok=True)


def init_db() -> None:
    """Initialize SQLite storage directories and create missing tables if enabled."""
    ensure_runtime_directories()
    if settings.auto_create_tables:
        Base.metadata.create_all(bind=engine)
        logger.info("Database initialized successfully (%s).", settings.resolved_database_url)


def check_db_connection() -> dict:
    """Verify active database connectivity and list initialized tables."""
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    inspector = inspect(engine)
    tables = sorted(inspector.get_table_names())
    return {
        "connected": True,
        "dialect": engine.dialect.name,
        "tables": tables,
    }
