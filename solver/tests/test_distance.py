"""Tests for configuration distance using the OF1 variable definitions."""

import unittest
from copy import deepcopy

from configuration_solver.distance import configuration_distance
from tests.catalogue import load_of1


class ConfigurationDistanceTests(unittest.TestCase):
    """Check both metrics and the itemized changes from the original."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.variables = {
            variable["id"]: variable for variable in load_of1()["variables"]
        }

    def setUp(self) -> None:
        self.original = {"L": 350, "H": 650, "ouverture": "OF"}

    def test_unchanged_configuration_has_zero_distance(self) -> None:
        candidate = self.original.copy()
        self.assertEqual(
            configuration_distance(self.original, candidate, self.variables),
            {
                "modified_variables": 0,
                "numerical_variation_mm": 0,
                "changes": [],
            },
        )

    def test_numerical_increase_and_decrease_use_absolute_difference(
        self,
    ) -> None:
        for variable, target, millimeters in (("L", 370, 20), ("H", 625, 25)):
            with self.subTest(variable=variable, target=target):
                candidate = {**self.original, variable: target}
                expected = {
                    "modified_variables": 1,
                    "numerical_variation_mm": millimeters,
                    "changes": [
                        {
                            "variable": variable,
                            "current": self.original[variable],
                            "target": target,
                            "numerical_variation_mm": millimeters,
                        }
                    ],
                }
                result = configuration_distance(
                    self.original, candidate, self.variables
                )
                self.assertEqual(result, expected)

    def test_categorical_change_adds_one_modified_variable_and_zero_mm(
        self,
    ) -> None:
        candidate = {**self.original, "ouverture": "OB1"}
        expected = {
            "modified_variables": 1,
            "numerical_variation_mm": 0,
            "changes": [
                {
                    "variable": "ouverture",
                    "current": "OF",
                    "target": "OB1",
                    "numerical_variation_mm": 0,
                }
            ],
        }
        self.assertEqual(
            configuration_distance(self.original, candidate, self.variables),
            expected,
        )

    def test_sums_mixed_changes_relative_to_original(self) -> None:
        candidate = {
            "L": 370,
            "H": 625,
            "ouverture": "OB1",
            "traverse": ["TRAVERSE"],
        }
        original_before = self.original.copy()
        candidate_before = deepcopy(candidate)
        result = configuration_distance(
            self.original, candidate, self.variables
        )

        self.assertEqual(result["modified_variables"], 4)
        self.assertEqual(result["numerical_variation_mm"], 45)
        self.assertEqual(
            [change["variable"] for change in result["changes"]],
            ["H", "L", "ouverture", "traverse"],
        )
        result["changes"][-1]["target"].clear()
        self.assertEqual(self.original, original_before)
        self.assertEqual(candidate, candidate_before)

    def test_multiple_choice_addition_and_removal_count_once(self) -> None:
        with_traverse = {**self.original, "traverse": ["TRAVERSE"]}
        cases = (
            (self.original, with_traverse, None, ["TRAVERSE"]),
            (with_traverse, self.original, ["TRAVERSE"], None),
        )
        for original, candidate, current, target in cases:
            with self.subTest(current=current, target=target):
                expected = {
                    "modified_variables": 1,
                    "numerical_variation_mm": 0,
                    "changes": [
                        {
                            "variable": "traverse",
                            "current": current,
                            "target": target,
                            "numerical_variation_mm": 0,
                        }
                    ],
                }
                result = configuration_distance(
                    original, candidate, self.variables
                )
                self.assertEqual(result, expected)

    def test_multiple_choices_are_compared_without_regard_to_order(
        self,
    ) -> None:
        # Use a second option ID to exercise reordering.
        original = {**self.original, "traverse": ["TRAVERSE", "EXTRA"]}
        candidate = {**self.original, "traverse": ["EXTRA", "TRAVERSE"]}
        result = configuration_distance(original, candidate, self.variables)
        self.assertEqual(
            result,
            {
                "modified_variables": 0,
                "numerical_variation_mm": 0,
                "changes": [],
            },
        )

    def test_omitted_multiple_choice_equals_an_empty_selection(self) -> None:
        candidate = {**self.original, "traverse": []}
        result = configuration_distance(
            self.original, candidate, self.variables
        )
        self.assertEqual(
            result,
            {
                "modified_variables": 0,
                "numerical_variation_mm": 0,
                "changes": [],
            },
        )
