"""What each model type is to a client: its route, request and response.

One table, read by the API, which serves a submission route per entry,
and by the handler registry, which adds the loader and the handler class.
Declaring a type here is what serves it.

Two model types have no entry because no handler runs them:
image-similarity and img23d.
"""

from dataclasses import dataclass

from marigold.core import schemas
from marigold.core.enums import ModelMode, ModelType, OutputMimeType
from marigold.core.models import HttpRequest, HttpResponse


@dataclass(frozen=True)
class OutputField:
    """Declares one binary output of a model type.

    name      field identifier, used in the output key and the API
              retrieval path
    mimetype  determines the storage backend, through OutputMimeType.storage
    """

    name: str
    mimetype: OutputMimeType


@dataclass(frozen=True)
class ModelTypeSpec:
    """One model type, as the API serves it at /{mode}/{task}.

    served is False for a type with a handler and no route.
    """

    mode: ModelMode
    task: str
    description: str
    request_model: type
    response_model: type
    output_fields: tuple[OutputField, ...] = ()
    served: bool = True

    @property
    def route(self) -> str | None:
        return f"/{self.mode.value}/{self.task}" if self.served else None


IMAGE = OutputMimeType.IMAGE_PNG
AUDIO = OutputMimeType.AUDIO_MP3
VIDEO = OutputMimeType.VIDEO_MP4

MODEL_TYPES: dict[ModelType, ModelTypeSpec] = {
    ModelType.TEXT_EMBEDDING: ModelTypeSpec(
        ModelMode.EMBED, "text", "embed text into a feature vector",
        schemas.EmbedTextRequest, schemas.EmbeddingResponse,
    ),
    ModelType.IMAGE_EMBEDDING: ModelTypeSpec(
        ModelMode.EMBED, "image", "embed an image into a feature vector",
        schemas.EmbedImageRequest, schemas.EmbeddingResponse,
    ),
    ModelType.TEXT_EVAL: ModelTypeSpec(
        ModelMode.EVAL, "text", "score a text against model-specific metrics",
        schemas.EvalTextRequest, schemas.EvalResponse,
    ),
    ModelType.TEXT_SIMILARITY: ModelTypeSpec(
        ModelMode.EVAL, "text-similarity",
        "score the semantic similarity between two texts",
        schemas.TextSimilarityRequest, schemas.EvalResponse,
    ),
    ModelType.IMAGE_EVAL: ModelTypeSpec(
        ModelMode.EVAL, "image", "score an image against model-specific metrics",
        schemas.EvalImageRequest, schemas.EvalResponse,
    ),
    ModelType.IMAGE_TEXT_EVAL: ModelTypeSpec(
        ModelMode.EVAL, "image-text",
        "score the alignment between an image and a text description",
        schemas.ImageTextEvalRequest, schemas.EvalResponse,
    ),
    ModelType.INSTRUCT: ModelTypeSpec(
        ModelMode.GEN, "instruct", "submit a chat or instruction-following request",
        schemas.InstructRequest, schemas.InstructResponse,
    ),
    ModelType.TTS: ModelTypeSpec(
        ModelMode.GEN, "tts", "submit a text-to-speech synthesis request",
        schemas.TTSRequest, schemas.TTSResponse, (OutputField("audio", AUDIO),),
    ),
    ModelType.TXT2AUDIO: ModelTypeSpec(
        ModelMode.GEN, "txt2audio",
        "submit a text-to-audio generation request (music or sound effects)",
        schemas.Txt2AudioRequest, schemas.Txt2AudioResponse, (OutputField("audio", AUDIO),),
    ),
    ModelType.ASR: ModelTypeSpec(
        ModelMode.GEN, "asr", "submit a speech recognition request",
        schemas.ASRRequest, schemas.ASRResponse,
    ),
    ModelType.TXT2IMG: ModelTypeSpec(
        ModelMode.GEN, "txt2img", "submit a text-to-image generation request",
        schemas.Txt2ImgRequest, schemas.Txt2ImgResponse, (OutputField("image", IMAGE),),
    ),
    ModelType.IMG2TXT: ModelTypeSpec(
        ModelMode.GEN, "img2txt",
        "submit an image captioning or visual question answering request",
        schemas.Img2TxtRequest, schemas.Img2TxtResponse,
    ),
    ModelType.DEPTH: ModelTypeSpec(
        ModelMode.GEN, "depth", "submit a monocular depth estimation request",
        schemas.DepthRequest, schemas.DepthResponse, (OutputField("depth", IMAGE),),
    ),
    ModelType.IMG2MASK: ModelTypeSpec(
        ModelMode.GEN, "img2mask", "submit an image segmentation request",
        schemas.Img2MaskRequest, schemas.Img2MaskResponse, (OutputField("mask", IMAGE),),
    ),
    ModelType.TXT2VID: ModelTypeSpec(
        ModelMode.GEN, "txt2vid", "submit a text-to-video generation request",
        schemas.Txt2VidRequest, schemas.Txt2VidResponse, (OutputField("video", VIDEO),),
    ),
    ModelType.IMG2VID: ModelTypeSpec(
        ModelMode.GEN, "img2vid", "submit an image-to-video generation request",
        schemas.Img2VidRequest, schemas.Img2VidResponse, (OutputField("video", VIDEO),),
    ),
    ModelType.VID2TXT: ModelTypeSpec(
        ModelMode.GEN, "vid2txt",
        "submit a video captioning or visual question answering request",
        schemas.Vid2TxtRequest, schemas.Vid2TxtResponse,
    ),
    ModelType.VID2VID: ModelTypeSpec(
        ModelMode.GEN, "vid2vid", "submit a video transformation request",
        schemas.Vid2VidRequest, schemas.Vid2VidResponse, (OutputField("video", VIDEO),),
    ),
    ModelType.OBS2ACT: ModelTypeSpec(
        ModelMode.GEN, "obs2act", "submit a robot observation for an action",
        schemas.Obs2ActRequest, schemas.Obs2ActResponse,
    ),
    # Served, this would have the worker fetch any address a client names,
    # from inside the platform's own network.
    ModelType.HTTP: ModelTypeSpec(
        ModelMode.GEN, "http", "send a request to an HTTP API",
        HttpRequest, HttpResponse, served=False,
    ),
}
