"""Hybrid HTTP and isolated Chromium browser SDK."""

from importlib import import_module
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from aerobrowse.fidelity import FidelityEngine
    from aerobrowse.pruner import SemanticPruner
    from aerobrowse.sdk import AeroBrowser
    from aerobrowse.turbo import TurboEngine

__version__ = "0.2.0"
__all__ = ["AeroBrowser", "FidelityEngine", "SemanticPruner", "TurboEngine"]


def __getattr__(name: str) -> Any:
    modules = {
        "AeroBrowser": "sdk",
        "FidelityEngine": "fidelity",
        "SemanticPruner": "pruner",
        "TurboEngine": "turbo",
    }
    if name not in modules:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module(f"aerobrowse.{modules[name]}"), name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
