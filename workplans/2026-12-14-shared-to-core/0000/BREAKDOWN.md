# Breakdown

1. git mv package/src/marigold/shared package/src/marigold/core
2. Replace marigold.shared with marigold.core in every Python file
   under package/src.
3. Change the first docstring line of core/db_models.py,
   core/schedule_models.py, core/model_cache.py and core/database.py
   from shared/<file> to core/<file>.
4. Check: python -m compileall package/src/marigold; no file under
   package/src names marigold.shared.
