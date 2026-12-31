"""Model handler registry.

Defines ModelSpec, the @model_spec decorator and BaseModelHandler.
Handler modules register themselves on import. Request and response types
are declared in model_types.py.
"""
import logging
import os
from abc import ABC, abstractmethod
from dataclasses import dataclass
from time import perf_counter as clock
from typing import Any, Callable, Dict, Type

from marigold.core.enums import ModelType
from marigold.core.model_types import MODEL_TYPES, OutputField
from marigold.core.outputs import write_binary_output
from marigold.core.model_settings import ModelSettings

logger = logging.getLogger(__name__)


@dataclass
class ModelSpec:
    """Loader and handler class of a model type. Created by @model_spec."""

    model_type: ModelType
    handler_class: Type
    loader: Callable
    request_model: Type
    response_model: Type
    output_fields: tuple[OutputField, ...]


# {ModelType.value: ModelSpec}, populated by @model_spec on import.
_SPECS: Dict[str, ModelSpec] = {}


def model_spec(model_type: ModelType, loader: Callable):
    """Register a handler class for a model type.

    Raises ValueError on import if the type is already registered or is not
    in MODEL_TYPES.

    Usage::

        @model_spec(ModelType.TEXT_EVAL, loader=load_text_eval)
        class TextEvalModel(BaseModelHandler):
            ...
    """

    def decorator(cls):
        key = model_type.value
        if key in _SPECS:
            raise ValueError(
                "ModelType '%s' is already registered by %s"
                % (key, _SPECS[key].handler_class.__name__)
            )
        if model_type not in MODEL_TYPES:
            raise ValueError("ModelType '%s' has no entry in MODEL_TYPES" % key)

        declared = MODEL_TYPES[model_type]
        cls._model_type = model_type
        _SPECS[key] = ModelSpec(
            model_type=model_type,
            handler_class=cls,
            loader=loader,
            request_model=declared.request_model,
            response_model=declared.response_model,
            output_fields=declared.output_fields,
        )
        return cls

    return decorator


class BaseModelHandler(ABC):
    """Base class of model handlers.

    Subclasses implement _run(). process() validates the request and calls
    it; do not override process().

    The constructor calls the registered loader with settings and sets
    self.processor, self.model and self.settings. processor may be None.
    """

    def __init__(self, modelname: str, settings: ModelSettings):
        self.modelname = modelname
        self.settings = settings
        cache_dir = os.getenv("CACHE_DIR", "/models")

        spec = _SPECS[self._model_type.value]  # set by decorator
        T = clock()

        try:
            result = spec.loader(self.modelname, cache_dir, settings=settings)
        except Exception:
            logger.exception("%s an exception on load", self.modelname)
            raise

        self.processor = result.processor
        self.model = result.model
        self.load_time_ms = result.load_time_ms
        self.model_size_bytes = result.model_size_bytes
        logger.info("'%s' loaded in %0.2fs", modelname, clock() - T)

    def write_output(self, field_name: str, data: bytes, message_id: str):
        """Store a binary output field. Return an OutputReference.

        The MIME type is taken from the type's output_fields. Raises ValueError
        for undeclared fields.
        """
        spec = _SPECS[self._model_type.value]
        field = next(
            (f for f in spec.output_fields if f.name == field_name), None
        )

        if field is None:
            raise ValueError(
                "output field '%s' not declared in MODEL_TYPES for '%s'"
                % (field_name, spec.model_type.value)
            )

        return write_binary_output(
            message_id=message_id,
            model_type=self._model_type,
            field_name=field_name,
            data=data,
            mimetype=field.mimetype.value,
        )

    def process(self, user_id: str, message_id: str, request: Any) -> Any:
        """Validate a request dictionary and run inference. Does not store the result."""
        spec = _SPECS[self._model_type.value]
        validated = spec.request_model.model_validate(request)

        return self._run(user_id, message_id, validated)

    @abstractmethod
    def _run(self, user_id: str, message_id: str, request: Any) -> Any:
        """Run inference. Return a response model instance.

        user_id      caller identifier, for logging and usage
        message_id   job identifier, used in output keys
        request      request model instance of the type in MODEL_TYPES
        """

    def unload(self) -> None:
        """Release the model and free GPU memory. The instance is unusable afterwards.

        Handlers with further references (self.pipe, self.embedder) must
        override this method and delete them before calling super().unload().
        """
        import gc
        import torch

        if hasattr(self, "model") and self.model is not None:
            del self.model
            self.model = None

        if hasattr(self, "processor") and self.processor is not None:
            del self.processor
            self.processor = None

        gc.collect()

        if torch.cuda.is_available():
            torch.cuda.empty_cache()

        logger.info("'%s' unloaded", self.modelname)
