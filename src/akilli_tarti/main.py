import logging
import secrets
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from akilli_tarti import __version__
from akilli_tarti.api import analytics, auth, exports, gateway, live, measurements, pages, profiles, settings
from akilli_tarti.config import Settings, get_settings
from akilli_tarti.container import AppContainer, build_container
from akilli_tarti.scale.source import ScaleSource

logger = logging.getLogger(__name__)
STATIC_DIR = Path(__file__).parent / "web" / "static"
ROUTERS = (
    auth.router,
    gateway.router,
    profiles.router,
    measurements.router,
    analytics.router,
    exports.router,
    settings.router,
    live.router,
    pages.router,
)


def create_app(config: Settings | None = None, source: ScaleSource | None = None) -> FastAPI:
    config = config or get_settings()
    _configure_logging(config.log_level)
    container = build_container(config, source)

    app = FastAPI(title="Akıllı Tartı", version=__version__, lifespan=_lifespan(container))
    app.state.container = container
    app.add_middleware(
        SessionMiddleware,
        secret_key=_session_secret(config),
        session_cookie="akilli_tarti_session",
        max_age=config.session_max_age_days * 24 * 3600,
        same_site="lax",
        https_only=config.session_cookie_secure,
    )
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    for router in ROUTERS:
        app.include_router(router)

    @app.get("/health", tags=["sistem"])
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__, "source": container.ingest.source_name}

    return app


def _lifespan(container: AppContainer) -> Callable[[FastAPI], AbstractAsyncContextManager[None]]:
    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            await container.ingest.stop_session()

    return lifespan


def _session_secret(config: Settings) -> str:
    if config.secret_key:
        return config.secret_key
    logger.warning("SECRET_KEY tanımlı değil; geçici anahtar üretildi, yeniden başlatınca oturumlar kapanır")
    return secrets.token_urlsafe(32)


def _configure_logging(level: str) -> None:
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
