"""Tests for single-rule repairs against the current OF1 product."""

import unittest
from copy import deepcopy

from configuration_solver.candidates import generate_candidates
from configuration_solver.fake_engine import make_validator
from tests.catalogue import load_of1


class CandidateGenerationTests(unittest.TestCase):
    """Check repairs for all OF1 rules and the supported expressions."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.product = load_of1()

    def setUp(self) -> None:
        self.validate = make_validator(self.product)

    def test_repairs_for_each_blocking_rule(self) -> None:
        cases = (
            ("R01", 280, 650, [{"L": 305}]),
            ("R02", 500, 280, [{"H": 305}]),
            ("R03", 350, 350, [{"L": 370}, {"H": 370}]),
            ("R04", 1500, 1000, [{"L": 1400}]),
            ("R04", 1500, 2400, [{"L": 1400, "H": 2350}]),
            ("R09", 1200, 1500, [{"H": 1450}, {"L": 1000}]),
            ("R12", 900, 500, [{"H": 551}, {"L": 700}]),
        )
        for rule_id, width, height, edits in cases:
            with self.subTest(rule=rule_id, width=width, height=height):
                configuration = {"L": width, "H": height, "ouverture": "OF"}
                violation = self._violation_for(configuration, rule_id)
                candidates = generate_candidates(
                    configuration, violation, self.product
                )

                self.assertEqual(
                    candidates, [{**configuration, **edit} for edit in edits]
                )
                for candidate in candidates:
                    remaining = [
                        rule["id"] for rule in self.validate(candidate)
                    ]
                    self.assertNotIn(rule_id, remaining)

    def test_r06_imposes_ob1_first_and_other_repairs_leave_the_whole_zone(
        self,
    ) -> None:
        cases = (
            (900, 650, {"H": 651}),
            (1200, 650, {"L": 900, "H": 651}),
            (1000, 750, {"H": 751}),
            (1200, 850, {"L": 1000}),
        )
        for width, height, example_edit in cases:
            with self.subTest(width=width, height=height):
                configuration = {"L": width, "H": height, "ouverture": "OF"}
                violation = self._violation_for(configuration, "R06")
                imposed, *alternatives = generate_candidates(
                    configuration, violation, self.product
                )

                self.assertEqual(
                    imposed, {**configuration, "ouverture": "OB1"}
                )
                self.assertIn({**configuration, **example_edit}, alternatives)
                dimensions = {
                    (candidate["L"], candidate["H"])
                    for candidate in alternatives
                }
                self.assertEqual(len(alternatives), len(dimensions))
                if width == 1200 and height == 650:
                    self.assertNotIn({**configuration, "H": 651}, alternatives)
                for candidate in alternatives:
                    self.assertEqual(candidate["ouverture"], "OF")
                    self.assertLessEqual(candidate["L"], 1400)
                    remaining = [
                        rule["id"] for rule in self.validate(candidate)
                    ]
                    self.assertNotIn("R06", remaining)

    def test_candidates_preserve_input_and_multi_choice_values(self) -> None:
        configuration = {
            "L": 350,
            "H": 350,
            "ouverture": "OF",
            "traverse": ["TRAVERSE"],
        }
        original = deepcopy(configuration)
        violation = self._violation_for(configuration, "R03")
        violation_before = deepcopy(violation)
        first, second = generate_candidates(
            configuration, violation, self.product
        )

        self.assertEqual(first["traverse"], ["TRAVERSE"])
        self.assertEqual(second["traverse"], ["TRAVERSE"])
        first["traverse"].clear()
        self.assertEqual(second["traverse"], ["TRAVERSE"])
        self.assertEqual(configuration, original)
        self.assertEqual(violation, violation_before)

    def test_unrelated_violations_can_be_repaired_in_a_later_step(
        self,
    ) -> None:
        configuration = {"L": 280, "H": 280, "ouverture": "OF"}
        violation = self._violation_for(configuration, "R01")
        (candidate,) = generate_candidates(
            configuration, violation, self.product
        )

        self.assertEqual(candidate, {**configuration, "L": 305})
        self.assertEqual(
            [rule["id"] for rule in self.validate(candidate)], ["R02", "R03"]
        )

    def test_nested_references_and_negation(self) -> None:
        product = {
            **self.product,
            "conditions": {
                "NARROW": {"inf": [{"var": "L"}, 800]},
                "FIT": {
                    "et": [
                        {"ref": "NARROW"},
                        {
                            "ou": [
                                {"sup": [{"var": "H"}, 700]},
                                {"non": {"sup": [{"var": "H"}, 550]}},
                            ]
                        },
                    ],
                },
            },
        }
        configuration = {"L": 900, "H": 650}
        violation = {
            "si": {"non": {"ref": "FIT"}},
            "alors": [{"bloquer": True}],
        }

        self.assertEqual(
            generate_candidates(configuration, violation, product),
            [{"L": 799, "H": 701}, {"L": 799, "H": 550}],
        )

    def test_intersects_repeated_bounds_and_keeps_inclusive_endpoint(
        self,
    ) -> None:
        condition = {
            "ou": [
                {"inf": [{"var": "L"}, 900]},
                {"inf": [{"var": "L"}, 800]},
                {"sup": [{"var": "L"}, 900]},
            ]
        }
        candidates = self._block_repairs({"L": 750}, condition)
        self.assertEqual(candidates, [{"L": 900}])

    def test_discards_contradictory_branch_and_keeps_feasible_branch(
        self,
    ) -> None:
        condition = {
            "ou": [
                {"inf": [{"var": "L"}, 900]},
                {
                    "et": [
                        {"sup": [{"var": "L"}, 800]},
                        {"sup": [{"var": "H"}, 600]},
                    ]
                },
            ]
        }
        candidates = self._block_repairs({"L": 850, "H": 650}, condition)
        self.assertEqual(candidates, [{"L": 900, "H": 600}])

    def test_deduplicates_equivalent_alternatives(self) -> None:
        comparison = {"inf": [{"var": "L"}, 305]}
        candidates = self._block_repairs(
            {"L": 280}, {"et": [comparison, comparison]}
        )
        self.assertEqual(candidates, [{"L": 305}])

    def test_intersects_repair_with_dimension_domain(self) -> None:
        cases = (
            ("L", "sup", 304, []),
            ("L", "sup", 305, [305]),
            ("L", "inf", 1400, [1400]),
            ("L", "inf", 1401, []),
            ("H", "inf_egal", 2349, [2350]),
            ("H", "inf_egal", 2350, []),
        )
        for variable, operator, threshold, targets in cases:
            with self.subTest(variable=variable, threshold=threshold):
                condition = {operator: [{"var": variable}, threshold]}
                candidates = self._block_repairs({variable: 500}, condition)
                self.assertEqual(
                    candidates, [{variable: target} for target in targets]
                )

    def test_rejects_unsupported_conditions_and_actions(self) -> None:
        comparison = {"inf": [{"var": "L"}, 305]}
        blocking = [{"bloquer": True}]
        cases = (
            ({"ref": "UNKNOWN"}, blocking),
            ({"egal": [{"var": "L"}, 305]}, blocking),
            ({"inf": [{"var": "L"}, 305.5]}, blocking),
            ({"et": []}, blocking),
            (
                comparison,
                [{"interdire": {"var": "ouverture", "valeur": "OF"}}],
            ),
            (comparison, [{"imposer": {"var": "ouverture"}}]),
            (comparison, blocking * 2),
        )
        for condition, actions in cases:
            with self.subTest(condition=condition, actions=actions):
                violation = {"si": condition, "alors": actions}
                with self.assertRaises(ValueError):
                    generate_candidates({"L": 280}, violation, self.product)

    def _violation_for(self, configuration: dict, rule_id: str) -> dict:
        """Find a genuine violation for a candidate-generation test."""
        return next(
            rule
            for rule in self.validate(configuration)
            if rule["id"] == rule_id
        )

    def _block_repairs(
        self, configuration: dict, condition: dict
    ) -> list[dict]:
        """Generate repairs for an isolated synthetic blocking condition."""
        violation = {"si": condition, "alors": [{"bloquer": True}]}
        return generate_candidates(configuration, violation, self.product)
