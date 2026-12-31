"""Client interface of each model type: request, response and outputs.

The API registers a submission route per entry. The handler registry adds
the loader and handler class.

image-similarity and img23d have no handler and no entry.
"""

from dataclasses import dataclass

from pydantic import BaseModel

from marigold.core import schemas
from marigold.core.enums import ModelType, OutputMimeType
from marigold.core.models import HttpRequest, HttpResponse


@dataclass(frozen=True)
class OutputField:
    """A binary output of a model type.

    name       field identifier, used in the output key and URL
    mimetype   content type; determines storage
    """

    name: str
    mimetype: OutputMimeType


@dataclass(frozen=True)
class ModelTypeSpec:
    """A model type. served is False for types without a public submission route."""

    description: str
    request_model: type[BaseModel]
    response_model: type[BaseModel]
    output_fields: tuple[OutputField, ...] = ()
    served: bool = True


IMAGE = OutputMimeType.IMAGE_PNG
AUDIO = OutputMimeType.AUDIO_MP3
VIDEO = OutputMimeType.VIDEO_MP4

MODEL_TYPES: dict[ModelType, ModelTypeSpec] = {
    ModelType.TEXT_EMBEDDING: ModelTypeSpec(
        "embed text into a feature vector",
        schemas.EmbedTextRequest, schemas.EmbeddingResponse,
    ),
    ModelType.IMAGE_EMBEDDING: ModelTypeSpec(
        "embed an image into a feature vector",
        schemas.EmbedImageRequest, schemas.EmbeddingResponse,
    ),
    ModelType.TEXT_EVAL: ModelTypeSpec(
        "score a text against model-specific metrics",
        schemas.EvalTextRequest, schemas.EvalResponse,
    ),
    ModelType.TEXT_SIMILARITY: ModelTypeSpec(
        "score the semantic similarity between two texts",
        schemas.TextSimilarityRequest, schemas.EvalResponse,
    ),
    ModelType.IMAGE_EVAL: ModelTypeSpec(
        "score an image against model-specific metrics",
        schemas.EvalImageRequest, schemas.EvalResponse,
    ),
    ModelType.IMAGE_TEXT_EVAL: ModelTypeSpec(
        "score the alignment between an image and a text description",
        schemas.ImageTextEvalRequest, schemas.EvalResponse,
    ),
    ModelType.INSTRUCT: ModelTypeSpec(
        "submit a chat or instruction-following request",
        schemas.InstructRequest, schemas.InstructResponse,
    ),
    ModelType.TTS: ModelTypeSpec(
        "submit a text-to-speech synthesis request",
        schemas.TTSRequest, schemas.TTSResponse, (OutputField("audio", AUDIO),),
    ),
    ModelType.TXT2AUDIO: ModelTypeSpec(
        "submit a text-to-audio generation request (music or sound effects)",
        schemas.Txt2AudioRequest, schemas.Txt2AudioResponse, (OutputField("audio", AUDIO),),
    ),
    ModelType.ASR: ModelTypeSpec(
        "submit a speech recognition request",
        schemas.ASRRequest, schemas.ASRResponse,
    ),
    ModelType.TXT2IMG: ModelTypeSpec(
        "submit a text-to-image generation request",
        schemas.Txt2ImgRequest, schemas.Txt2ImgResponse, (OutputField("image", IMAGE),),
    ),
    ModelType.IMG2TXT: ModelTypeSpec(
        "submit an image captioning or visual question answering request",
        schemas.Img2TxtRequest, schemas.Img2TxtResponse,
    ),
    ModelType.DEPTH: ModelTypeSpec(
        "submit a monocular depth estimation request",
        schemas.DepthRequest, schemas.DepthResponse, (OutputField("depth", IMAGE),),
    ),
    ModelType.IMG2MASK: ModelTypeSpec(
        "submit an image segmentation request",
        schemas.Img2MaskRequest, schemas.Img2MaskResponse, (OutputField("mask", IMAGE),),
    ),
    ModelType.TXT2VID: ModelTypeSpec(
        "submit a text-to-video generation request",
        schemas.Txt2VidRequest, schemas.Txt2VidResponse, (OutputField("video", VIDEO),),
    ),
    ModelType.IMG2VID: ModelTypeSpec(
        "submit an image-to-video generation request",
        schemas.Img2VidRequest, schemas.Img2VidResponse, (OutputField("video", VIDEO),),
    ),
    ModelType.VID2TXT: ModelTypeSpec(
        "submit a video captioning or visual question answering request",
        schemas.Vid2TxtRequest, schemas.Vid2TxtResponse,
    ),
    ModelType.VID2VID: ModelTypeSpec(
        "submit a video transformation request",
        schemas.Vid2VidRequest, schemas.Vid2VidResponse, (OutputField("video", VIDEO),),
    ),
    ModelType.OBS2ACT: ModelTypeSpec(
        "submit a robot observation for an action",
        schemas.Obs2ActRequest, schemas.Obs2ActResponse,
    ),
    # Not served: it would allow clients to request arbitrary addresses from
    # the platform's network.
    ModelType.HTTP: ModelTypeSpec(
        "send a request to an HTTP API",
        HttpRequest, HttpResponse, served=False,
    ),
}
