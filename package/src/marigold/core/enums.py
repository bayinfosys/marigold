"""Shared enumerations.

Importable without pulling in pydantic or any ML dependencies.
All three enum classes must be kept in sync with:
  - models.yaml  (type/mode strings)
  - marigold.core.model_types  (what each ModelType is to a client)
"""

from enum import Enum, StrEnum


class ModelProvider(str, Enum):
    """Provider of a model's weights.

    Values are stable strings stored in models.yaml and used for dispatch
    in the tools layer. Do not rename values without updating all models.yaml
    entries.
    """

    HUGGINGFACE = "huggingface"
    AWS_BEDROCK = "aws-bedrock"
    OLLAMA = "ollama"
    TOOLS = "tools"


class ModelType(StrEnum):
    """Unique identifier for each task type.

    Values are stable strings stored in the persistence layer,
    environment variables, and models.yaml. Do not rename values
    without a coordinated migration of all stored data.
    """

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


class ModelMode(Enum):
    """Top-level API grouping.

    Determines the URL prefix and the generic poll/delete route namespace:
        /embed/{task}/{message_id}
        /eval/{task}/{message_id}
        /gen/{task}/{message_id}
    """

    EMBED = "embed"
    EVAL  = "eval"
    GEN   = "gen"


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
    """MIME types produced by model handlers.

    storage says where an output field is kept: the object store
    (binary types) or the results table (text and JSON types).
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
    """Why a job ended in error.

    Stored in the results record and returned in the poll envelope. The
    HTTP status of a poll is always 200 for a terminal job; this is how a
    client distinguishes a request that failed from a model that cannot
    run here.
    """

    OK                = "ok"
    UNSPECIFIED       = "unspecified"
    MODEL_LOAD_FAILED = "model_load_failed"
    INFERENCE_FAILED  = "inference_failed"
    OUTPUT_INVALID    = "output_invalid"
