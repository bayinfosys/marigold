"""Video-to-text: captioning and visual question answering.

Samples frames uniformly and passes them to a vision-language model.

Settings in models.yaml:

    input_mode    image_frames (default): one image token per frame, for
                  models with multi-image input
                  video: one video token, for models with a video encoder
    max_frames    frames to sample (default 8). Use 4 to 8 for short
                  context windows

Compatible models include:
    llava-hf/llava-onevision-qwen2-7b-ov-hf    input_mode: image_frames
    OpenGVLab/InternVL2-8B                      input_mode: image_frames
    HuggingFaceM4/idefics3-8b-llama3            input_mode: image_frames
    Qwen/Qwen2-VL-7B-Instruct                   input_mode: video
    DAMO-NLP-SG/Video-LLaMA-2-7B-Finetuned      input_mode: video
"""

import logging
import os
from time import perf_counter as clock

import torch

from marigold.core.model_settings import ModelSettings
from marigold.core.schemas import Vid2TxtRequest, Vid2TxtResponse
from marigold.models.standard_loader import ModelLoaderResult, standard_loader
from marigold.core.enums import ModelType
from marigold.core.models import InstructMessage, InstructRole
from marigold.core.outputs import decode_video_frames
from marigold.core.registry import BaseModelHandler, model_spec
from marigold.core.usage import build_usage
from transformers import set_seed

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger(__name__)

DEFAULT_PROMPT     = "Describe what happens in this video."
_VALID_INPUT_MODES = {"image_frames", "video"}


def load_vid2txt(modelname: str, cache_dir: str = None, **kwargs) -> ModelLoaderResult:
    """Load a vision-language model with AutoProcessor and AutoModelForVision2Seq."""
    from transformers import AutoModelForVision2Seq as M
    from transformers import AutoProcessor as T

    return standard_loader(T, M, modelname, cache_dir=cache_dir, **kwargs)


# ---------------------------------------------------------------------------
# Prompt construction
# ---------------------------------------------------------------------------


def _build_prompt_image_frames(frames: list, prompt_text: str) -> tuple:
    """Return (hf_prompt, processor_kwargs) with one image token per frame."""
    hf_prompt = [
        {
            "role": "user",
            "content": (
                [{"type": "image"} for _ in frames]
                + [{"type": "text", "text": prompt_text}]
            ),
        }
    ]
    processor_kwargs = {"images": frames}
    return hf_prompt, processor_kwargs


def _build_prompt_video(frames: list, prompt_text: str) -> tuple:
    """Return (hf_prompt, processor_kwargs) with one video token."""
    hf_prompt = [
        {
            "role": "user",
            "content": [
                {"type": "video"},
                {"type": "text", "text": prompt_text},
            ],
        }
    ]
    processor_kwargs = {"videos": [frames]}
    return hf_prompt, processor_kwargs


# ---------------------------------------------------------------------------
# Handler
# ---------------------------------------------------------------------------


@model_spec(ModelType.VID2TXT, loader=load_vid2txt)
class Vid2TxtModel(BaseModelHandler):

    def __init__(self, modelname: str, settings: ModelSettings):
        super().__init__(modelname, settings)
        self.max_frames = int(self.settings.get("max_frames", 8))
        self.input_mode = str(self.settings.get("input_mode", "image_frames"))

        if self.input_mode not in _VALID_INPUT_MODES:
            logger.warning(
                "'%s' unrecognised input_mode='%s', falling back to 'image_frames'",
                modelname, self.input_mode,
            )
            self.input_mode = "image_frames"

        logger.info(
            "'%s' max_frames=%i input_mode=%s",
            modelname, self.max_frames, self.input_mode,
        )

    def _run(
        self, user_id: str, message_id: str, request: Vid2TxtRequest
    ) -> Vid2TxtResponse:

        T = clock()

        try:
            frames = decode_video_frames(request.input, self.max_frames)
        except (ValueError, RuntimeError) as e:
            logger.error("[%s/%s] video decode failed: %s", user_id, message_id, e)
            raise

        logger.info(
            "[%s/%s] decoded %i frames with '%s'",
            user_id, message_id, len(frames), self.modelname,
        )

        prompt_text = request.prompt or DEFAULT_PROMPT

        if self.input_mode == "image_frames":
            hf_prompt, processor_kwargs = _build_prompt_image_frames(frames, prompt_text)
        else:
            hf_prompt, processor_kwargs = _build_prompt_video(frames, prompt_text)

        try:
            prompt_str = self.processor.apply_chat_template(
                hf_prompt,
                tokenize=False,
                add_generation_prompt=True,
            )
        except Exception as e:
            logger.exception(
                "[%s/%s] apply_chat_template failed: %s", user_id, message_id, e
            )
            raise

        model_inputs = self.processor(
            text=prompt_str,
            return_tensors="pt",
            **processor_kwargs,
        )

        if request.seed is not None:
            set_seed(request.seed)

        T1 = clock()
        with torch.no_grad():
            output_ids = self.model.generate(
                **model_inputs,
                max_new_tokens=request.max_tokens,
            )
        iduration = clock() - T1

        generated_ids = [
            out[len(inp):]
            for inp, out in zip(model_inputs.input_ids, output_ids)
        ]
        outputs = self.processor.batch_decode(
            generated_ids, skip_special_tokens=True
        )

        input_tokens  = model_inputs.input_ids.nelement()
        output_tokens = sum(x.nelement() for x in generated_ids)
        duration      = clock() - T

        logger.info(
            "[%s/%s] '%s' %i frames -> %i tokens in %0.2fs (inference %0.2fs)",
            user_id, message_id, self.modelname,
            len(frames), output_tokens, duration, iduration,
        )

        usage = build_usage(
            user_id          = user_id,
            model_type       = ModelType.VID2TXT,
            modelname        = self.modelname,
            duration         = duration,
            inference        = iduration,
            input_tokens     = input_tokens,
            output_tokens    = output_tokens,
            load_time_ms     = self.load_time_ms,
            model_size_bytes = self.model_size_bytes,
        )

        return Vid2TxtResponse(
            model   = self.modelname,
            choices = [InstructMessage(role=InstructRole.ASSISTANT, content=outputs[0])],
            usage   = usage,
        )
