"""Tests for dominance and selection among already-valid suggestions."""

import unittest
from copy import deepcopy

from configuration_solver.pareto import dominates, select_pareto_front


def _metrics(modified_variables: int, numerical_variation_mm: int) -> dict:
    """Build the two objective values for an isolated selection test."""
    return {
        "modified_variables": modified_variables,
        "numerical_variation_mm": numerical_variation_mm,
    }


def _suggestion(
    configuration: dict, modified_variables: int, numerical_variation_mm: int
) -> dict:
    """Build a suggestion without invoking distance or validation."""
    return {
        "configuration": configuration,
        **_metrics(modified_variables, numerical_variation_mm),
    }


class ParetoSelectionTests(unittest.TestCase):
    """Check the Pareto front and how equivalent configurations are handled."""

    def test_dominance_requires_one_improvement_and_no_regression(
        self,
    ) -> None:
        cases = (
            ("both improve", (1, 10), (2, 20), True),
            ("only change count improves", (1, 10), (2, 10), True),
            ("only variation improves", (1, 10), (1, 20), True),
            ("trade-off", (1, 20), (2, 10), False),
            ("equal metrics", (1, 10), (1, 10), False),
        )
        for name, first_values, second_values, expected in cases:
            with self.subTest(case=name):
                first = _metrics(*first_values)
                second = _metrics(*second_values)
                self.assertEqual(dominates(first, second), expected)
                self.assertFalse(dominates(second, first))

    def test_retains_tradeoffs_in_input_order_and_filters_dominated(
        self,
    ) -> None:
        less_variation = _suggestion(
            {"L": 1200, "H": 1450, "ouverture": "OB1"}, 2, 1
        )
        fewer_edits = _suggestion(
            {"L": 1000, "H": 1451, "ouverture": "OF"}, 1, 200
        )
        dominated = _suggestion(
            {"L": 999, "H": 1451, "ouverture": "OF"}, 1, 201
        )
        suggestions = [less_variation, dominated, fewer_edits]
        self.assertEqual(
            select_pareto_front(suggestions), [less_variation, fewer_edits]
        )

    def test_retains_distinct_configurations_with_equal_metrics(self) -> None:
        width_repair = _suggestion(
            {"L": 370, "H": 350, "ouverture": "OF"}, 1, 20
        )
        height_repair = _suggestion(
            {"L": 350, "H": 370, "ouverture": "OF"}, 1, 20
        )
        suggestions = [width_repair, height_repair]
        self.assertEqual(select_pareto_front(suggestions), suggestions)

    def test_deduplicates_equivalent_choice_lists_and_keeps_first(
        self,
    ) -> None:
        # A second option ID makes a change in selection order observable.
        first = _suggestion(
            {
                "L": 370,
                "H": 350,
                "ouverture": "OF",
                "traverse": ["TRAVERSE", "EXTRA"],
            },
            1,
            20,
        )
        reordered = _suggestion(
            {
                "L": 370,
                "H": 350,
                "ouverture": "OF",
                "traverse": ["EXTRA", "TRAVERSE"],
            },
            1,
            20,
        )
        self.assertEqual(
            select_pareto_front([first, deepcopy(first), reordered]), [first]
        )

    def test_deduplicates_missing_and_empty_choice_lists(self) -> None:
        configuration = {"L": 370, "H": 350, "ouverture": "OF"}
        omitted = _suggestion(configuration, 1, 20)
        empty = _suggestion({**configuration, "traverse": []}, 1, 20)
        self.assertEqual(select_pareto_front([omitted, empty]), [omitted])

    def test_empty_input_has_empty_front(self) -> None:
        self.assertEqual(select_pareto_front([]), [])

    def test_preserves_inputs_and_copies_nested_suggestion_values(
        self,
    ) -> None:
        suggestion = _suggestion(
            {"L": 370, "H": 350, "ouverture": "OF", "traverse": ["TRAVERSE"]},
            1,
            20,
        )
        suggestion["changes"] = [
            {"variable": "L", "current": 350, "target": 370}
        ]
        suggestions = [suggestion]
        original = deepcopy(suggestions)

        (selected,) = select_pareto_front(suggestions)
        self.assertEqual(suggestions, original)
        selected["configuration"]["traverse"].clear()
        selected["changes"][0]["target"] = 375
        self.assertEqual(suggestions, original)
