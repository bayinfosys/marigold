# Breakdown

1. core/db_models.py: WorkerStatus, and CPU and memory in
   WorkerEnvironment.
2. models/status.py: the reporter. models/worker.py tells it which model
   is held.
3. core/worker_status.py: which workers are running.
4. api/routes/status.py.
5. cli/commands.py: `platform status`.
6. docs/api.md and BACKLOG.md.
