"""Run the OF1 configuration repair solver from the command line."""

import argparse
import json
import os
import sys
from pathlib import Path

from configuration_solver.fake_engine import make_validator
from configuration_solver.solver import solve
from opening_text import OPENING_LABELS, tilt_and_turn_change


def main() -> None:
    """Read an OF1 configuration and print the selected report format."""
    product_path = (
        Path(__file__).resolve().parents[1] / "exemples" / "produits" / "OF1.json"
    )
    product = json.loads(product_path.read_text(encoding="utf-8"))
    opening = next(
        variable
        for variable in product["variables"]
        if variable["id"] == "ouverture"
    )
    opening_ids = [option["id"] for option in opening["options"]]

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("width", type=int, help="Width in millimeters")
    parser.add_argument("height", type=int, help="Height in millimeters")
    parser.add_argument(
        "opening",
        choices=opening_ids,
        help=", ".join(
            f"{code} = {OPENING_LABELS[code]}" for code in opening_ids
        ),
    )
    parser.add_argument(
        "--traverse", action="store_true", help="Select TRAVERSE"
    )
    parser.add_argument(
        "--max-iterations", type=int, help="Maximum distinct evaluations"
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Show a readable report instead of JSON",
    )
    args = parser.parse_args()

    search_options = {}
    if args.max_iterations is not None:
        if args.max_iterations < 1:
            parser.error("--max-iterations must be a positive integer")
        search_options["max_iterations"] = args.max_iterations

    configuration = {
        "L": args.width,
        "H": args.height,
        "ouverture": args.opening,
    }
    if args.traverse:
        configuration["traverse"] = ["TRAVERSE"]

    validate = make_validator(product)
    initial_violations = validate(configuration)
    result = solve(configuration, product, validate, **search_options)
    status_message = (
        "Search exhausted. No configurations left to explore."
        if result["status"] == "exhausted"
        else "Search interrupted by the limit. Suggestions are provisional."
    )
    report = {
        "initial_configuration": configuration,
        "initial_violations": initial_violations,
        "status_message": status_message,
        **result,
    }
    if args.verbose:
        use_color = sys.stdout.isatty() and "NO_COLOR" not in os.environ
        print(format_verbose_report(report, use_color=use_color))
    else:
        print(json.dumps(report, ensure_ascii=False, indent=2))


def format_verbose_report(report: dict, *, use_color: bool = False) -> str:
    """Render the completed search report without invoking the solver."""
    violations = [
        f"  {_color(violation['id'], 31, use_color)}  {violation['message']}"
        for violation in report["initial_violations"]
    ]
    sections = (
        (
            "Initial configuration",
            [
                f"  {_configuration_text(report['initial_configuration'])}",
            ],
        ),
        ("Constraint violations", violations or ["  No violations."]),
        (
            "Proposed suggestions",
            _suggestion_lines(report["suggestions"], use_color),
        ),
        (
            "Search statistics and termination",
            [
                f"  {report['status_message']}",
                f"  Evaluated configurations  {report['evaluated_count']}",
                f"  Generated candidates       {report['generated_count']}",
                f"  Duplicate candidates       {report['duplicate_count']}",
                f"  Elapsed                    {report['elapsed_ms']:.2f} ms",
            ],
        ),
    )
    return "\n\n".join(
        "\n".join((title, "-" * len(title), *lines))
        for title, lines in sections
    )


def _suggestion_lines(suggestions: list[dict], use_color: bool) -> list[str]:
    """Display suggestion configurations, metrics, and individual edits."""
    if not suggestions:
        return ["  No valid suggestions found."]

    lines = []
    for index, suggestion in enumerate(suggestions, start=1):
        if lines:
            lines.append("")
        title = _color(f"Suggestion {index}", 32, use_color)
        variation = suggestion["numerical_variation_mm"]
        lines.extend(
            [
                f"  {title}",
                f"    {_configuration_text(suggestion['configuration'])}",
                f"    Modified variables   {suggestion['modified_variables']}",
                f"    Numerical variation  {variation} mm",
                "    Itemized changes",
            ]
        )
        changes = suggestion["changes"]
        lines.extend(
            [_change_line(change) for change in changes]
            or ["      No changes."]
        )
    return lines


def _configuration_text(configuration: dict) -> str:
    """Display the supplied variable IDs and values together."""
    return ", ".join(
        OPENING_LABELS[value]
        if variable == "ouverture"
        else f"{variable}={_value_text(value)}"
        for variable, value in configuration.items()
    )


def _change_line(change: dict) -> str:
    """Describe a single edit and show its numerical variation if present."""
    if change["variable"] == "ouverture":
        action, current, target = tilt_and_turn_change(
            change["current"], change["target"]
        )
        return f"      {action}  ({current} -> {target})"
    current = _value_text(change["current"])
    target = _value_text(change["target"])
    variation = change["numerical_variation_mm"]
    suffix = f"  ({variation} mm)" if variation else ""
    return f"      {change['variable']}  {current} -> {target}{suffix}"


def _value_text(value: object) -> str:
    """Render a scalar, selection list, or missing value."""
    if isinstance(value, list):
        return f"[{', '.join(map(str, value))}]"
    if value is None:
        return "(unset)"
    return str(value)


def _color(text: str, code: int, enabled: bool) -> str:
    """Apply a terminal color when enabled."""
    return f"\x1b[{code}m{text}\x1b[0m" if enabled else text


if __name__ == "__main__":
    main()
