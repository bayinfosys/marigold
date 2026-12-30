PROJECT_NAME=marigold

# HF_TOKEN is read from the shell environment.
# Export it before running any target that requires gated models:
#   export HF_TOKEN=hf_xxxx
HF_TOKEN ?=

# TAG is derived from the current git tag.
# Override on the command line: make TAG=v0.3.0 plan
#TAG ?= $(shell git describe --tags)
TAG ?= $(shell python3 -m setuptools_scm)

ifeq ($(TAG),)
  $(error TAG is not set -- ensure a git tag exists or pass TAG= explicitly)
endif


ENV ?= dev

# ---------------------------------------------------------------------------
# Container images
# ---------------------------------------------------------------------------

GHCR_NAMESPACE ?= ghcr.io/bayinfosys
API_IMAGE      ?= $(GHCR_NAMESPACE)/marigold-api
EVALS_IMAGE    ?= $(GHCR_NAMESPACE)/marigold-evals
CACHE_IMAGE    ?= $(GHCR_NAMESPACE)/marigold-cache
WORKER_IMAGE   ?= $(GHCR_NAMESPACE)/marigold-worker
EXECUTOR_IMAGE ?= $(GHCR_NAMESPACE)/marigold-executor
PYTHON_EXECUTOR_IMAGE ?= $(EXECUTOR_IMAGE)-python
PYTHON_API_EXECUTOR_IMAGE ?= $(EXECUTOR_IMAGE)-python-api
DOCKERFILE     := package/src/marigold/compose/Dockerfile
PYTHON_EXECUTOR_DOCKERFILE     := package/src/marigold/compose/Dockerfile.executor

.PHONY: build/api
build/api:
	docker build \
	  --build-arg GIT_TAG=$(TAG) \
	  --target api \
	  -t $(API_IMAGE):$(TAG) \
	  -f $(DOCKERFILE) .

.PHONY: build/evals
build/evals:
	docker build \
	  --build-arg GIT_TAG=$(TAG) \
	  --target evals \
	  -t $(EVALS_IMAGE):$(TAG) \
	  -f $(DOCKERFILE) .

.PHONY: build/cache
build/cache:
	docker build \
	  --build-arg GIT_TAG=$(TAG) \
	  --target cache \
	  -t $(CACHE_IMAGE):$(TAG) \
	  -f $(DOCKERFILE) .

.PHONY: build/worker
build/worker:
	docker build \
	  --build-arg GIT_TAG=$(TAG) \
	  --target worker-cpu \
	  -t $(WORKER_IMAGE):$(TAG) \
	  -f $(DOCKERFILE) .

.PHONY: build/worker-gpu
build/worker-gpu:
	docker build \
	  --build-arg GIT_TAG=$(TAG) \
	  --target worker-gpu \
	  -t $(WORKER_IMAGE):$(TAG)-gpu \
	  -f $(DOCKERFILE) .

.PHONY: build/executor
build/executor:
	docker build \
	  --build-arg GIT_TAG=$(TAG) \
	  --target python \
	  -t $(PYTHON_EXECUTOR_IMAGE):$(TAG) \
	  -f $(PYTHON_EXECUTOR_DOCKERFILE) .

.PHONY: build/executor-api
build/executor-api:
	docker build \
	  --build-arg GIT_TAG=$(TAG) \
	  --target python-api \
	  -t $(PYTHON_API_EXECUTOR_IMAGE):$(TAG) \
	  -f $(PYTHON_EXECUTOR_DOCKERFILE) .

.PHONY: build
build: build/api build/evals build/cache build/worker build/worker-gpu build/executor build/executor-api


# ---------------------------------------------------------------------------
# push targets, alongside the existing build/* ones
# ---------------------------------------------------------------------------

.PHONY: push/api
push/api:
	docker push $(API_IMAGE):$(TAG)

.PHONY: push/evals
push/evals:
	docker push $(EVALS_IMAGE):$(TAG)

.PHONY: push/cache
push/cache:
	docker push $(CACHE_IMAGE):$(TAG)

.PHONY: push/worker
push/worker:
	docker push $(WORKER_IMAGE):$(TAG)

.PHONY: push/worker-gpu
push/worker-gpu:
	docker push $(WORKER_IMAGE):$(TAG)-gpu

.PHONY: push/executor
push/executor:
	docker push $(PYTHON_EXECUTOR_IMAGE):$(TAG)

.PHONY: push/executor-api
push/executor-api:
	docker push $(PYTHON_API_EXECUTOR_IMAGE):$(TAG)

.PHONY: push
push: push/api push/evals push/cache push/worker push/worker-gpu push/executor push/executor-api



.PHONY: print/tag print/api-image print/evals-image print/cache-image print/worker-image print/worker-gpu-image print/executor-image print/executor-api-image
print/tag:
	@echo $(TAG)
print/api-image:
	@echo $(API_IMAGE)
print/evals-image:
	@echo $(EVALS_IMAGE)
print/cache-image:
	@echo $(CACHE_IMAGE)
print/worker-image:
	@echo $(WORKER_IMAGE)
print/worker-gpu-image:
	@echo $(WORKER_IMAGE)
print/executor-image:
	@echo $(PYTHON_EXECUTOR_IMAGE)
print/executor-api-image:
	@echo $(PYTHON_API_EXECUTOR_IMAGE)
