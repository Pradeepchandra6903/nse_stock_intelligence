"""FastAPI application entry point."""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.api.v1 import (
    alerts,
    backtest,
    institutional,
    jobs,
    ml,
    scan,
    strategies,
    universe,
    watchlist,
)
from app.utils import setup_logging

_STATIC_DIR = Path(__file__).resolve().parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    yield


app = FastAPI(
    title="NSE Stock Intelligence",
    description="Institutional-grade NSE stock scanning and multi-factor scoring",
    version=__version__,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(universe.router, prefix="/v1")
app.include_router(strategies.router, prefix="/v1")
app.include_router(scan.router, prefix="/v1")
app.include_router(jobs.router, prefix="/v1")
app.include_router(watchlist.router, prefix="/v1")
app.include_router(ml.router, prefix="/v1")
app.include_router(alerts.router, prefix="/v1")
app.include_router(backtest.router, prefix="/v1")
app.include_router(institutional.router, prefix="/v1")


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "version": __version__}


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(_STATIC_DIR / "index.html")


if _STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(_STATIC_DIR)), name="static")
