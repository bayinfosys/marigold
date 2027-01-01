# Breakdown

1. Database: add wait.
2. Use Database in models/entrypoint_handlers.py and core/usage.py.
3. QueueRunner: on DatabaseUnavailable, do not delete the message.
4. ModelScheduler: continue after DatabaseUnavailable.
5. Document the connections and the behaviour in docs/deployment.md.
