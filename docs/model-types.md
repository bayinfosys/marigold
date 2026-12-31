---
title: Model types
description: Every Marigold model type, its input, output and example models.
nav_order: 10
---

# Model types

The `type` in `models.yaml` determines a model's loader, its address
(`/models/{type}/{name}`), and its request and response schemas. Binary
outputs are returned as references; see [API](api.md).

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

`instruct` and `text-embedding` models are also available on the
OpenAI-compatible endpoints.

Defined by `MODEL_TYPES` in
[package/src/marigold/core/model_types.py](https://github.com/bayinfosys/marigold/blob/master/package/src/marigold/core/model_types.py),
and the handlers in
[package/src/marigold/models](https://github.com/bayinfosys/marigold/tree/master/package/src/marigold/models).

## Adding a model type

1. Declare the type: a value in `ModelType`, and an entry in
   `MODEL_TYPES` with its description, request and response models and
   binary output fields. `POST /models/{type}/{name}` validates requests
   with the declared request model.
2. Add a handler class in `package/src/marigold/models/` with the
   `@model_spec` decorator, which names the type and its loader. Import
   the module in `models/load_all()`.
3. Implement the loader. It returns `ModelLoaderResult(processor,
   model)`. `standard_loader` supports the `AutoTokenizer` or
   `AutoProcessor` plus `AutoModel` pattern.
4. Implement `_run()`. `BaseModelHandler.process()` validates the request
   and calls it.

To add a model of an existing type, add it to an application's
`models.yaml`, reinstall the application and run `marigold cache
populate`.
