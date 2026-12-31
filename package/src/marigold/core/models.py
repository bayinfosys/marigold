"""Shared models other than requests and responses."""
import json
from enum import Enum
from typing import Any, Dict, List, Literal, Optional, TypeVar, Union

import httpx

from pydantic import BaseModel, Field, field_validator, model_validator
from marigold.core.enums import ModelModalities, ModelProvider, ModelType

T = TypeVar("T")


# ---------------------------------------------------------------------------
# Infrastructure
# ---------------------------------------------------------------------------


class CacheDestination(BaseModel):
    """Location of a cached result in the results table."""

    user_id: str
    message_id: str


class ProviderInfo(BaseModel):
    name: ModelProvider
    description: str
    links: Dict[str, str]


class ModelDescription(BaseModel):
    name: str
    type: ModelType
    description: str
    provider: ProviderInfo
    inputs: List[ModelModalities]
    outputs: List[ModelModalities]


ListModelsResponse = List[ModelDescription]


# ---------------------------------------------------------------------------
# Common types
# ---------------------------------------------------------------------------


Embedding = List[float]


class EmbeddingQuantization(str, Enum):
    """Embedding quantization method.

    See: https://www.sbert.net/docs/package_reference/sentence_transformer/quantization.html
    """

    FLOAT32 = "float32"
    INT8 = "int8"
    UINT8 = "uint8"
    BINARY = "binary"
    UBINARY = "ubinary"


class OutputReference(BaseModel):
    """Reference to a binary output in the object store.

    Returned in place of inline binary data. Fetch the content from
    GET /outputs/{message_id}/{field}.

    Key: outputs/{model_type}/{message_id}_{field_name}.{ext}
    """

    path: str = Field(..., description="object key")
    mimetype: str = Field(..., description="MIME type of the stored object")
    bytes: Optional[int] = Field(None, description="size of the stored object")
    sha256: Optional[str] = Field(None, description="sha256 of the stored object, hex")


# ---------------------------------------------------------------------------
# Instruct
# ---------------------------------------------------------------------------


class InstructRole(str, Enum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


class InstructMessageContentType(str, Enum):
    TEXT = "text"
    IMAGE = "image"


class InstructMessageImageContent(BaseModel):
    """Image content of a message: image, base64 encoded.

    Accepted by the schema but not implemented: instruct models ignore image
    content. Use img2txt for image input.
    """
    image: str = Field(..., description="base64 encoded image prompt")


class InstructMessageTextContent(BaseModel):
    text: str = Field(..., description="instruction text")


InstructMessageContentList = List[
    Union[InstructMessageTextContent, InstructMessageImageContent]
]


class InstructMessageContentHF(BaseModel, use_enum_values=True):
    """HuggingFace chat template content item."""

    type_: InstructMessageContentType = Field(
        default=InstructMessageContentType.TEXT,
        alias="type",
    )
    text: str = Field(None)

    class Config:
        exclude_none = True


def gen_tool_call_id(message_id: str, index: int) -> str:
    """Return the ID of the index-th tool call in a reply.

    Derived from message_id, so cached results and all routes return the same
    IDs.
    """
    return "call_%s_%d" % (message_id.removeprefix("API#")[:8], index)


class InstructToolCallFunction(BaseModel):
    name: str
    arguments: Dict[str, Any] = Field(default_factory=dict)

    @field_validator("arguments", mode="before")
    @classmethod
    def parse_string_arguments(cls, v):
        """Parse arguments given as a JSON string, the OpenAI format."""
        if isinstance(v, str):
            return json.loads(v) if v.strip() else {}
        return v


class InstructToolCall(BaseModel):
    """A tool call in an assistant message, in OpenAI format."""

    id: str = Field("", description="matches the tool_call_id of the tool message answering it")
    type: Literal["function"] = "function"
    function: InstructToolCallFunction

    @model_validator(mode="before")
    @classmethod
    def accept_flat_shape(cls, v):
        """Accept the flat {"name", "arguments"} format of results stored before 0.8."""
        if isinstance(v, dict) and "function" not in v and "name" in v:
            return {
                "id": v.get("id", ""),
                "type": "function",
                "function": {"name": v["name"], "arguments": v.get("arguments", {})},
            }
        return v


class InstructMessage(BaseModel, use_enum_values=True):
    """A message in a conversation, in OpenAI format.

    Assistant messages may contain tool_calls. Tool messages reference a call
    by tool_call_id.
    """

    role: InstructRole
    content: Union[str, InstructMessageContentList, None] = Field(...)
    tool_calls: List[InstructToolCall] = Field(default_factory=list)
    tool_call_id: Optional[str] = Field(None, description="on a tool message: the call it answers")
    name: Optional[str] = Field(None, description="on a tool message: the tool's name")

    @field_validator("role", mode="before")
    @classmethod
    def coerce_role(cls, v):
        if isinstance(v, InstructRole):
            return v

        return InstructRole(v)


InstructMessages = List[InstructMessage]


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------


class HttpRequest(BaseModel):
    url: str
    method: str = "GET"
    headers: Dict[str, str] = Field(..., default_factory=dict)
    body: Dict[str, Any] = Field(..., default_factory=dict)
    timeout: int = 30


class HttpResponse(BaseModel):
    status: int
    body: Dict[str, Any]
    headers: Dict[str, str]

    @classmethod
    def from_response(cls, response: httpx.Response) -> "HttpResponse":
        """Create an HttpResponse from an httpx response. Supports application/json only."""
        content_type = response.headers.get("content-type", "")
        if "application/json" not in content_type:
            raise ValueError(
                f"Unsupported content type: {content_type}. "
                "Only application/json responses are supported."
            )
        return cls(
            status=response.status_code,
            body=response.json(),
            headers=dict(response.headers),
        )
