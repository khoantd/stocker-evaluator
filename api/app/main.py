from __future__ import annotations

from fastapi import FastAPI

from .routers import stock_signal, stocks


def create_app() -> FastAPI:
    app = FastAPI(
        title="VN Stock Evaluator API",
        description="HTTP API for vn_stock_evaluator utilities.",
        version="0.1.0",
    )

    app.include_router(stocks.router, prefix="/api")
    app.include_router(stock_signal.router, prefix="/api")

    @app.get("/health", tags=["system"])
    def health_check() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()

