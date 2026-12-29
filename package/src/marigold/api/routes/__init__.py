"""API route assembly.

Imports all sub-routers and includes them into a single AWSAPIRouter.
main.py includes this router on the FastAPI app.
"""
from fastapi import APIRouter

from .apps import router as apps_router
from .catalogue import router as catalogue_router
from .inference import router as inference_router
from .openai import router as openai_router
from .output import router as output_router
from .users import router as users_router

router = APIRouter()

router.include_router(inference_router)
router.include_router(output_router, tags=["polling"])
router.include_router(users_router, tags=["users"])
router.include_router(catalogue_router, tags=["api"])
router.include_router(apps_router, tags=["apps"])
router.include_router(openai_router, tags=["openai"])
