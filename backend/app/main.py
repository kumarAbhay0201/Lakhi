from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .admin import router as admin_router
from .captions import router as captions_router
from .config import get_settings
from .db import close_pool
from .jobs import router as jobs_router
from .library import router as library_router
from .me import router as me_router
from .videos import router as video_router
from .waiting_list import router as waiting_list_router

settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield
    close_pool()


app = FastAPI(
    title="Lakhi API",
    description="Backend API for Lakhi.",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(video_router)
app.include_router(admin_router)
app.include_router(captions_router)
app.include_router(jobs_router)
app.include_router(library_router)
app.include_router(me_router)
app.include_router(waiting_list_router)


@app.get("/health", tags=["system"])
def health_check() -> dict[str, str]:
    return {"status": "ok", "environment": settings.app_env}
