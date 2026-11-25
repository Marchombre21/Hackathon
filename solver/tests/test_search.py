"""Tests for best-first repair search and its Pareto results."""

import unittest
from copy import deepcopy
from unittest.mock import Mock, call, patch

from configuration_solver.fake_engine import make_validator
from configuration_solver.solver import solve
from tests.catalogue import load_of1


def _configuration(width: int, height: int, opening: str = "OF") -> dict:
    """Build a window configuration with an explicit opening."""
    return {"L": width, "H": height, "ouverture": opening}


class SearchTests(unittest.TestCase):
    """Check search integration and evaluate its behavior in small graphs."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.product = load_of1()

    def setUp(self) -> None:
        self.validate = make_validator(self.product)

    def test_already_valid_configuration_is_the_only_suggestion(self) -> None:
        original = {**_configuration(500, 650), "traverse": ["TRAVERSE"]}
        before = deepcopy(original)
        result = self._solve_of1(original)

        self.assertEqual(result["status"], "exhausted")
        self.assertEqual(result["evaluated_count"], 1)
        self.assertEqual(result["generated_count"], 0)
        self.assertEqual(result["duplicate_count"], 0)
        self.assertGreaterEqual(result["elapsed_ms"], 0)
        (suggestion,) = result["suggestions"]
        self.assertEqual(
            suggestion,
            {
                "configuration": before,
                "modified_variables": 0,
                "numerical_variation_mm": 0,
                "changes": [],
                "resolved_constraints": [],
            },
        )
        suggestion["configuration"]["traverse"].clear()
        self.assertEqual(original, before)

    def test_equal_distance_repairs_keep_insertion_order(self) -> None:
        result = self._solve_of1(_configuration(350, 350))

        self.assertEqual(result["status"], "exhausted")
        self.assertEqual(result["evaluated_count"], 3)
        self.assertEqual(result["generated_count"], 2)
        self.assertEqual(
            self._summary(result),
            [
                (_configuration(370, 350), 1, 20, ["R03"]),
                (_configuration(350, 370), 1, 20, ["R03"]),
            ],
        )
        self.assertEqual(
            result["suggestions"][0]["changes"],
            [
                {
                    "variable": "L",
                    "current": 350,
                    "target": 370,
                    "numerical_variation_mm": 20,
                }
            ],
        )

    def test_successive_repairs_resolve_all_initial_violations(self) -> None:
        original = {**_configuration(280, 280), "traverse": ["TRAVERSE"]}
        before = deepcopy(original)
        result = self._solve_of1(original)

        self.assertEqual(original, before)
        self.assertEqual(
            self._summary(result),
            [
                (
                    {**before, "L": 370, "H": 305},
                    2,
                    115,
                    ["R01", "R02", "R03"],
                ),
                (
                    {**before, "L": 305, "H": 370},
                    2,
                    115,
                    ["R01", "R02", "R03"],
                ),
            ],
        )

    def test_simultaneous_repair_can_lead_to_a_second_repair(self) -> None:
        original = _configuration(1500, 2400)
        recorded_validate = Mock(wraps=self.validate)
        result = solve(original, self.product, recorded_validate)

        self.assertEqual(
            recorded_validate.call_args_list[:2],
            [
                call(original),
                call(_configuration(1400, 2350)),
            ],
        )
        self.assertEqual(
            self._summary(result),
            [
                (_configuration(1000, 2350), 2, 550, ["R04", "R09"]),
            ],
        )
        self.assertEqual(
            self.validate(result["suggestions"][0]["configuration"]), []
        )

    def test_search_retains_tradeoffs_after_first_valid_result(self) -> None:
        result = self._solve_of1(_configuration(1200, 1451))

        self.assertEqual(result["status"], "exhausted")
        self.assertEqual(
            self._summary(result),
            [
                (_configuration(1000, 1451), 1, 200, ["R09"]),
                (_configuration(1200, 1450, "OB1"), 2, 1, ["R09"]),
            ],
        )

    def test_iteration_limit_reports_whether_work_remains(self) -> None:
        original = _configuration(350, 350)
        cases = (
            (1, "iteration_limit", 0),
            (2, "iteration_limit", 1),
            (3, "exhausted", 2),
        )
        for budget, status, suggestions in cases:
            with self.subTest(budget=budget):
                result = self._solve_of1(original, max_iterations=budget)
                self.assertEqual(result["status"], status)
                self.assertEqual(result["evaluated_count"], budget)
                self.assertEqual(len(result["suggestions"]), suggestions)

    def test_discovers_each_state_once_even_with_cycles_and_reordered_choices(
        self,
    ) -> None:
        options = ["TRAVERSE", "EXTRA"]
        original = {**_configuration(350, 350), "traverse": options}
        left = {**original, "L": 370}
        right = {**original, "H": 370}
        first = {"id": "FIRST"}
        second = {"id": "SECOND"}
        remaining = {"id": "REMAINING"}

        def validate(configuration: dict) -> list[dict]:
            if configuration["H"] == 370:
                return []
            if configuration["L"] == 350:
                return [first, second]
            return [remaining]

        reordered = {"traverse": options[::-1]}
        recorded_validate = Mock(wraps=validate)
        with patch(
            "configuration_solver.solver.generate_candidates",
            side_effect=[
                [left, {**left, **reordered}, right],
                [{**original, **reordered}, {**right, **reordered}],
            ],
        ) as generate:
            result = solve(original, self.product, recorded_validate)

        self.assertEqual(
            recorded_validate.call_args_list,
            [call(original), call(left), call(right)],
        )
        self.assertEqual(
            generate.call_args_list,
            [
                call(original, first, self.product),
                call(left, remaining, self.product),
            ],
        )
        self.assertEqual(result["status"], "exhausted")
        self.assertEqual(result["evaluated_count"], 3)
        self.assertEqual(result["generated_count"], 5)
        self.assertEqual(result["duplicate_count"], 3)
        self.assertEqual(
            self._summary(result), [(right, 1, 20, ["FIRST", "SECOND"])]
        )
        self.assertEqual(
            validate(result["suggestions"][0]["configuration"]), []
        )

    def test_dominated_invalid_state_can_lead_to_a_better_solution(
        self,
    ) -> None:
        original = _configuration(350, 650)
        first_valid = _configuration(360, 650)
        farther = _configuration(400, 700)
        closer = _configuration(350, 655)

        def validate(configuration: dict) -> list[dict]:
            return (
                [{"id": "CONFLICT"}]
                if configuration in (original, farther)
                else []
            )

        recorded_validate = Mock(wraps=validate)
        with patch(
            "configuration_solver.solver.generate_candidates",
            side_effect=[
                [farther, first_valid],
                [closer],
            ],
        ):
            result = solve(original, self.product, recorded_validate)

        self.assertEqual(
            recorded_validate.call_args_list,
            [
                call(original),
                call(first_valid),
                call(farther),
                call(closer),
            ],
        )
        self.assertEqual(self._summary(result), [(closer, 1, 5, ["CONFLICT"])])
        self.assertEqual(
            validate(result["suggestions"][0]["configuration"]), []
        )

    def _solve_of1(
        self, original: dict, *, max_iterations: int = 1000
    ) -> dict:
        """Run the search and revalidate all advertised OF1 suggestions."""
        result = solve(
            original,
            self.product,
            self.validate,
            max_iterations=max_iterations,
        )
        for suggestion in result["suggestions"]:
            self.assertEqual(self.validate(suggestion["configuration"]), [])
        return result

    @staticmethod
    def _summary(result: dict) -> list[tuple[dict, int, int, list[str]]]:
        """Extract the information shared by most search assertions."""
        return [
            (
                suggestion["configuration"],
                suggestion["modified_variables"],
                suggestion["numerical_variation_mm"],
                suggestion["resolved_constraints"],
            )
            for suggestion in result["suggestions"]
        ]
