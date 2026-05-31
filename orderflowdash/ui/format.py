"""Display formatting — NaN for missing values."""

from __future__ import annotations

import html

NAN = "NaN"


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)
