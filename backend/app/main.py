from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.api.v1 import auth as auth_router
from app.api.v1 import chat as chat_router
from app.api.v1 import dashboard as dashboard_router
from app.api.v1 import documents as documents_router
from app.api.v1 import rag as rag_router
from app.api.v1 import search as search_router
from app.api.v1 import settings as settings_router
from app.core.config import settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import setup_logging
from app.db.init_db import init_db

setup_logging(debug=settings.debug)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Startup and shutdown lifecycle hooks."""
    logger.info("Starting %s v%s (%s)", settings.app_name, settings.app_version, settings.app_env)
    init_db()
    yield
    logger.info("Shutting down %s", settings.app_name)


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "Modular backend API for **RAG from Scratch — AI Document Intelligence Platform**. "
            "Built without LangChain or LlamaIndex."
        ),
        docs_url="/docs" if settings.enable_docs else None,
        redoc_url="/redoc" if settings.enable_docs else None,
        openapi_url="/openapi.json" if settings.enable_docs else None,
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def add_security_headers(request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy", "geolocation=(), microphone=(), camera=()"
        )
        return response

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Accept"],
    )

    register_exception_handlers(app)

    app.include_router(api_router, prefix=settings.api_v1_prefix)
    # Also mount canonical /api/auth and /api/documents paths
    app.include_router(
        auth_router.router,
        prefix=f"{settings.api_prefix}/auth",
        tags=["Authentication"],
    )
    app.include_router(
        documents_router.router,
        prefix=f"{settings.api_prefix}/documents",
        tags=["Documents"],
    )
    app.include_router(
        search_router.router,
        prefix=f"{settings.api_prefix}/search",
        tags=["Semantic Search"],
    )
    app.include_router(
        rag_router.router,
        prefix=f"{settings.api_prefix}/rag",
        tags=["RAG Pipeline"],
    )
    app.include_router(
        chat_router.router,
        prefix=f"{settings.api_prefix}/chat",
        tags=["AI Chat & RAG"],
    )
    app.include_router(
        settings_router.router,
        prefix=f"{settings.api_prefix}/settings",
        tags=["Settings"],
    )
    app.include_router(
        dashboard_router.router,
        prefix=f"{settings.api_prefix}/dashboard",
        tags=["Dashboard"],
    )

    @app.get("/", tags=["Root"], summary="API Root")
    def read_root():
        return {
            "name": settings.app_name,
            "version": settings.app_version,
            "status": "running",
            "docs": "/docs",
            "health": f"{settings.api_v1_prefix}/health",
        }

    return app


app = create_app()
