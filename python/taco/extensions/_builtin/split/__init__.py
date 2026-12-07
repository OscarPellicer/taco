"""Split extension."""

from .checks import check_dataset
from .models import Original, Split, Strategy

MODELS = {"split": Split}

__all__ = ["MODELS", "Original", "Split", "Strategy", "check_dataset"]
