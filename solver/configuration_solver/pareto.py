"""Select non-dominated configuration suggestions."""

from copy import deepcopy


def dominates(first: dict, second: dict) -> bool:
    """Return whether the first improves a metric and worsens none."""
    first_changes = first["modified_variables"]
    second_changes = second["modified_variables"]
    first_mm = first["numerical_variation_mm"]
    second_mm = second["numerical_variation_mm"]
    return (
        first_changes <= second_changes
        and first_mm <= second_mm
        and (first_changes < second_changes or first_mm < second_mm)
    )


def select_pareto_front(suggestions: list[dict]) -> list[dict]:
    """Return copies of non-dominated suggestions in input order.

    Suggestions must already be validated and measured against the same
    original configuration. Keep the first occurrence of each configuration.
    """
    unique_suggestions = []
    seen = set()
    for suggestion in suggestions:
        key = configuration_key(suggestion["configuration"])
        if key in seen:
            continue
        seen.add(key)
        unique_suggestions.append(suggestion)

    return [
        deepcopy(suggestion)
        for suggestion in unique_suggestions
        if not any(
            dominates(other, suggestion) for other in unique_suggestions
        )
    ]


def configuration_key(configuration: dict) -> tuple[tuple[str, object], ...]:
    """Treat reordered choices and omitted empty selections as equivalent."""
    return tuple(
        (variable, frozenset(value) if isinstance(value, list) else value)
        for variable, value in sorted(configuration.items())
        if not isinstance(value, list) or value
    )
