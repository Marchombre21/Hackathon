"""Hardcoded validator for the seven business constraints in OF1."""

from collections.abc import Callable
from copy import deepcopy


def make_validator(product: dict) -> Callable[[dict], list[dict]]:
    """Build a validator that reports violations in product rule order."""
    rules = product["contraintes"]

    def validate(configuration: dict) -> list[dict]:
        """Report violations for input with dimensions and opening selected."""
        conditions = _rule_conditions(configuration["L"], configuration["H"])
        violations = []
        for rule in rules:
            condition_matches, variable_ids = conditions[rule["id"]]
            if not condition_matches:
                continue

            obligation = rule["alors"][0].get("imposer")
            if obligation is not None:
                required_variable = obligation["var"]
                if configuration[required_variable] == obligation["valeur"]:
                    continue
                variable_ids += (required_variable,)

            violation = _build_violation(rule, configuration, variable_ids)
            violations.append(violation)
        return violations

    return validate


def _rule_conditions(
    width: int, height: int
) -> dict[str, tuple[bool, tuple[str, ...]]]:
    """Return each condition result and the variables it checks."""
    in_ob_zone = width <= 1400 and (
        (550 < height <= 650 and width > 800)
        or (650 < height <= 750 and width > 900)
        or (750 < height <= 1450 and width > 1000)
    )
    return {
        "R01": (width < 305, ("L",)),
        "R02": (height < 305, ("H",)),
        "R03": (width < 370 and height < 370, ("L", "H")),
        "R04": (width > 1400 or height > 2350, ("L", "H")),
        "R06": (in_ob_zone, ("H", "L")),
        "R09": (height > 1450 and width > 1000, ("H", "L")),
        "R12": (height <= 550 and width > 700, ("H", "L")),
    }


def _build_violation(
    rule: dict, configuration: dict, variable_ids: tuple[str, ...]
) -> dict:
    """Build the violation payload for a rule and its involved variables."""
    # Copy nested data so callers can edit the payload safely.
    return {
        "id": rule["id"],
        "si": deepcopy(rule["si"]),
        "alors": deepcopy(rule["alors"]),
        "variables": {
            variable_id: configuration[variable_id]
            for variable_id in variable_ids
        },
        "message": rule["message"],
    }
