# Breakdown

1. Database: cursor() takes a connection from the pool and returns it.
2. Detect a connection closed by the server before use.
3. Raise DatabaseUnavailable when a connection cannot be opened or is
   lost.
4. Use Database in api/main.py. Answer 503 to DatabaseUnavailable.
5. Document the 503 in docs/api.md.
