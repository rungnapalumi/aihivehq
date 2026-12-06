import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.logging_filters import RedactAuthTokenFilter
from fastapi.staticfiles import StaticFiles

from app.database import init_db
from app.paths import STATIC_DIR
from app.routers import admin, auth_routes, coaching_routes, legal_routes, pages, payments_routes, webhooks
from app.startup_checks import ConfigurationError, validate_settings


@asynccontextmanager
async def lifespan(_: FastAPI):
    logging.getLogger("uvicorn.access").addFilter(RedactAuthTokenFilter())
    validate_settings()
    init_db()
    yield


app = FastAPI(title="AIHive Digital Coach", version="0.2.6-stage26", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

app.include_router(pages.router)
app.include_router(legal_routes.router)
app.include_router(auth_routes.router)
app.include_router(payments_routes.router)
app.include_router(coaching_routes.router)
app.include_router(webhooks.router)
app.include_router(admin.router)


@app.get("/health")
def health():
    return {"status": "ok"}