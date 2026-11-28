"""Labels extension."""

from .checks import check_dataset
from .models import Label, Labels

MODELS: dict[str, type] = {}

__all__ = ["MODELS", "Label", "Labels", "check_dataset"]
