"""Request and response schemas of every model type, and the submission and polling envelopes."""

from datetime import datetime
from typing import Any, Dict, Generic, List, Literal, Optional, TypeVar

from pydantic import BaseModel, Field, field_validator
from marigold.core.models import (Embedding, EmbeddingQuantization, InstructMessage,
                           InstructMessages, OutputReference)
from marigold.core.enums import StatusCode

from enum import Enum

T = TypeVar("T")


#
#
#

class ModelUsageStats(BaseModel):
    """Timing and resource statistics of one request.

    Fields that do not apply to a model type are zero or null.
    """

    duration:     int = Field(..., description="total process duration in milliseconds")
    inference:    int = Field(..., description="model inference duration in milliseconds")
    input_tokens: int = Field(0,   description="number of input tokens")
    output_tokens: int = Field(0,   description="number of output tokens")
    memory_usage: int = Field(0, description="peak process memory in KB")
    load_time_ms:     int = Field(0,   description="model load time in ms")
    model_size_bytes: int = Field(0,   description="model size in bytes")
    vram_usage_bytes: int = Field(0,   description="VRAM allocated during inference bytes")
    vram_usage_bytes_peak: int = Field(0, description="peak VRAM allocated during inference, bytes")
    power_watts_peak: float = Field(0.0, description="peak GPU power draw during inference, watts")
    power_watts_mean: float = Field(0.0, description="mean GPU power draw during inference, watts")
    cpu_offload_bytes: int = Field(0, description="model bytes offloaded off-GPU at load time")
    worker_id: str = Field("", description="identifier of the worker that ran this inference")
    application_id: str = Field("", description="application that submitted this request")
    hostname: str = Field("", description="hostname of the instance processing this request")


class ModelResponse(BaseModel):
    """Base of all model responses: model identifier and usage."""
    model: str
    usage: ModelUsageStats


class GenerativeResponse(ModelResponse):
    """Base of generative responses: adds creation time and finish reason.

    Embedding and evaluation responses use ModelResponse.
    """
    created: str = Field(
        default_factory=lambda: str(int(datetime.now().timestamp()))
    )
    finish_reason: str = "stop"


# ---------------------------------------------------------------------------
# Submission and polling envelope types
# ---------------------------------------------------------------------------


class SubmissionResponse(BaseModel):
    """Response to a submission.

    status is present when a stored result exists and no job was queued.
    """

    message_id: str
    status: Optional[str] = None


class PollResponse(BaseModel, Generic[T]):
    """Response of GET /outputs/{message_id}.

    HTTP status: 202 pending, 200 complete or failed. Unknown jobs return 404
    and an ErrorResponse.

    status   queued, processing, complete or error
    result   present when status is complete or error
    code     present when status is error
    """

    status: str
    message_id: str
    result: Optional[T] = None
    expires_at: Optional[datetime] = None
    code: StatusCode = StatusCode.OK

    @property
    def ended(self) -> bool:
        return self.status in ("complete", "error")


class DeleteCacheResponse(BaseModel):
    status: Literal["ok"] = "ok"
    message: str = "deleted"
    message_id: str


# ---------------------------------------------------------------------------
# Base request class
# ---------------------------------------------------------------------------


class EncryptionMethod(str, Enum):
    ECIES_SECP256K1_AES256GCM = "ecies-secp256k1-aes256gcm"


class EncryptionParams(BaseModel):
    method: EncryptionMethod = EncryptionMethod.ECIES_SECP256K1_AES256GCM
    pubkey: str    # base64-encoded secp256k1 compressed public key (33 bytes)

    @field_validator("pubkey")
    @classmethod
    def validate_pubkey(cls, v: str) -> str:
        import base64
        try:
            decoded = base64.b64decode(v)
        except Exception:
            raise ValueError("pubkey must be base64-encoded")
        if len(decoded) == 33 and decoded[0] in (0x02, 0x03):
            return v    # compressed
        if len(decoded) == 65 and decoded[0] == 0x04:
            return v    # uncompressed
        raise ValueError(
            "pubkey must be a secp256k1 key: "
            "33-byte compressed (0x02/0x03 prefix) or "
            "65-byte uncompressed (0x04 prefix)"
        )


class ModelRequest(BaseModel):
    """Fields common to all model requests."""

    model: Optional[str] = Field(
        None,
        description="the model's name; the path gives it, and it may be repeated here",
    )
    seed: Optional[int] = Field(None, description="random seed for reproducible outputs")
    nonce: Optional[str] = Field(None, description="cache busting random field")
    encrypt: Optional[EncryptionParams] = Field(None, description="encryption method and key")
    application_id: Optional[str] = Field(
        None,
        description="application that submitted this request; participates in the "
                    "request hash, so identical requests from different applications "
                    "are distinct jobs",
    )

    @field_validator("model")
    @classmethod
    def normalise_model_name(cls, v: Optional[str]) -> Optional[str]:
        return v.lower() if v else None


# ---------------------------------------------------------------------------
# Embed
# ---------------------------------------------------------------------------


class EmbedRequest(ModelRequest):
    """Base of embedding requests."""

    input: str = Field(..., description="content to embed")
    quantization: EmbeddingQuantization = Field(
        EmbeddingQuantization.FLOAT32,
        description="output vector quantization",
    )


class EmbedTextRequest(EmbedRequest):
    encoding_format: str = Field("float", description="ignored; use quantization")
    precision: int = Field(2, description="decimal places for float32 output")


class EmbedImageRequest(EmbedRequest):
    """Image embedding request. input must be base64-encoded."""


class EmbeddingResponse(ModelResponse):
    embedding: Embedding


EmbedTextResponse = EmbeddingResponse


# ---------------------------------------------------------------------------
# Instruct
# ---------------------------------------------------------------------------


class ResponseFormat(BaseModel):
    """Required reply format. Validated after generation; see models/instruct.py."""

    type: Literal["text", "json_object", "json_schema"] = "text"
    json_schema: Optional[Dict[str, Any]] = Field(
        None,
        description="OpenAI shape, {'name': ..., 'schema': {...}}; used when type is json_schema",
    )


class InstructRequest(ModelRequest):
    messages: InstructMessages = Field(..., description="conversation turns")
    temperature: float = Field(1.0)
    max_tokens: int = Field(1000, description="maximum tokens to generate")
    top_k: Optional[int] = Field(None)
    top_p: Optional[float] = Field(None)
    min_p: Optional[float] = Field(None, description="minimum token probability as a fraction of the top token probability; range 0.0-1.0")
    repetition_penalty: Optional[float] = Field(None)
    no_repeat_ngram_size: Optional[int] = Field(None)
    tools: list[Dict] = Field(default_factory=list, description="JSON schema function tool definitions")
    tool_choice: Literal["auto", "none"] = Field(
        "auto",
        description="auto: the model decides whether to call a tool; none: tools are "
                    "not offered. 'required' and named functions are not supported",
    )
    response_format: Optional[ResponseFormat] = Field(
        None, description="ask for a JSON reply; checked after generation"
    )
    chat_template_kwargs: Dict[str, Any] = Field(
        default_factory=dict,
        description="extra arguments for the model's chat template, e.g. {'enable_thinking': false}",
    )


class InstructResponse(GenerativeResponse):
    choices: List[InstructMessage]
    tool_call_errors: List[str] = Field(
        default_factory=list,
        description="tool call blocks that did not parse; each block stays in the content",
    )

# ---------------------------------------------------------------------------
# TTS
# ---------------------------------------------------------------------------


class TTSRequest(ModelRequest):
    language_code: str = Field(..., description="BCP-47 language code, e.g. en/GB")
    text: str = Field(..., description="text to synthesise")


class TTSResponse(GenerativeResponse):
    language_code: str
    outputs: Dict[str, OutputReference] = Field(
        ..., description="named binary outputs; key 'audio' is the synthesised audio"
    )


# ---------------------------------------------------------------------------
# Txt2Audio
# ---------------------------------------------------------------------------


class Txt2AudioRequest(ModelRequest):
    prompt: str = Field(..., description="text description of the audio to generate")
    negative_prompt: Optional[str] = Field(
        None, description="AudioLDM2 only; description of qualities to avoid"
    )
    duration_seconds: float = Field(
        10.0,
        ge=1.0,
        le=30.0,
        description=(
            "length of the generated audio in seconds. "
            "MusicGen is capped at 30s. AudioLDM2 is uncapped but slow on CPU."
        ),
    )
    guidance_scale: float = Field(
        3.0,
        description="classifier-free guidance scale; higher values follow the prompt more closely",
    )
    num_inference_steps: Optional[int] = Field(
        None,
        description="diffusion steps for AudioLDM2; ignored for MusicGen. Defaults to 200.",
    )


class Txt2AudioResponse(GenerativeResponse):
    outputs: Dict[str, OutputReference] = Field(
        ..., description="named binary outputs; key 'audio' is the generated audio"
    )


# ---------------------------------------------------------------------------
# Txt2Img
# ---------------------------------------------------------------------------


class Txt2ImgRequest(ModelRequest):
    prompt: str = Field(..., description="generation prompt")
    negative_prompt: Optional[str] = None
    num_inference_steps: Optional[int] = Field(
        None,
        description=(
            "diffusion steps. Defaults to num_steps in the model's settings "
            "in models.yaml. Falls back to 10 if unset."
        ),
    )
    guidance_scale: float = Field(7.5, description="classifier-free guidance scale")


class Txt2ImgResponse(GenerativeResponse):
    outputs: Dict[str, OutputReference] = Field(
        ..., description="named binary outputs; key 'image' is the generated image"
    )


# ---------------------------------------------------------------------------
# Img2Txt
# ---------------------------------------------------------------------------


class Img2TxtRequest(ModelRequest):
    input: str = Field(..., description="base64 encoded image")
    prompt: Optional[str] = None
    max_tokens: int = Field(500, description="maximum tokens to generate")


class Img2TxtResponse(GenerativeResponse):
    choices: List[InstructMessage]


# ---------------------------------------------------------------------------
# Depth
# ---------------------------------------------------------------------------


class DepthRequest(ModelRequest):
    input: str = Field(..., description="base64 encoded input image")


class DepthResponse(GenerativeResponse):
    outputs: Dict[str, OutputReference] = Field(
        ..., description="named binary outputs; key 'depth' is the depth map"
    )


# ---------------------------------------------------------------------------
# Img2Mask
# ---------------------------------------------------------------------------


class Img2MaskRequest(ModelRequest):
    input: str = Field(..., description="base64 encoded input image")


class Img2MaskResponse(GenerativeResponse):
    outputs: Dict[str, OutputReference] = Field(
        ..., description="named binary outputs; key 'mask' is the segmentation mask"
    )


# ---------------------------------------------------------------------------
# Eval
# ---------------------------------------------------------------------------


class EvalTextRequest(ModelRequest):
    text: str = Field(..., description="text to evaluate")


class TextSimilarityRequest(ModelRequest):
    text1: str = Field(..., description="first text")
    text2: str = Field(..., description="second text to compare against")


class EvalImageRequest(ModelRequest):
    input: str = Field(..., description="base64 encoded image")


class ImageTextEvalRequest(ModelRequest):
    image: str = Field(..., description="base64 encoded image")
    text: str = Field(..., description="text to compare against the image")


class EvalScore(BaseModel):
    """One score of a text, image or image-text evaluation.

    Sequence classification (sentiment, toxicity, topic):
        label         class label, e.g. "POSITIVE"
        score         probability, 0.0 to 1.0

    Token classification (NER, PII detection):
        entity_group  entity type, e.g. "PER"
        score         confidence, 0.0 to 1.0
        word          matched text
        start, end    character offsets

    Image and image-text evaluation (CLIP):
        label         evaluated property, e.g. "aesthetic"
        score         normalised score, 0.0 to 1.0
    """
    label:        Optional[str] = None
    score:        float
    entity_group: Optional[str] = None
    word:         Optional[str] = None
    start:        Optional[int] = None
    end:          Optional[int] = None


class EvalResponse(ModelResponse):
    created: str = Field(default_factory=lambda: str(int(datetime.now().timestamp())))
    scores:  List[EvalScore]


# ---------------------------------------------------------------------------
# Demo Chat
# ---------------------------------------------------------------------------

class ChatRequest(BaseModel):
    messages:    List[InstructMessage]
    system:      Optional[str]   = None
    temperature: Optional[float] = Field(0.7, ge=0.0, le=2.0)
    max_tokens:  Optional[int]   = Field(500,  ge=1, le=4096)
    nonce:       Optional[str]   = None


# ---------------------------------------------------------------------------
# Txt2Vid
# ---------------------------------------------------------------------------


class Txt2VidRequest(ModelRequest):
    prompt: str = Field(..., description="generation prompt")
    negative_prompt: Optional[str] = Field(
        None,
        description="qualities to suppress; supported by CogVideoX and similar models",
    )
    num_frames: int = Field(
        49,
        ge=1,
        description=(
            "number of frames to generate. CogVideoX-5b default is 49 (approx 6s at 8fps). "
            "Must be 4k+1 for most DiT video models (e.g. 49, 81, 97)"
        ),
    )
    fps: int = Field(
        8,
        ge=1,
        le=60,
        description="frames per second of the output video",
    )
    num_inference_steps: Optional[int] = Field(
        None,
        description=(
            "diffusion steps. Defaults to the model's num_steps setting. "
            "Falls back to 50 if unset"
        ),
    )
    guidance_scale: float = Field(
        6.0,
        description="classifier-free guidance scale",
    )
    width: Optional[int] = Field(
        None,
        description="output width in pixels; defaults to the model's native resolution",
    )
    height: Optional[int] = Field(
        None,
        description="output height in pixels; defaults to the model's native resolution",
    )


class Txt2VidResponse(BaseModel):
    created: str = Field(default_factory=lambda: str(int(datetime.now().timestamp())))
    finish_reason: str = "stop"
    model: str
    usage: ModelUsageStats
    num_frames: int
    fps: int
    outputs: Dict[str, OutputReference] = Field(
        ..., description="named binary outputs; key 'video' is the generated video"
    )


# ---------------------------------------------------------------------------
# Vid2Txt
# ---------------------------------------------------------------------------


class Vid2TxtRequest(ModelRequest):
    input: str = Field(
        ...,
        description=(
            "video to describe, base64-encoded. Keep clips short: the "
            "whole request body is held in memory"
        ),
    )
    prompt: Optional[str] = Field(
        None,
        description=(
            "optional question or instruction. When None, the model produces "
            "a general description of the video content"
        ),
    )
    max_tokens: int = Field(500, description="maximum tokens to generate")


class Vid2TxtResponse(BaseModel):
    created: str = Field(default_factory=lambda: str(int(datetime.now().timestamp())))
    finish_reason: str = "stop"
    model: str
    choices: List[InstructMessage]
    usage: ModelUsageStats


# ---------------------------------------------------------------------------
# Img23D
# ---------------------------------------------------------------------------


class Img23DRequest(ModelRequest):
    input: str = Field(
        ...,
        description="base64 encoded input image. A clean subject on a plain "
                    "background produces the best reconstruction",
    )
    remove_background: bool = Field(
        True,
        description=(
            "run background removal before reconstruction. Set to False if "
            "the image already has a transparent or uniform background"
        ),
    )
    num_views: Optional[int] = Field(
        None,
        description=(
            "number of intermediate views to generate during reconstruction. "
            "Higher values improve quality at the cost of compute. "
            "Defaults to the model's recommended value when None"
        ),
    )


class Img23DResponse(BaseModel):
    created: str = Field(default_factory=lambda: str(int(datetime.now().timestamp())))
    model: str
    usage: ModelUsageStats
    outputs: Dict[str, OutputReference] = Field(
        ...,
        description="named binary outputs; key 'mesh' is the GLB file",
    )


# ---------------------------------------------------------------------------
# ASR
# ---------------------------------------------------------------------------


class ASRRequest(ModelRequest):
    input: str = Field(
        ...,
        description=(
            "audio to transcribe, base64-encoded, in any format ffmpeg can decode"
        ),
    )
    language: Optional[str] = Field(
        None,
        description=(
            "BCP-47 language code of the spoken language, e.g. 'en', 'fr'. "
            "When None, the model performs language detection if supported"
        ),
    )
    return_timestamps: bool = Field(
        False,
        description=(
            "request time-aligned segment boundaries in the response. "
            "Ignored by models that do not support timestamp output"
        ),
    )


class ASRSegment(BaseModel):
    """One time-aligned transcription segment.

    start, end   seconds from the beginning of the audio
    confidence   0.0 to 1.0, or None if the model does not report it
    """

    id: int
    start: float
    end: float
    text: str
    confidence: Optional[float] = None


class ASRResponse(GenerativeResponse):
    language: str = Field(..., description="detected or specified BCP-47 language code")
    text: str = Field(..., description="full transcript as a single string")
    segments: Optional[List[ASRSegment]] = Field(
        None,
        description="per-segment detail; present only when return_timestamps=True",
    )


# ---------------------------------------------------------------------------
# Img2Vid
# ---------------------------------------------------------------------------


class VideoKeyframe(BaseModel):
    """One conditioning image of a video request.

    image       base64-encoded RGB image
    timestamp   seconds from the start of the video. None distributes
                keyframes uniformly over the duration

    The first frame is required: timestamp 0.0 or None. Models without
    multi-keyframe support use keyframes[0] only.
    """
    image: str = Field(..., description="base64 encoded RGB image")
    timestamp: Optional[float] = Field(
        None,
        ge=0.0,
        description="position in seconds from the start of the video; "
                    "None defers to handler-computed uniform spacing",
    )


class Img2VidRequest(ModelRequest):
    keyframes: List[VideoKeyframe] = Field(
        ...,
        min_length=1,
        description=(
            "one or more image anchors for the generation. "
            "A single keyframe produces standard image-to-video output. "
            "Two keyframes condition on start and end frames. "
            "Multiple keyframes are passed to models that support "
            "multi-reference conditioning"
        ),
    )
    prompt: Optional[str] = Field(
        None,
        description=(
            "optional text conditioning. Ignored by models that do not "
            "support text-conditioned image-to-video generation"
        ),
    )
    negative_prompt: Optional[str] = None
    num_frames: int = Field(25, ge=1, description="number of frames to generate")
    fps: int = Field(8, ge=1, le=60, description="frames per second of the output video")
    num_inference_steps: Optional[int] = Field(None, description="diffusion steps; defaults to the model's num_steps setting, falls back to 25")
    guidance_scale: float = Field(7.5, description="classifier-free guidance scale")

class Img2VidResponse(GenerativeResponse):
    num_frames: int
    fps: int
    outputs: Dict[str, OutputReference] = Field(
        ..., description="named binary outputs; key 'video' is the generated video"
    )


# ---------------------------------------------------------------------------
# Obs2Act
# ---------------------------------------------------------------------------


class Obs2ActRequest(ModelRequest):
    image: str = Field(
        ...,
        description="base64 encoded RGB observation image from the robot camera",
    )
    instruction: str = Field(
        ...,
        description="natural language task instruction, e.g. 'pick up the red block'",
    )
    state: Optional[List[float]] = Field(
        None,
        description=(
            "current robot state vector. Layout is model-dependent: typically "
            "joint positions followed by end-effector pose. Pass None if the "
            "model does not use state input"
        ),
    )


class Obs2ActResponse(GenerativeResponse):
    choices: List[InstructMessage]


# ---------------------------------------------------------------------------
# Vid2Vid
# ---------------------------------------------------------------------------


class Vid2VidRequest(ModelRequest):
    input: str = Field(
        ...,
        description=(
            "source video to transform, base64-encoded"
        ),
    )
    prompt: Optional[str] = Field(
        None,
        description=(
            "optional text conditioning. Guides the transformation toward "
            "the described content. Ignored by models that do not support "
            "text conditioning"
        ),
    )
    negative_prompt: Optional[str] = None
    strength: float = Field(
        0.7,
        ge=0.0,
        le=1.0,
        description=(
            "transformation strength. 0.0 returns output close to the input; "
            "1.0 allows the model to deviate fully from the source video"
        ),
    )
    num_inference_steps: Optional[int] = Field(
        None,
        description="diffusion steps; defaults to the model's num_steps setting, falls back to 50",
    )
    guidance_scale: float = Field(7.5, description="classifier-free guidance scale")
    fps: int = Field(
        8,
        ge=1,
        le=60,
        description="frames per second of the output video",
    )


class Vid2VidResponse(GenerativeResponse):
    num_frames: int
    fps: int
    outputs: Dict[str, OutputReference] = Field(
        ..., description="named binary outputs; key 'video' is the transformed video"
    )
