"""Public Python API for the MetaVirome host-prediction engine.

The CLI defaults to iPHoP and can select the optional PhaBOX2/CHERRY backend.
The ``predict`` alias exposes the internal PhaBOX2-compatible engine for
programmatic use from an already prepared environment.
"""

from .pipeline import run as predict
from .pipeline import HostPredictionResult

__all__ = ["predict", "HostPredictionResult"]
