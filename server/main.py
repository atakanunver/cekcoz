from contextlib import asynccontextmanager

from fastapi import FastAPI

from server import database as db
from server.api import health, jobs, rapor, videos, yayin
from server.utils.logging import setup_logging


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging("api")
    db.init_db()
    yield


app = FastAPI(title="cekcoz", lifespan=lifespan)
for r in (jobs.router, rapor.router, videos.router, yayin.router, health.router):
    app.include_router(r)
