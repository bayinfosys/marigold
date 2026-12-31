"""Hugging Face model loaders.

Used by worker handlers (local_files_only=True) and by the cache builder
(local_files_only=False). Loaders return a ModelLoaderResult.

standard_loader() implements the tokenizer or processor plus model
pattern. Loaders for specific model types select the transformers
classes and call it.
"""
import logging
import os
from dataclasses import dataclass
from time import perf_counter as clock
from typing import Any

import torch
from transformers import BitsAndBytesConfig

from marigold.core.model_settings import ModelSettings


logger = logging.getLogger(__name__)
logger.setLevel(os.getenv("LOG_LEVEL") or "INFO")


class ModelNotFoundError(Exception):
    pass


def env_flag(name: str, default: bool = False) -> bool:
    """Read a boolean environment variable.

    True for 1, true, yes and on, case-insensitive. Returns the default when
    the variable is unset or empty.
    """
    raw = os.getenv(name, "").strip().lower()

    if not raw:
        return default

    return raw in ("1", "true", "yes", "on")


def check_4bit(modelname: str, load_in_4bit: bool) -> None:
    """Raise if 4-bit loading is requested without a CUDA device. Required by bitsandbytes."""
    if load_in_4bit and not torch.cuda.is_available():
        raise RuntimeError(
            "'%s': load_in_4bit needs a GPU, and this worker has no CUDA device" % modelname
        )


# ---------------------------------------------------------------------------
# VRAM utilities
# ---------------------------------------------------------------------------


def get_max_memory() -> dict | None:
    """Return max_memory for device_map='auto': 90% of free VRAM per GPU. None on CPU."""
    if not torch.cuda.is_available():
        return None

    max_memory = {}
    for i in range(torch.cuda.device_count()):
        try:
            free, _ = torch.cuda.mem_get_info(i)
            max_memory[i] = int(free * 0.90)
        except Exception as e:
            logger.warning("failed to get VRAM info for device %d: %s", i, e)

    return max_memory or None


# ---------------------------------------------------------------------------
# Result type
# ---------------------------------------------------------------------------


@dataclass
class ModelLoaderResult:
    """Loader return value.

    processor   tokenizer or image processor. None for sentence-transformers
                and pipeline objects.
    model       model, pipeline or SentenceTransformer

    BaseModelHandler.__init__ assigns both to the handler.
    """

    processor: Any
    model: Any
    model_size_bytes: int = 0
    load_time_ms: int = 0

# ---------------------------------------------------------------------------
# Shared functions for diffusers
# ---------------------------------------------------------------------------

def _pipeline_footprint(pipe) -> int:
    """Return the memory footprint of a pipeline's transformer or unet. Zero if neither exists."""
    for attr in ("transformer", "unet"):
        component = getattr(pipe, attr, None)
        if component is None:
            continue
        try:
            return component.get_memory_footprint()
        except AttributeError:
            continue
    return 0


def load_diffusion_pipeline(
    modelname: str,
    cache_dir: str = None,
    quant_config = None,
    device_map: dict = None,
    **load_overrides,
) -> ModelLoaderResult:
    """Load a diffusers DiffusionPipeline.

    Used by txt2img, txt2vid, img2vid and vid2vid. The pipeline class is read
    from the model config.

    Placement:
      quantised     .to() per component
      multiple GPUs device_map="balanced"
      single GPU    .to(target)

    device_map maps component names to devices, for example
    {"transformer": "cuda:0", "text_encoder": "cuda:1"}. Applies to quantised
    models only. Default: cuda:0.
    """
    from diffusers import DiffusionPipeline

    has_cuda  = torch.cuda.is_available()
    gpu_count = torch.cuda.device_count() if has_cuda else 0
    dtype     = torch.float16 if has_cuda else torch.float32
    local_files_only = env_flag("HF_HUB_OFFLINE", True)

    logger.info(
        "loading '%s' -- cuda=%s gpus=%d dtype=%s quantised=%s",
        modelname, has_cuda, gpu_count, dtype, quant_config is not None,
    )

    T0 = clock()

    load_kwargs = dict(
        cache_dir        = cache_dir,
        dtype      = dtype,
        local_files_only = local_files_only,
        **load_overrides,
    )

    if quant_config is not None:
        load_kwargs["quantization_config"] = quant_config
        pipe = DiffusionPipeline.from_pretrained(modelname, **load_kwargs)

        for name, component in pipe.components.items():
            if isinstance(component, torch.nn.Module):
                component.to((device_map or {}).get(name, "cuda:0"))

    elif gpu_count > 1:
        load_kwargs["device_map"] = "balanced"
        pipe = DiffusionPipeline.from_pretrained(modelname, **load_kwargs)

    else:
        target = "cuda" if has_cuda else "cpu"
        pipe = DiffusionPipeline.from_pretrained(modelname, **load_kwargs).to(target)

    load_time = int((clock() - T0) * 1000)
    logger.info("loaded '%s' pipeline in %0.2fs", modelname, load_time / 1000.0)

    return ModelLoaderResult(
        processor        = None,
        model            = pipe,
        model_size_bytes = _pipeline_footprint(pipe),
        load_time_ms     = load_time,
    )

# ---------------------------------------------------------------------------
# Standard loader
# ---------------------------------------------------------------------------


def standard_loader(
    TokenizerClass,
    ModelClass,
    modelname: str,
    cache_dir: str = None,
    local_files_only: bool = True,
    *,
    settings: ModelSettings,
    **model_kwargs
) -> ModelLoaderResult:
    """Load a tokenizer or processor and a model with from_pretrained.

    TokenizerClass and ModelClass are Hugging Face Auto classes.

    Settings:
      load_in_4bit, low_cpu_mem_usage   model
      use_fast, trust_remote_code       model and tokenizer

    model_kwargs are passed to ModelClass.from_pretrained().
    """
    use_fast = bool(settings.use_fast)
    remote_code = bool(settings.trust_remote_code)
    load_in_4bit = bool(settings.load_in_4bit)
    low_cpu_mem_usage = bool(settings.low_cpu_mem_usage)

    check_4bit(modelname, load_in_4bit)

    T0 = clock()

    try:
        processor = TokenizerClass.from_pretrained(
            modelname,
            cache_dir=cache_dir,
            use_fast=use_fast,
            trust_remote_code=remote_code,
            local_files_only=local_files_only,
        )
    except OSError as e:
        logger.error("'%s' not in local cache [%s]", modelname, str(e))
        raise ModelNotFoundError("'%s': %s: %s" % (modelname, type(e).__name__, e)) from e
    except Exception as e:
        logger.exception("'%s' tokenizer load failed [%s]", modelname, str(e))
        raise ModelNotFoundError("'%s': %s: %s" % (modelname, type(e).__name__, e)) from e

    logger.info("loaded '%s' tokenizer in %0.2fs", modelname, clock() - T0)
    T0 = clock()

    # quantise the model as required
    quantization_config = BitsAndBytesConfig(load_in_4bit=True, llm_int8_enable_fp32_cpu_offload=True) if load_in_4bit else None

    try:
        model = ModelClass.from_pretrained(
            modelname,
            cache_dir=cache_dir,
            trust_remote_code=remote_code,
            local_files_only=local_files_only,
            low_cpu_mem_usage=low_cpu_mem_usage,
            quantization_config=quantization_config,
            device_map="auto",
            max_memory=get_max_memory(),
            **model_kwargs,
        )
    except OSError as e:
        logger.error("'%s' not in local cache [%s]", modelname, str(e))
        raise ModelNotFoundError("'%s': %s: %s" % (modelname, type(e).__name__, e)) from e
    except Exception as e:
        logger.exception("'%s' model load failed [%s]", modelname, str(e))
        raise ModelNotFoundError("'%s': %s: %s" % (modelname, type(e).__name__, e)) from e

    try:
        model.eval()
    except Exception as e:
        logger.warning("model.eval() failed [%s]", str(e))

    try:
        footprint = model.get_memory_footprint()
    except Exception:
        footprint = 0

    load_time = int((clock() - T0) * 1000)

    logger.info(
        "loaded '%s' model in %0.2fs footprint=%ib dtype=%s",
        modelname,
        load_time/1000.,
        footprint,
        getattr(getattr(model, "config", None), "dtype", "unknown"),
    )

    return ModelLoaderResult(processor=processor, model=model, model_size_bytes=footprint, load_time_ms=load_time)


# ---------------------------------------------------------------------------
# Type-specific loaders
# ---------------------------------------------------------------------------


def load_txt2audio(modelname: str, cache_dir: str = None, **kwargs) -> ModelLoaderResult:
    """Load a text-to-audio model."""
    from transformers import AutoModelForTextToWaveform as M
    from transformers import AutoTokenizer as T

    return standard_loader(T, M, modelname, cache_dir=cache_dir, **kwargs)


def load_img2mesh(modelname: str, **kwargs) -> ModelLoaderResult:
    # stub: no compatible model available yet
    raise NotImplementedError("img2mesh loader not implemented")
