"""Import shim: prefer the Cython-compiled MiniLua when available."""

from __future__ import annotations

try:
    from .minilua_impl import *  # type: ignore  # noqa: F401,F403
    from . import minilua_impl as _impl

    # Preserve module identity expected by callers.
    __file__ = getattr(_impl, "__file__", __file__)
except Exception:  # pragma: no cover - pure-Python fallback
    # If the compiled extension is unavailable, fall back to the pure
    # implementation by re-executing this file's original source.
    import importlib.util
    import os

    _here = os.path.dirname(__file__)
    _src = os.path.join(_here, "minilua_impl.py")
    _spec = importlib.util.spec_from_file_location("minilua_impl", _src)
    _mod = importlib.util.module_from_spec(_spec)
    assert _spec and _spec.loader
    _spec.loader.exec_module(_mod)
    globals().update({k: v for k, v in vars(_mod).items() if not k.startswith("__")})
