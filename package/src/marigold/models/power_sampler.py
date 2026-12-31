import logging
import threading
from contextlib import contextmanager

import pynvml
import torch

logger = logging.getLogger(__name__)


class ModelVRAMError(Exception):
    """A model does not fit in VRAM."""
    pass


def get_memory_usage() -> int:
    import resource
    return 1 + int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0)


def get_vram_usage() -> int:
    if not torch.cuda.is_available():
        return 0
    try:
        return sum(torch.cuda.memory_allocated(i) for i in range(torch.cuda.device_count()))
    except Exception:
        return 0


def get_vram_state() -> dict:
    """Return current VRAM totals across all visible GPUs. Zeros if unavailable."""
    if not torch.cuda.is_available():
        return {"free_vram_b": 0, "total_vram_b": 0, "usable_vram_b": 0}
    try:
        free_total = 0
        total_total = 0
        for i in range(torch.cuda.device_count()):
            free, total = torch.cuda.mem_get_info(i)
            free_total += free
            total_total += total
        usable = int(free_total * 0.90)
        return {"free_vram_b": free_total, "total_vram_b": total_total, "usable_vram_b": usable}
    except Exception as e:
        logger.warning("failed to get VRAM info: %s", e)
        return {"free_vram_b": 0, "total_vram_b": 0, "usable_vram_b": 0}


# ---------------------------------------------------------------------------
# Parameter extraction by model type
# ---------------------------------------------------------------------------

def _params_from_transformer(model) -> list:
    """Return the named parameters of a transformers or sentence-transformers model.

    Requires model.model to be an nn.Module.
    """
    return list(model.model.named_parameters())


def _params_from_diffusion_pipeline(model) -> list:
    """Return the named parameters of a diffusers DiffusionPipeline.

    Reads the nn.Module entries of .components.
    """
    params = []
    for component_name, component in model.model.components.items():
        if isinstance(component, torch.nn.Module):
            for param_name, param in component.named_parameters():
                params.append((f"{component_name}.{param_name}", param))
    return params


def _params_from_transformers_pipeline(model) -> list:
    """Return the named parameters of a transformers Pipeline's model."""
    return list(model.model.model.named_parameters())


# ---------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------

def _extract_named_parameters(model_name: str, model) -> list:
    """Return the named parameters of model.model.

    Returns none for handlers without weights. Raises NotImplementedError
    for unknown types; add a _params_from_* function and a branch here to
    support a new one.
    """
    from diffusers import DiffusionPipeline
    from transformers import Pipeline

    if model.model is None:
        return []

    if isinstance(model.model, DiffusionPipeline):
        return _params_from_diffusion_pipeline(model)

    if isinstance(model.model, Pipeline):
        return _params_from_transformers_pipeline(model)

    if isinstance(model.model, torch.nn.Module):
        return _params_from_transformer(model)

    raise NotImplementedError(
        "check_model_vram: unhandled model backing type '%s' for '%s'. "
        "Implement a _params_from_* extractor in power_sampler.py and add "
        "an isinstance branch in _extract_named_parameters."
        % (type(model.model).__name__, model_name)
    )


# ---------------------------------------------------------------------------
# VRAM check
# ---------------------------------------------------------------------------

def check_model_vram(model_name: str, model) -> dict[str, int]:
    """Verify that all model parameters are on a GPU.

    Returns {device: bytes}. Raises ModelVRAMError when parameters are on
    "cpu" or "meta"; placement across several GPUs is accepted. The message
    includes tensor count, bytes on and off GPU and memory per device, and is
    returned to clients in 409 responses. Raises NotImplementedError for
    unknown model types.
    """
    named_params = _extract_named_parameters(model_name, model)

    placement: dict[str, int] = {}
    off_gpu = 0

    for _, param in named_params:
        device = str(param.device)
        placement[device] = placement.get(device, 0) + param.numel() * param.element_size()
        off_gpu += param.device.type in ("cpu", "meta")

    if not off_gpu:
        return placement

    off_gpu_bytes = sum(n for device, n in placement.items() if not device.startswith("cuda"))
    on_gpu_bytes = sum(n for device, n in placement.items() if device.startswith("cuda"))

    devices = ", ".join(
        "cuda:%d %.1f of %.1f GB free" % (index, free / 1024**3, total / 1024**3)
        for index, (free, total) in enumerate(
            torch.cuda.mem_get_info(i) for i in range(torch.cuda.device_count())
        )
    )

    message = "'%s' did not fit on GPU: %d tensors (%.1f GB) off GPU, %.1f GB on GPU; %s" % (
        model_name,
        off_gpu,
        off_gpu_bytes / 1024**3,
        on_gpu_bytes / 1024**3,
        devices,
    )

    logger.critical("%s", message)
    raise ModelVRAMError(message)


class PowerSampler:
    """Sample GPU power through NVML during a request.

    Runs in a background thread. Power is summed over all visible devices.
    Readings are device totals: with concurrent requests, they include all
    activity on the GPUs.
    """

    def __init__(self, interval: float = 0.1):
        self._interval = interval
        self._stop = threading.Event()
        self._readings: list[int] = []  # milliwatts, summed across all GPUs per tick
        self._nvml_handles: list = []

        if torch.cuda.is_available():
            try:
                pynvml.nvmlInit()
                self._nvml_handles = [
                    pynvml.nvmlDeviceGetHandleByIndex(i)
                    for i in range(torch.cuda.device_count())
                ]
            except Exception as e:
                logger.warning("NVML init failed, power sampling disabled: %s", e)

    def _run(self):
        while not self._stop.wait(timeout=self._interval):
            if self._nvml_handles:
                try:
                    total_mw = sum(
                        pynvml.nvmlDeviceGetPowerUsage(handle)
                        for handle in self._nvml_handles
                    )
                    self._readings.append(total_mw)
                except Exception as e:
                    logger.warning("power sample failed: %s", e)

    @property
    def peak_watts(self) -> float:
        return max(self._readings, default=0) / 1000.0 if self._readings else 0.0

    @property
    def mean_watts(self) -> float:
        return (
            (sum(self._readings) / len(self._readings) / 1000.0)
            if self._readings
            else 0.0
        )

    @contextmanager
    def sample(self):
        """Context manager for one sampling window. Resets previous readings."""
        self._readings = []
        self._stop.clear()

        if torch.cuda.is_available():
            for i in range(torch.cuda.device_count()):
                torch.cuda.reset_peak_memory_stats(i)
            self.vram_usage = get_vram_usage()
        else:
            self.vram_usage = 0

        thread = threading.Thread(target=self._run, daemon=True)
        thread.start()

        try:
            yield self
        finally:
            self._stop.set()
            thread.join(timeout=2)

        if torch.cuda.is_available():
            self.max_vram_usage = sum(
                torch.cuda.max_memory_allocated(i)
                for i in range(torch.cuda.device_count())
            )
        else:
            self.max_vram_usage = 0

    def as_usage_fields(self) -> dict:
        """Return the readings as ModelUsageStats fields.

        Add new metrics here and in ModelUsageStats.
        """
        return {
            "power_watts_peak":    self.peak_watts,
            "power_watts_mean":    self.mean_watts,
            "vram_usage_bytes_peak": self.max_vram_usage,
            "vram_usage_bytes":    self.vram_usage,
            "memory_usage":        get_memory_usage(),
        }

    def shutdown(self):
        """Shut down NVML. Call once per model load, not per request."""
        if self._nvml_handles:
            try:
                pynvml.nvmlShutdown()
            except Exception:
                pass
