"""API route assembly.

Imports all sub-routers and includes them into a single AWSAPIRouter.
main.py includes this router on the FastAPI app.
"""
from typing import Any

from fastapi import APIRouter

from marigold.core.responses import ErrorResponse

from .apps import router as apps_router
from .catalogue import router as catalogue_router
from .evals import router as evals_router
from .inference import router as inference_router
from .openai import router as openai_router
from .outputs import router as outputs_router
from .status import router as status_router
from .users import router as users_router

router = APIRouter()

# Published error response. Status codes are described in docs/api.md.
ERRORS: dict[int | str, dict[str, Any]] = {"4XX": {"model": ErrorResponse}}

router.include_router(inference_router, tags=["models"], responses=ERRORS)
router.include_router(outputs_router, tags=["outputs"], responses=ERRORS)
router.include_router(users_router, tags=["users"], responses=ERRORS)
router.include_router(catalogue_router, tags=["models"], responses=ERRORS)
router.include_router(apps_router, tags=["apps"], responses=ERRORS)
router.include_router(evals_router, tags=["evals"], responses=ERRORS)
router.include_router(status_router, tags=["status"], responses=ERRORS)
router.include_router(openai_router, tags=["openai"])
