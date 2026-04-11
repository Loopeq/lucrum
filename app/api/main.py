from __future__ import annotations

from fastapi import FastAPI

from app.api.routes import router as api_router
from app.api.setup import lifespan, setup_cors
from app.core.config import settings


def create_app() -> FastAPI:
    app = FastAPI(title="Lucrum API", lifespan=lifespan)
    setup_cors(app)
    app.include_router(api_router)
    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.api.main:create_app",
        factory=True,
        host=settings.api_host,
        port=settings.api_port,
        reload=settings.api_reload,
    )
