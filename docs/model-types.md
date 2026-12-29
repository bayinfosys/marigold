---
title: Model types
description: Every Marigold model type, its input, output and example models.
nav_order: 10
---

# Model types

A model's `type` in `models.yaml` decides how it is loaded, its address,
`/models/{type}/{name}`, and the shape of its input and output. Binary outputs
are stored as objects and returned as references; see [API](api.md).

| Type | Input | Output | Example models |
|---|---|---|---|
| `text-embedding` | text | vector | all-minilm-l6-v2, bge-small-en-v1.5 |
| `image-embedding` | image | vector | clip-vit-base-patch32 |
| `instruct` | chat | chat | qwen3-0.6b, qwen2.5-3b-instruct |
| `img2txt` | image | text | smolvlm-256m-instruct, paligemma2 |
| `txt2img` | text | image (png) | stable-diffusion-3.5-large-turbo, flux.1-schnell |
| `img2mask` | image | segmentation mask (png) | sam-vit-huge |
| `depth` | image | depth map (png) | dpt-dinov2-small-kitti |
| `tts` | text | audio (mp3) | mms-tts-eng, mms-tts-cym |
| `txt2audio` | text | audio (mp3) | musicgen-small, audioldm2 |
| `asr` | audio | text, with segment timings | whisper-tiny, whisper-small |
| `txt2vid` | text | video (mp4) | CogVideoX-2b, Wan2.1-T2V-1.3B |
| `img2vid` | image keyframes | video (mp4) | stable-video-diffusion, Wan2.1-I2V |
| `vid2txt` | video | text | llava-onevision-qwen2-7b, Qwen2-VL-7B |
| `vid2vid` | video and text | video (mp4) | zeroscope_v2_XL, CogVideoX-5b |
| `obs2act` | image and instruction | action tokens | openvla-7b |
| `text-eval` | text | scores | toxic-bert, distilbert-sst2 |
| `text-similarity` | text pair | similarity score | all-minilm-l6-v2 |
| `image-eval` | image | scores | nsfw-image-detection, cafe-aesthetic |
| `image-text-eval` | image and text | alignment score | clip-vit-base-patch32 |

`instruct` and `text-embedding` models are also served on the
OpenAI-compatible endpoints.

The source of this list is `MODEL_TYPES` in
[package/src/marigold/core/model_types.py](https://github.com/bayinfosys/marigold/blob/master/package/src/marigold/core/model_types.py),
and the handlers in
[package/src/marigold/models](https://github.com/bayinfosys/marigold/tree/master/package/src/marigold/models).

## Adding a model type

1. Declare the type: a value in `ModelType`, and an entry in
   `MODEL_TYPES` with its description, request and response models and
   binary output fields. The API takes submissions for its models from
   then on.
2. Add a handler in `package/src/marigold/models/`, following the existing
   pattern, and register its import in `models/load_all()`. The
   `@model_spec` decorator from `marigold.core.registry` names the model
   type and the loader; the handler class implements `_run()`.
3. A loader returns a `ModelLoaderResult(processor, model)`.
   `standard_loader` in `models/standard_loader.py` handles the common
   `AutoTokenizer` / `AutoProcessor` plus `AutoModel` pattern.
4. `BaseModelHandler.process()` validates the request against
   the type's request model and calls `_run()` with the typed result.
   Subclasses implement only `_run()`.

Adding a model of an existing type needs no code: add it to an
application's `models.yaml`, reinstall the application and run `marigold
cache populate`.
