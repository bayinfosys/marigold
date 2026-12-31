"""Image-to-text: captioning, OCR, visual question answering.

Takes a base64 image and an optional prompt. The default is
DEFAULT_PROMPT.

Compatible models:
    any AutoProcessor + AutoModelForVision2Seq (LLaVA, Idefics, PaliGemma)
"""

import logging
import os
from time import perf_counter as clock

import torch
from marigold.core.model_settings import ModelSettings
from marigold.core.schemas import Img2TxtRequest, Img2TxtResponse
from marigold.models.standard_loader import ModelLoaderResult, standard_loader
from marigold.core.enums import ModelType
from marigold.core.models import InstructMessage, InstructRole
from marigold.core.outputs import decode_image
from marigold.core.registry import BaseModelHandler, model_spec
from marigold.core.usage import build_usage
from transformers import set_seed

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger(__name__)

DEFAULT_PROMPT = "Describe this image."


def load_img2txt(modelname: str, cache_dir: str = None, **kwargs) -> ModelLoaderResult:
    """Load an image-to-text model."""
    from transformers import AutoModelForImageTextToText as M
    from transformers import AutoProcessor as T

    return standard_loader(T, M, modelname, cache_dir=cache_dir, **kwargs)


def _build_hf_prompt(request: Img2TxtRequest) -> tuple:
    """Return (hf_prompt, images, prompt_text) from a request.

    hf_prompt     messages for processor.apply_chat_template
    images        PIL Images
    prompt_text   plain prompt, for processors without a chat template
    """
    prompt_text = request.prompt or DEFAULT_PROMPT

    try:
        image = decode_image(request.input)
    except Exception as e:
        logger.error("failed to decode image input [%s]", str(e))
        raise ValueError("invalid image input") from e

    hf_prompt = [
        {
            "role": "user",
            "content": [
                {"type": "image"},
                {"type": "text", "text": prompt_text},
            ],
        }
    ]

    return hf_prompt, [image], prompt_text


@model_spec(ModelType.IMG2TXT, loader=load_img2txt)
class Img2TxtModel(BaseModelHandler):

    def __init__(self, modelname: str, settings: ModelSettings):
        super().__init__(modelname, settings)

    def _run(
        self, user_id: str, message_id: str, request: Img2TxtRequest
    ) -> Img2TxtResponse:
        T = clock()

        hf_prompt, images, prompt_text = _build_hf_prompt(request)

        logger.info("[%s/%s] prompt: '%s'", user_id, message_id, hf_prompt)

        if getattr(self.processor, "chat_template", None):
            try:
                prompt_str = self.processor.apply_chat_template(
                    hf_prompt,
                    return_tensors=None,
                    tokenize=False,
                    add_generation_prompt=True,
                )
            except Exception as e:
                logger.exception(
                    "[%s/%s] apply_chat_template failed [%s]", user_id, message_id, str(e)
                )
                raise
        else:
            # No chat template (e.g. PaliGemma2): pass the prompt directly.
            # The processor inserts image tokens.
            logger.info(
                "[%s/%s] '%s' has no chat template, using flat prompt",
                user_id, message_id, self.modelname,
            )
            prompt_str = prompt_text

        model_inputs = self.processor(
            text=prompt_str,
            images=images,
            return_tensors="pt",
        )
        model_inputs = model_inputs.to(self.model.device)   # ensure device compat

        if request.seed:
            set_seed(request.seed)

        T1 = clock()
        with torch.no_grad():
            model_outputs = self.model.generate(
                **model_inputs,
                max_new_tokens=request.max_tokens,
            )
        iduration = clock() - T1

        generated_ids = [
            output_ids[len(input_ids):]
            for input_ids, output_ids in zip(model_inputs.input_ids, model_outputs)
        ]

        outputs = self.processor.batch_decode(generated_ids, skip_special_tokens=True)

        input_tokens = model_inputs.input_ids.nelement()
        output_tokens = sum(x.nelement() for x in generated_ids)
        duration = clock() - T

        logger.info(
            "[%s/%s] '%s' %i tokens [in=%i out=%i] in %0.2fs",
            user_id,
            message_id,
            self.modelname,
            input_tokens + output_tokens,
            input_tokens,
            output_tokens,
            duration,
        )

        usage = build_usage(
            user_id=user_id,
            model_type=ModelType.IMG2TXT,
            modelname=self.modelname,
            duration=duration,
            inference=iduration,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            load_time_ms=self.load_time_ms,
            model_size_bytes=self.model_size_bytes,
        )

        return Img2TxtResponse(
            model=self.modelname,
            choices=[InstructMessage(role=InstructRole.ASSISTANT, content=outputs[0])],
            usage=usage,
        )
