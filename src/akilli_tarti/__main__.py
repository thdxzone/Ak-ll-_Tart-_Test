import uvicorn

from akilli_tarti.config import get_settings


def main() -> None:
    settings = get_settings()
    uvicorn.run(
        "akilli_tarti.main:create_app",
        factory=True,
        host=settings.host,
        port=settings.port,
        timeout_graceful_shutdown=3,
    )


if __name__ == "__main__":
    main()
