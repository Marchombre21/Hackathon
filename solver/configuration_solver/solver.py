"""Search for Pareto-optimal repairs among reachable configurations."""

from collections.abc import Callable
from copy import deepcopy
from heapq import heappop, heappush
from itertools import count
from time import perf_counter

from .candidates import generate_candidates
from .distance import configuration_distance
from .pareto import configuration_key, dominates, select_pareto_front

__all__ = [
    "configuration_distance",
    "dominates",
    "generate_candidates",
    "select_pareto_front",
    "solve",
]

_QueueEntry = tuple[tuple[int, int, int], dict, dict]


def solve(
    original: dict,
    product: dict,
    validate: Callable[[dict], list[dict]],
    *,
    max_iterations: int = 1000,
) -> dict:
    """Find non-dominated repairs within a budget of distinct evaluations.

    The injected validator reports violations without editing its input.
    Generated counts include duplicates emitted by the candidate generator.
    """
    if type(max_iterations) is not int or max_iterations < 1:
        raise ValueError("max_iterations must be a positive integer")

    started_at = perf_counter()
    variables = {variable["id"]: variable for variable in product["variables"]}
    insertion_orders = count()
    root = deepcopy(original)
    root_distance = configuration_distance(original, root, variables)
    pending = [_queue_entry(root, root_distance, next(insertion_orders))]
    discovered = {configuration_key(root)}

    initial_rule_ids = []
    valid_suggestions = []
    evaluated_count = generated_count = duplicate_count = 0

    while pending and evaluated_count < max_iterations:
        _, candidate, distance = heappop(pending)
        violations = validate(candidate)
        evaluated_count += 1
        if evaluated_count == 1:
            initial_rule_ids = [violation["id"] for violation in violations]

        if not violations:
            valid_suggestions.append(
                {
                    "configuration": candidate,
                    **distance,
                    "resolved_constraints": initial_rule_ids,
                }
            )
            continue

        repairs = generate_candidates(candidate, violations[0], product)
        generated_count += len(repairs)
        for repair in repairs:
            key = configuration_key(repair)
            if key in discovered:
                duplicate_count += 1
                continue
            discovered.add(key)

            repair_distance = configuration_distance(
                original, repair, variables
            )
            heappush(
                pending,
                _queue_entry(repair, repair_distance, next(insertion_orders)),
            )

    suggestions = select_pareto_front(valid_suggestions)
    return {
        "status": "iteration_limit" if pending else "exhausted",
        "suggestions": suggestions,
        "evaluated_count": evaluated_count,
        "generated_count": generated_count,
        "duplicate_count": duplicate_count,
        "elapsed_ms": (perf_counter() - started_at) * 1000,
    }


def _queue_entry(
    configuration: dict, distance: dict, insertion_order: int
) -> _QueueEntry:
    """Order heap entries by distance, with ties settled by arrival order."""
    priority = (
        distance["modified_variables"],
        distance["numerical_variation_mm"],
        insertion_order,
    )
    return priority, configuration, distance
