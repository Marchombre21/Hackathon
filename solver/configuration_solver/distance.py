"""Measure changes between OF1 configurations."""

from copy import deepcopy
from typing import cast


def configuration_distance(
    original: dict, candidate: dict, variables: dict
) -> dict:
    """Return the change count, millimeter variation, and itemized changes.

    Variable definitions are indexed by ID. Numerical values are integer
    millimeters present in both configurations. An omitted multiple-choice
    field represents an empty selection.
    """
    numerical_variation_mm = 0
    changes = []

    for variable_id in sorted(original.keys() | candidate.keys()):
        current = original.get(variable_id)
        target = candidate.get(variable_id)
        if current == target:
            continue

        definition = variables[variable_id]
        is_multiple_choice = definition.get("multiple", False)
        if is_multiple_choice and set(current or ()) == set(target or ()):
            continue

        variation = 0
        if definition["type"] == "nombre":
            variation = abs(cast(int, target) - cast(int, current))

        numerical_variation_mm += variation
        changes.append(
            {
                "variable": variable_id,
                "current": deepcopy(current),
                "target": deepcopy(target),
                "numerical_variation_mm": variation,
            }
        )

    return {
        "modified_variables": len(changes),
        "numerical_variation_mm": numerical_variation_mm,
        "changes": changes,
    }
