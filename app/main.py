from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from sqlalchemy.orm import sessionmaker

from app.config import Settings, get_settings
from app.db import Base, build_engine
from app.processing import DEFAULT_HANDLERS, EventProcessor, Handler
from app.routers import admin, webhooks

_DOCS_PATHS = ("/docs", "/openapi.json")


def create_app(
    settings: Settings | None = None, handlers: Mapping[str, Handler] | None = None
) -> FastAPI:
    settings = settings or get_settings()
    engine = build_engine(settings.database_url)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    processor = EventProcessor(session_factory, handlers or DEFAULT_HANDLERS)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        Base.metadata.create_all(engine)
        # Eventos que ficaram pendentes (ex.: queda do processo) são retomados no start.
        processor.process_pending()
        yield
        engine.dispose()

    app = FastAPI(
        title="Webhook Gateway",
        version="1.0.0",
        lifespan=lifespan,
        docs_url="/docs" if settings.enable_docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.enable_docs else None,
    )
    app.state.settings = settings
    app.state.session_factory = session_factory
    app.state.processor = processor

    @app.middleware("http")
    async def security_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Cache-Control"] = "no-store"
        if not request.url.path.startswith(_DOCS_PATHS):
            response.headers["Content-Security-Policy"] = (
                "default-src 'none'; frame-ancestors 'none'"
            )
        return response

    app.include_router(webhooks.router)
    app.include_router(admin.router)

    @app.get("/health", tags=["health"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app
