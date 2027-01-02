# Breakdown

1. client.py replaces application.py: submit, result, retries.
2. ranking.py: nearest documents by cosine similarity.
3. run.py: send, collect, score.
4. plan.py: one run for each dataset and model. Nonce of host and model.
5. CLI: the application does not have to be installed or running.
6. Rewrite docs/evals.md.
