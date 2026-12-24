from fastapi import APIRouter

from app.api.v1 import auth, chat, dashboard, documents, health, rag, search, settings, users

api_router = APIRouter()

api_router.include_router(health.router, prefix="/health", tags=["Health"])
api_router.include_router(auth.router, prefix="/auth", tags=["Authentication"])
api_router.include_router(users.router, prefix="/users", tags=["Users"])
api_router.include_router(settings.router, prefix="/settings", tags=["Settings"])
api_router.include_router(dashboard.router, prefix="/dashboard", tags=["Dashboard"])
api_router.include_router(documents.router, prefix="/documents", tags=["Documents"])
api_router.include_router(search.router, prefix="/search", tags=["Semantic Search"])
api_router.include_router(rag.router, prefix="/rag", tags=["RAG Pipeline"])
api_router.include_router(chat.router, prefix="/chat", tags=["AI Chat & RAG"])
