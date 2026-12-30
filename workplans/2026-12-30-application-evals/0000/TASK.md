# Run an evaluation

marigold.evals carries out a plan of cases inside an application's
container.

Effects:

- loaders for csv and beir yield Rows and Documents
- scores: exact, contains, number, ndcg, recall, precision and mrr
- load, prepare, submit, score and log can each be replaced
- a finished case is read, and an unfinished one resumes

Change: feat
Audience: developers
