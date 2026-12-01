from fastapi import APIRouter

from app.api.routes import datasets, jobs, versions

api_router = APIRouter(prefix="/api")
api_router.include_router(datasets.summary_router)
api_router.include_router(datasets.router)
api_router.include_router(versions.router)
api_router.include_router(jobs.router)
api_router.include_router(jobs.rules_router)
