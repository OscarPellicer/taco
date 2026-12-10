"""Annotation extension."""

from .checks import check_dataset
from .models import Angle, Annotation, Geometry

MODELS: dict[str, type] = {}

__all__ = ["MODELS", "Angle", "Annotation", "Geometry", "check_dataset"]
