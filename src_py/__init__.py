"""Python modules for the Rose Leaf Disease Detection System (CHY deliverables).

Uses PEP 562 lazy attribute loading so ``python -m src_py.extract_trad`` and
``python -m src_py.demo_cli`` execute cleanly with zero ``runpy`` warnings while
still allowing convenient top-level imports like ``from src_py import extract_trad_single``.
"""

from __future__ import annotations

from typing import Any

__all__ = [
    "DARK_GRAY_THRESHOLD",
    "EDGE_GRAD_THRESHOLD",
    "RFEAT_DTYPE_F32",
    "RFEAT_HEADER_FMT",
    "RFEAT_HEADER_SIZE",
    "RFEAT_MAGIC",
    "RFEAT_VERSION",
    "TRAD_FEATURE_DIM",
    "TRAD_FEATURE_META",
    "TRAD_FEATURE_NAMES",
    "TRAD_RESIZE",
    "ZERO_STD_EPS",
    "apply_normalization",
    "extract_trad_batch",
    "extract_trad_from_rgb_array",
    "extract_trad_single",
    "load_and_resize_rgb",
    "load_norm_stats",
    "read_rfeat_bin",
    "write_rfeat_bin",
]


def __getattr__(name: str) -> Any:
    if name in __all__:
        from . import extract_trad

        return getattr(extract_trad, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
