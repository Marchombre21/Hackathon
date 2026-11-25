"""Generate integer-boundary repairs for a single OF1 violation."""

from __future__ import annotations

from copy import deepcopy
from itertools import product as cartesian_product

Bounds = tuple["int | None", "int | None"]
Branch = dict[str, Bounds]


def generate_candidates(
    configuration: dict, violation: dict, product: dict
) -> list[dict]:
    """Propose edits that resolve the reported violation."""
    conditions = product.get("conditions", {})
    imposed = _imposed_edit(violation.get("alors"))
    edit_sets: list[dict] = []
    if any(configuration.get(key) != value for key, value in imposed.items()):
        edit_sets.append(imposed)

    branches = _condition_branches(
        violation.get("si"), conditions, desired=False
    )
    domains = _dimension_domains(product, conditions)
    for branch in branches:
        edits = _boundary_edits(configuration, branch, domains)
        if edits:
            edit_sets.append(edits)
    return _apply_unique_edits(configuration, edit_sets)


def _apply_unique_edits(
    configuration: dict, edit_sets: list[dict]
) -> list[dict]:
    """Apply distinct edits to copies of the input in discovery order."""
    candidates = []
    seen = set()
    for edits in edit_sets:
        # Identical edits to the same input produce identical configurations.
        key = tuple(sorted(edits.items()))
        if key in seen:
            continue
        seen.add(key)
        candidate = deepcopy(configuration)
        candidate.update(edits)
        candidates.append(candidate)
    return candidates


def _imposed_edit(actions: object) -> dict[str, str]:
    """Return the assignment for an impose action, if present."""
    if (
        not isinstance(actions, list)
        or len(actions) != 1
        or not isinstance(actions[0], dict)
    ):
        raise ValueError("Expected a single constraint action")
    action = actions[0]
    if action.keys() == {"bloquer"} and action["bloquer"] is True:
        return {}
    if action.keys() != {"imposer"}:
        raise ValueError("Unsupported constraint action")

    assignment = action["imposer"]
    if (
        not isinstance(assignment, dict)
        or assignment.keys() != {"var", "valeur"}
        or not isinstance(assignment["var"], str)
        or not isinstance(assignment["valeur"], str)
    ):
        raise ValueError("Expected an assignment to an option ID")
    return {assignment["var"]: assignment["valeur"]}


def _condition_branches(
    expression: object,
    named_conditions: dict,
    desired: bool,
    references: tuple[str, ...] = (),
) -> list[Branch]:
    """Return alternative sets of bounds for the requested truth value."""
    if not isinstance(expression, dict) or len(expression) != 1:
        raise ValueError("Expected a single condition expression")
    operator, argument = next(iter(expression.items()))

    if operator == "ref":
        if not isinstance(argument, str) or argument not in named_conditions:
            raise ValueError(f"Unknown condition reference: {argument!r}")
        if argument in references:
            raise ValueError(f"Circular condition reference: {argument!r}")
        return _condition_branches(
            named_conditions[argument],
            named_conditions,
            desired,
            (*references, argument),
        )
    if operator == "non":
        return _condition_branches(
            argument, named_conditions, not desired, references
        )
    if operator in ("et", "ou"):
        if not isinstance(argument, list) or not argument:
            raise ValueError(f"Expected a nonempty list for {operator!r}")
        groups = [
            _condition_branches(child, named_conditions, desired, references)
            for child in argument
        ]
        # A true AND or a false OR needs every child.
        combine_children = desired if operator == "et" else not desired
        if combine_children:
            return _combine_branches(groups)
        return [branch for group in groups for branch in group]
    return [_comparison_branch(operator, argument, desired)]


def _comparison_branch(
    operator: str, operands: object, desired: bool
) -> Branch:
    """Convert one supported integer comparison into an inclusive bound."""
    if operator not in ("inf", "sup", "inf_egal"):
        raise ValueError(f"Unsupported comparison operator: {operator}")
    if not isinstance(operands, list) or len(operands) != 2:
        raise ValueError("Expected a comparison with two operands")
    variable, threshold = operands
    if (
        not isinstance(variable, dict)
        or variable.keys() != {"var"}
        or not isinstance(variable["var"], str)
        or type(threshold) is not int
    ):
        raise ValueError("Expected a variable and an integer threshold")

    if operator == "inf":
        bounds = (None, threshold - 1) if desired else (threshold, None)
    elif operator == "sup":
        bounds = (threshold + 1, None) if desired else (None, threshold)
    else:
        bounds = (None, threshold) if desired else (threshold + 1, None)
    return {variable["var"]: bounds}


def _combine_branches(groups: list[list[Branch]]) -> list[Branch]:
    """Combine one alternative from each group and discard contradictions."""
    combined: list[Branch] = [{}]
    for group in groups:
        next_combined = []
        for existing, alternative in cartesian_product(combined, group):
            merged = _intersect_branches(existing, alternative)
            if merged is not None:
                next_combined.append(merged)
        combined = next_combined
    return combined


def _intersect_branches(first: Branch, second: Branch) -> Branch | None:
    """Merge the bounds without overwriting requirements for a variable."""
    merged = first.copy()
    for variable, bounds in second.items():
        overlap = _intersect_bounds(merged.get(variable, (None, None)), bounds)
        if overlap is None:
            return None
        merged[variable] = overlap
    return merged


def _intersect_bounds(first: Bounds, second: Bounds) -> Bounds | None:
    """Return the inclusive overlap or None when it contains no integer."""
    lower = max(
        (n for n in (first[0], second[0]) if n is not None), default=None
    )
    upper = min(
        (n for n in (first[1], second[1]) if n is not None), default=None
    )
    if lower is not None and upper is not None and lower > upper:
        return None
    return lower, upper


def _dimension_domains(product: dict, conditions: dict) -> Branch:
    """Read OF1's independent dimension limits from its blocking rules."""
    limits = [
        rule["si"]
        for rule in product["contraintes"]
        if rule["id"] in {"R01", "R02", "R04"}
    ]
    # A dimension edit must stay outside all three blocking conditions.
    (domains,) = _condition_branches({"ou": limits}, conditions, desired=False)
    return domains


def _boundary_edits(
    configuration: dict, branch: Branch, domains: Branch
) -> dict[str, int] | None:
    """Find the nearest allowed integer for dimensions that need edits."""
    edits = {}
    for variable, bounds in branch.items():
        current = configuration.get(variable)
        if type(current) is not int:
            raise TypeError(f"Expected an integer value for {variable!r}")
        if _nearest_integer(current, bounds) == current:
            continue
        # An unrelated out-of-range value can be repaired in a later step.
        allowed = _intersect_bounds(
            bounds, domains.get(variable, (None, None))
        )
        if allowed is None:
            return None
        edits[variable] = _nearest_integer(current, allowed)
    return edits


def _nearest_integer(current: int, bounds: Bounds) -> int:
    """Keep a value in range or move it to the nearest bound."""
    lower, upper = bounds
    if lower is not None and current < lower:
        return lower
    if upper is not None and current > upper:
        return upper
    return current
