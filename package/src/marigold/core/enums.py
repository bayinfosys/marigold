"""Shared enumerations. No third-party imports.

Values must match models.yaml and marigold.core.model_types.
"""

from enum import Enum, StrEnum


class ModelProvider(str, Enum):
    """Provider of a model's weights. Values are stored in models.yaml; do not rename."""

    HUGGINGFACE = "huggingface"
    AWS_BEDROCK = "aws-bedrock"
    OLLAMA = "ollama"
    TOOLS = "tools"


class ModelType(StrEnum):
    """Model task type. Values are stored in the database and models.yaml; do not rename."""

    TEXT_EMBEDDING   = "text-embedding"
    IMAGE_EMBEDDING  = "image-embedding"
    INSTRUCT         = "instruct"
    TTS              = "tts"
    TXT2AUDIO        = "txt2audio"
    DEPTH            = "depth"
    IMG2TXT          = "img2txt"
    TXT2IMG          = "txt2img"
    IMG2MASK         = "img2mask"
    TEXT_EVAL        = "text-eval"
    TEXT_SIMILARITY  = "text-similarity"
    IMAGE_EVAL       = "image-eval"
    IMAGE_SIMILARITY = "image-similarity"
    IMAGE_TEXT_EVAL  = "image-text-eval"
    HTTP             = "http"
    # --- audio ---
    ASR              = "asr"
    # --- video ---
    TXT2VID          = "txt2vid"
    IMG2VID          = "img2vid"
    VID2TXT          = "vid2txt"
    VID2VID          = "vid2vid"
    # --- embodied / robot ---
    OBS2ACT          = "obs2act"
    # --- 3d ---
    IMG23D           = "img23d"


_EXTENSIONS = {
    "application/json":  "json",
    "text/plain":        "txt",
    "image/png":         "png",
    "image/jpeg":        "jpg",
    "audio/mpeg":        "mp3",
    "audio/wav":         "wav",
    "video/mp4":         "mp4",
    "model/gltf-binary": "glb",
}


class OutputMimeType(Enum):
    """MIME types of model outputs.

    storage is the output's location: object store for binary types, results
    table for text and JSON.
    """

    JSON        = "application/json"
    TEXT        = "text/plain"
    IMAGE_PNG   = "image/png"
    IMAGE_JPEG  = "image/jpeg"
    AUDIO_MP3   = "audio/mpeg"
    AUDIO_WAV   = "audio/wav"
    VIDEO_MP4   = "video/mp4"
    MESH_GLB    = "model/gltf-binary"

    @property
    def storage(self) -> str:
        if self.value.startswith(("image/", "audio/", "video/", "model/")):
            return "object"
        return "database"

    @property
    def extension(self) -> str:
        return _EXTENSIONS.get(self.value, "bin")


class ModelModalities(Enum):
    TEXT      = "text"
    IMAGE     = "image"
    AUDIO     = "audio"
    VIDEO     = "video"
    EMBEDDING = "embedding"
    MESH      = "mesh"


class StatusCode(StrEnum):
    """Reason for a job error.

    Stored with the result and returned when polling. Distinguishes request
    errors from model errors, since a poll of a failed job returns HTTP 200.
    """

    OK                = "ok"
    UNSPECIFIED       = "unspecified"
    MODEL_LOAD_FAILED = "model_load_failed"
    INFERENCE_FAILED  = "inference_failed"
    OUTPUT_INVALID    = "output_invalid"
