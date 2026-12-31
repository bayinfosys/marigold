"""Text classification scores.

Sequence classification returns label and score:
    unitary/toxic-bert
    distilbert-base-uncased-finetuned-sst-2-english
    cardiffnlp/twitter-roberta-base-sentiment

Token classification returns entity_group, score, word, start and end:
    openai/privacy-filter
    dslim/bert-base-NER
    dslim/bert-large-NER

Both use model type text-eval and request model EvalTextRequest.
"""

import logging
import os
from time import perf_counter as clock

import torch
from marigold.core.model_settings import ModelSettings
from marigold.core.schemas import EvalResponse, EvalScore, EvalTextRequest
from marigold.models.standard_loader import ModelLoaderResult, standard_loader
from marigold.core.enums import ModelType
from marigold.core.registry import BaseModelHandler, model_spec
from marigold.core.usage import build_usage

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger(__name__)


def _is_token_classification(model) -> bool:
    """Return True if the model is a token classifier."""
    return "TokenClassification" in type(model).__name__


def load_text_eval(modelname: str, cache_dir: str = None, **kwargs) -> ModelLoaderResult:
    """Load a token classification model, or a sequence classification model if unsupported."""
    from transformers import (AutoModelForSequenceClassification,
                              AutoModelForTokenClassification)
    from transformers import AutoTokenizer as T
    try:
        return standard_loader(T, AutoModelForTokenClassification, modelname, cache_dir=cache_dir, **kwargs)
    except Exception:
        return standard_loader(T, AutoModelForSequenceClassification, modelname, cache_dir=cache_dir, **kwargs)


@model_spec(ModelType.TEXT_EVAL, loader=load_text_eval)
class TextEvalModel(BaseModelHandler):

    def __init__(self, modelname: str, settings: ModelSettings):
        super().__init__(modelname, settings)
        self._token_classification = _is_token_classification(self.model)

    def _run(
        self, user_id: str, message_id: str, request: EvalTextRequest
    ) -> EvalResponse:
        if self._token_classification:
            return self._run_token_classification(user_id, message_id, request)
        return self._run_sequence_classification(user_id, message_id, request)

    def _run_sequence_classification(
        self, user_id: str, message_id: str, request: EvalTextRequest
    ) -> EvalResponse:
        T = clock()

        inputs = self.processor(
            request.text,
            return_tensors="pt",
            truncation=True,
            padding=True,
        )
        input_tokens = inputs.input_ids.nelement()

        T1 = clock()
        with torch.no_grad():
            outputs = self.model(**inputs)
        iduration = clock() - T1

        probs = torch.softmax(outputs.logits, dim=-1)[0]
        scores = [
            EvalScore(
                label=self.model.config.id2label[i],
                score=round(probs[i].item(), 4),
            )
            for i in range(len(probs))
        ]

        duration = clock() - T

        logger.info(
            "[%s/%s] '%s' scores=%s in %.2fs (inference %.2fs)",
            user_id, message_id, self.modelname,
            str(scores), duration, iduration,
        )

        usage = build_usage(
            user_id=user_id,
            model_type=ModelType.TEXT_EVAL,
            modelname=self.modelname,
            duration=duration,
            inference=iduration,
            input_tokens=input_tokens,
            load_time_ms=self.load_time_ms,
            model_size_bytes=self.model_size_bytes,
        )

        return EvalResponse(model=self.modelname, scores=scores, usage=usage)

    def _run_token_classification(
        self, user_id: str, message_id: str, request: EvalTextRequest
    ) -> EvalResponse:
        """Return the labelled spans of a text. Tokens are merged into spans by the pipeline."""
        from transformers import pipeline as hf_pipeline

        T = clock()

        inputs = self.processor(
            request.text,
            return_tensors="pt",
            truncation=True,
        )
        input_tokens = inputs.input_ids.nelement()

        T1 = clock()
        ner = hf_pipeline(
            task="token-classification",
            model=self.model,
            tokenizer=self.processor,
            aggregation_strategy="simple",
        )
        spans = ner(request.text)
        iduration = clock() - T1

        scores = [
            EvalScore(
                entity_group=s["entity_group"],
                score=round(float(s["score"]), 4),
                word=s["word"],
                start=s["start"],
                end=s["end"],
            )
            for s in spans
        ]

        duration = clock() - T

        logger.info(
            "[%s/%s] '%s' found %d spans in %.2fs (inference %.2fs)",
            user_id, message_id, self.modelname,
            len(scores), duration, iduration,
        )

        usage = build_usage(
            user_id=user_id,
            model_type=ModelType.TEXT_EVAL,
            modelname=self.modelname,
            duration=duration,
            inference=iduration,
            input_tokens=input_tokens,
        )

        return EvalResponse(model=self.modelname, scores=scores, usage=usage)
