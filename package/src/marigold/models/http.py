"""HTTP requests to external APIs."""
import httpx
from marigold.models.standard_loader import ModelLoaderResult
from marigold.core.enums import ModelType
from marigold.core.models import HttpRequest, HttpResponse
from marigold.core.registry import BaseModelHandler, model_spec


def load_http(modelname: str, cache_dir: str = None, **kwargs) -> ModelLoaderResult:
    return ModelLoaderResult(processor=None, model=None)


@model_spec(ModelType.HTTP, loader=load_http)
class HttpHandler(BaseModelHandler):

    def _run(self, user_id: str, message_id: str, request: HttpRequest) -> HttpResponse:
        """Send the request and return the response.

        TODO: add HttpRequest.to_request() to build a prepared request.
        TODO: set the Content-Type header for POST bodies.
        """
        with httpx.Client(timeout=request.timeout) as client:
            response = client.request(
                method=request.method,
                url=request.url,
                headers=request.headers,
                json=request.body if request.method != "GET" else None,
            )
        return HttpResponse.from_response(response)
