"""FastAPI application entrypoint serving REST endpoints and the frontend workspace."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes import router as api_router
from app.config import FRONTEND_DIR


def create_app() -> FastAPI:
    app = FastAPI(
        title="Bukhara | AI Review Intelligence",
        description="Hybrid Python + Groq API review theme summariser and human-in-the-loop response manager.",
        version="1.0.0",
    )

    @app.exception_handler(Exception)
    async def safe_unhandled_exception_handler(_request: Request, _exc: Exception) -> JSONResponse:
        # Never leak stack traces or internal environment variables to end users
        return JSONResponse(
            status_code=500,
            content={"detail": "An unexpected server error occurred. Please try again."},
        )

    app.include_router(api_router)

    if FRONTEND_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

        @app.get("/")
        def serve_index() -> FileResponse:
            return FileResponse(
                str(FRONTEND_DIR / "index.html"),
                headers={"Cache-Control": "no-store"},
            )

    return app


app = create_app()
