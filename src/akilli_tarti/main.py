import logging
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from akilli_tarti import __version__
from akilli_tarti.api import analytics, exports, live, measurements, pages, profiles, settings
from akilli_tarti.config import Settings, get_settings
from akilli_tarti.container import AppContainer, build_container
from akilli_tarti.scale.source import ScaleSource

STATIC_DIR = Path(__file__).parent / "web" / "static"
ROUTERS = (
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


def _configure_logging(level: str) -> None:
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
