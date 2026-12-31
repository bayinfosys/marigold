"""Observation-to-action: vision-language-action (VLA) policies.

Takes an RGB image and an instruction, and returns the model's raw
output. The client decodes and unnormalises actions, using the dataset
statistics supplied with the model.

Settings in models.yaml:

    prompt_template       format string with an {instruction}
                          placeholder. Default: the OpenVLA prompt
    proprioception_mode   text (default) appends request.state to the
                          instruction; none ignores it

Compatible models include:
    openvla/openvla-7b
    openvla/openvla-oft-7b
    any AutoProcessor + AutoModelForVision2Seq VLA model
"""

import logging
import os
from time import perf_counter as clock
from typing import List, Optional

import torch

from marigold.core.model_settings import ModelSettings
from marigold.core.schemas import Obs2ActRequest, Obs2ActResponse
from marigold.models.standard_loader import ModelLoaderResult, standard_loader
from marigold.core.enums import ModelType
from marigold.core.models import InstructMessage, InstructRole
from marigold.core.outputs import decode_image
from marigold.core.registry import BaseModelHandler, model_spec
from marigold.core.usage import build_usage
from transformers import set_seed

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger(__name__)

_DEFAULT_PROMPT_TEMPLATE = (
    "In: What action should the robot take to {instruction}?\nOut:"
)
_DEFAULT_ACTION_DIM  = 7
_VALID_PROPR_MODES   = {"text", "none"}


def load_obs2act(modelname: str, cache_dir: str = None, **kwargs) -> ModelLoaderResult:
    """Load a VLA model."""
    from transformers import AutoModelForVision2Seq as M
    from transformers import AutoProcessor as T

    return standard_loader(T, M, modelname, cache_dir=cache_dir, **kwargs)


def _build_prompt(
    instruction: str,
    state: Optional[List[float]],
    template: str,
    proprioception_mode: str,
) -> str:
    """Return the prompt: the template with instruction and optional state."""
    if state and proprioception_mode == "text":
        state_str = "[" + ", ".join("%.4f" % v for v in state) + "]"
        full_instruction = "%s. Current state: %s" % (instruction, state_str)
    else:
        full_instruction = instruction

    return template.format(instruction=full_instruction)


@model_spec(ModelType.OBS2ACT, loader=load_obs2act)
class Obs2ActModel(BaseModelHandler):

    def __init__(self, modelname: str, settings: ModelSettings):
        super().__init__(modelname, settings)

        self.action_dim      = int(self.settings.get("action_dim", _DEFAULT_ACTION_DIM))
        self.prompt_template = str(self.settings.get("prompt_template", _DEFAULT_PROMPT_TEMPLATE))
        self.propr_mode      = str(self.settings.get("proprioception_mode", "text"))

        if self.propr_mode not in _VALID_PROPR_MODES:
            logger.warning(
                "'%s' unrecognised proprioception_mode='%s', falling back to 'text'",
                modelname, self.propr_mode,
            )
            self.propr_mode = "text"

        logger.info(
            "'%s' action_dim=%i propr_mode=%s",
            modelname, self.action_dim, self.propr_mode,
        )

    def _run(
        self, user_id: str, message_id: str, request: Obs2ActRequest
    ) -> Obs2ActResponse:

        T = clock()

        try:
            image = decode_image(request.image)
        except Exception as e:
            logger.error("[%s/%s] image decode failed: %s", user_id, message_id, e)
            raise ValueError("could not decode observation image") from e

        prompt = _build_prompt(
            request.instruction,
            request.state,
            self.prompt_template,
            self.propr_mode,
        )

        logger.info(
            "[%s/%s] obs2act: instruction='%s' state=%s",
            user_id, message_id,
            request.instruction[:80],
            "yes" if request.state else "no",
        )

        model_inputs = self.processor(
            text=prompt,
            images=image,
            return_tensors="pt",
        )

        if request.seed is not None:
            set_seed(request.seed)

        T1 = clock()
        with torch.no_grad():
            output_ids = self.model.generate(
                **model_inputs,
                max_new_tokens=self.action_dim,
                do_sample=False,
            )
        iduration = clock() - T1

        input_len     = model_inputs.input_ids.shape[1]
        generated_ids = [output_ids[0][input_len:]]

        output_text = self.processor.batch_decode(
            generated_ids, skip_special_tokens=False
        )[0]

        input_tokens  = model_inputs.input_ids.nelement()
        output_tokens = generated_ids[0].nelement()
        duration      = clock() - T

        logger.info(
            "[%s/%s] '%s' raw output='%s' in %0.2fs (inference %0.2fs)",
            user_id, message_id, self.modelname,
            repr(output_text[:80]),
            duration, iduration,
        )

        usage = build_usage(
            user_id          = user_id,
            model_type       = ModelType.OBS2ACT,
            modelname        = self.modelname,
            duration         = duration,
            inference        = iduration,
            input_tokens     = input_tokens,
            output_tokens    = output_tokens,
            load_time_ms     = self.load_time_ms,
            model_size_bytes = self.model_size_bytes,
        )

        return Obs2ActResponse(
            model   = self.modelname,
            choices = [InstructMessage(role=InstructRole.ASSISTANT, content=output_text)],
            usage   = usage,
        )
