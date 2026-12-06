"""Split extension."""

from .checks import check_dataset
from .models import Split, Strategy

MODELS = {"split": Split}

__all__ = ["MODELS", "Split", "Strategy", "check_dataset"]
