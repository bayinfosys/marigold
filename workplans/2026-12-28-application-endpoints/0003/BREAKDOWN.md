# Breakdown

1. Dockerfile.executor: two targets, `python` and `python-api`.
   executor-api.requirements.txt: `fastapi` and `uvicorn`.
2. Makefile: build, push and print targets for executor-api.
   publish.yaml: executor-api in the matrix.
3. docs/building.md, docs/examples.md.
4. In marigold-examples: `hello-tools` uses the image, and `main.py`
   loses its server settings.
