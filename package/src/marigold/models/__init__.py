"""Model handler registration.

load_all() imports the handler modules, which register themselves in
marigold.core.registry._SPECS. Importing this package does not.
"""

import logging

from marigold.core.registry import _SPECS, BaseModelHandler  # noqa: F401

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Registry population
# ---------------------------------------------------------------------------


def load_all():
    """Import all handler modules. Call before any lookup in _SPECS."""
    from marigold.models import http  # noqa: F401
    from marigold.models import txt2audio  # noqa: F401
    from marigold.models import asr  # noqa: F401
    from marigold.models import (depth, image_embed, image_eval,  # noqa: F401
                        image_text_eval, img2mask, img2txt, img2vid,
                        instruct, obs2act, text_embed, text_eval,
                        text_similarity, tts, txt2img, txt2vid, vid2txt,
                        vid2vid)
