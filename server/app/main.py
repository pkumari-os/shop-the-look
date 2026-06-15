from pathlib import Path
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from app.core.config import get_settings
from app.core.error_handlers import (
    drilldown_error_handler,
    generic_error_handler,
    validation_error_handler,
)
from app.core.exceptions import DrillDownError
from app.core.lifecycle import bootstrap_qdrant, init_app_state
from app.core.logging import setup_logging
from app.core.middleware import AccessLogMiddleware, RequestIdMiddleware
from app.core.rate_limit import limiter
from app.routers import ecommerce, health

setup_logging()

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    bootstrap_qdrant(app, settings)
    yield


app = FastAPI(
    title="ShopTheLook",
    version=settings.app_version,
    description="Fashion identification and product search",
    lifespan=lifespan,
)

app.state.limiter = limiter
init_app_state(app, settings)

app.add_middleware(AccessLogMiddleware)
app.add_middleware(RequestIdMiddleware)
app.add_middleware(SlowAPIMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_exception_handler(DrillDownError, drilldown_error_handler)
app.add_exception_handler(RequestValidationError, validation_error_handler)
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_exception_handler(Exception, generic_error_handler)

app.include_router(health.router)
app.include_router(ecommerce.router)

storage_dir = Path(settings.storage_dir)
storage_dir.mkdir(parents=True, exist_ok=True)
app.mount("/generated", StaticFiles(directory=str(storage_dir)), name="generated")
