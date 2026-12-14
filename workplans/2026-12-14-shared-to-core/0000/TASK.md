# Rename marigold.shared to marigold.core

Move package/src/marigold/shared to package/src/marigold/core and
change every import of marigold.shared to marigold.core.

Effects:

- the layer-0 package is marigold.core; marigold.shared no longer exists
- every module imports from marigold.core
- module docstrings that name their own file name core/<file>

Depends: none
Change: refactor
Audience: developers
Breaking: code importing marigold.shared imports marigold.core instead
