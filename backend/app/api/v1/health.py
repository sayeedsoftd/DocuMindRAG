from datetime import datetime, timezone

from fastapi import APIRouter, status
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.db.init_db import check_db_connection
from app.schemas.common import DatabaseStatus, HealthResponse, ModuleReadiness

router = APIRouter()


@router.get(
    "",
    response_model=HealthResponse,
    summary="Application & database health check",
)
def get_health():
    """Returns live API status, SQLite database connectivity, and module readiness."""
    try:
        db_info = check_db_connection()
        db_status = DatabaseStatus(**db_info)
        overall_status = "ok"
        http_status = status.HTTP_200_OK
    except Exception:
        db_status = DatabaseStatus(connected=False, dialect="unknown", tables=[])
        overall_status = "degraded"
        http_status = status.HTTP_503_SERVICE_UNAVAILABLE

    payload = HealthResponse(
        status=overall_status,
        app_name=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        timestamp=datetime.now(timezone.utc).isoformat(),
        database=db_status,
        config=ModuleReadiness(
            database=db_status.connected,
            auth_secret_configured=settings.is_auth_secret_configured,
            gemini_api_configured=settings.is_gemini_configured,
            embedding_model=settings.embedding_model,
            llm_model=settings.gemini_model,
            chunk_size=settings.chunk_size,
            chunk_overlap=settings.chunk_overlap,
        ),
    )
    return JSONResponse(status_code=http_status, content=payload.model_dump())


@router.get(
    "/db",
    response_model=DatabaseStatus,
    summary="Database connectivity check",
)
def get_db_health():
    """Verifies SQLite connectivity and returns initialized table names."""
    return DatabaseStatus(**check_db_connection())
