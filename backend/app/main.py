import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api import api_router
from app.scheduler import start_scheduler, stop_scheduler
from app.services.content import FileContentUnavailable
from app.services.job_runner import recover_interrupted_jobs

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [%(name)s] %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    recover_interrupted_jobs()
    start_scheduler()
    yield
    stop_scheduler()


app = FastAPI(title="공공데이터 정합성 검토", version="0.1.0", lifespan=lifespan)
app.include_router(api_router)


@app.exception_handler(FileContentUnavailable)
def file_content_unavailable(_: Request, exc: FileContentUnavailable) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content={"detail": str(exc)})


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
