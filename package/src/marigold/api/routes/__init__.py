"""API route assembly.

Imports all sub-routers and includes them into a single AWSAPIRouter.
main.py includes this router on the FastAPI app.
"""
from fastapi import APIRouter

from .apps import router as apps_router
from .catalogue import router as catalogue_router
from .evals import router as evals_router
from .inference import router as inference_router
from .openai import router as openai_router
from .outputs import router as outputs_router
from .status import router as status_router
from .users import router as users_router

router = APIRouter()

router.include_router(inference_router, tags=["models"])
router.include_router(outputs_router, tags=["outputs"])
router.include_router(users_router, tags=["users"])
router.include_router(catalogue_router, tags=["models"])
router.include_router(apps_router, tags=["apps"])
router.include_router(evals_router, tags=["evals"])
router.include_router(status_router, tags=["status"])
router.include_router(openai_router, tags=["openai"])
