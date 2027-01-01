# Breakdown

1. Declare routes that only call the database with def.
2. Call the database through run_in_threadpool in the other routes and
   in /mcp.
3. Hold a lock in handle_submission from the check for a stored job
   until the job is queued.
