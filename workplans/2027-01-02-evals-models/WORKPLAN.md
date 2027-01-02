# Workplan 2027-01-02-evals-models: evals models

## Goal

An evaluation measures the models of an application: it sends the requests and exits, and scores the results later.

## Findings

- An evaluation called the API of the application and waited for each answer. The command held the terminal until every run ended.
- A model request has a message ID and a result stored for 30 days. Identical requests are one job.
- Most of the runner served the application's API: operations from its OpenAPI document, preparation and cleanup, waiting, and resuming rows.

## Decisions

1. Evaluations call models, not the application. This replaces the decision of 2026-12-29. Evaluation of applications is a later subject.
2. evaluate sends the requests of every run and exits. A later evaluate scores the runs whose results are complete.
3. Steps: fetch, load, request, outputs, score. prepare, submit and log are removed, and [evals] operation.
4. Documents are ranked by cosine similarity of their embeddings for text-embedding models. numpy is added to the evals image.
5. The nonce is a hash of host and model. A change to the application's files scores stored results again.
6. An application has one alias in an evaluation. Datasets for particular models are a later subject.
7. Stored results of earlier versions remain readable. New state: queued.

## Tasks

0000  Evaluate models through their queues

## Dropped
