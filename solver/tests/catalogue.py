"""Shared OF1 product fixture for the solver tests."""

import json
from pathlib import Path


def load_of1() -> dict:
    """Load the current OF1 product directly."""
    product_path = (
        Path(__file__).resolve().parents[2] / "exemples" / "produits" / "OF1.json"
    )
    return json.loads(product_path.read_text(encoding="utf-8"))
