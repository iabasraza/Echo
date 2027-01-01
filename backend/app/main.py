from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse

from app.api import router
from app.chat import ChatService, router as chat_router
from app.database import Database
from app.llm import LLMProvider, LLMSettings, OpenAIProvider
from app.observability import RequestLoggingMiddleware, configure_request_logging
from app.preparation import Preparation, router as preparation_router
from app.retrieval import EmbeddingProvider, RetrievalService
from app.security import ApiTokenMiddleware, RequestLimits, load_api_token, require_https
from app.sessions import router as session_router
from app.settings import ContextSettings, load_runtime_settings, router as settings_router


DEFAULT_DATABASE = Path(__file__).resolve().parents[1] / "data/profiles/echo.db"


def create_app(
    database_path: Path = DEFAULT_DATABASE, *, embedder: EmbeddingProvider | None = None,
    llm_provider: LLMProvider | None = None, api_token: str | None = None,
) -> FastAPI:
    env_path = Path(__file__).resolve().parents[1] / ".env"
    resolved_token = load_api_token(env_path) if api_token is None else api_token.strip()

    https = require_https(env_path)
    if https and not resolved_token:
        raise ValueError("HTTPS mode requires ECHO_API_TOKEN.")

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        configure_request_logging()
        database = Database(database_path)
        database.initialize()
        application.state.database = database
        application.state.retrieval = RetrievalService(database, embedder)
        application.state.preparation = Preparation(application.state.retrieval)
        if llm_provider is None:
            saved_llm, context = load_runtime_settings(database, LLMSettings.load(env_path))
            provider: LLMProvider = OpenAIProvider(saved_llm)
        else:
            _, context = load_runtime_settings(database, LLMSettings())
            provider = llm_provider
        application.state.chat = ChatService(application.state.retrieval, provider, context)
        try:
            yield
        finally:
            database.engine.dispose()

    application = FastAPI(title="Echo API", version="0.18.0", lifespan=lifespan,
                          dependencies=[Depends(RequestLimits())])
    application.add_middleware(ApiTokenMiddleware, api_token=resolved_token, require_https=https)
    application.add_middleware(RequestLoggingMiddleware)
    application.include_router(router)
    application.include_router(chat_router)
    application.include_router(session_router)
    application.include_router(preparation_router)
    application.include_router(settings_router)

    @application.exception_handler(Exception)
    async def unexpected_error(request: Request, _error: Exception):
        return JSONResponse(
            status_code=500,
            content={"detail": "Unexpected server error. Please retry or report the request reference."},
            headers={"X-Request-ID": request.state.request_id},
        )

    @application.get("/health")
    async def health() -> dict[str, str]:
        """Confirm that the API is running and can handle requests."""
        return {"status": "ok"}

    return application


app = create_app()
