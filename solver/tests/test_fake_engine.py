"""Tests for the fake constraint engine and its violation payloads."""

import unittest
from copy import deepcopy

from configuration_solver.fake_engine import make_validator
from tests.catalogue import load_of1


class FakeConstraintEngineTests(unittest.TestCase):
    """Check the hardcoded conditions against the OF1 catalogue."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.product = load_of1()

    def setUp(self) -> None:
        self.validate = make_validator(self.product)

    def test_requested_configurations(self) -> None:
        cases = (
            ("T01", 500, 650, []),
            ("T02", 280, 650, ["R01"]),
            ("T03", 500, 280, ["R02"]),
            ("T04", 350, 350, ["R03"]),
            ("T05", 900, 650, ["R06"]),
            ("T06", 1000, 750, ["R06"]),
            ("T07", 1200, 850, ["R06"]),
            ("T08", 280, 280, ["R01", "R02", "R03"]),
            ("oversize width", 1500, 1000, ["R04"]),
            ("oversize height", 1000, 2400, ["R04"]),
            ("both oversize", 1500, 2400, ["R04", "R09"]),
            ("tall and wide", 1200, 1500, ["R09"]),
            ("short and wide", 900, 500, ["R12"]),
            ("oversize and short", 1500, 500, ["R04", "R12"]),
        )
        for name, width, height, expected in cases:
            with self.subTest(case=name):
                configuration = {"L": width, "H": height, "ouverture": "OF"}
                violations = self.validate(configuration)
                rule_ids = [rule["id"] for rule in violations]
                self.assertEqual(rule_ids, expected)

    def test_blocking_boundaries(self) -> None:
        cases = (
            (304, 500, ["R01"]),
            (305, 500, []),
            (500, 304, ["R02"]),
            (500, 305, []),
            (369, 369, ["R03"]),
            (370, 369, []),
            (369, 370, []),
            (1400, 1000, []),
            (1401, 1000, ["R04"]),
            (1000, 2350, []),
            (1000, 2351, ["R04"]),
            (1001, 1450, []),
            (1001, 1451, ["R09"]),
            (1000, 1451, []),
            (700, 550, []),
            (701, 550, ["R12"]),
            (701, 551, []),
        )
        for width, height, expected in cases:
            with self.subTest(width=width, height=height):
                configuration = {"L": width, "H": height, "ouverture": "OB1"}
                violations = self.validate(configuration)
                rule_ids = [rule["id"] for rule in violations]
                self.assertEqual(rule_ids, expected)

    def test_zone_ob_boundaries(self) -> None:
        cases = (
            (800, 650, False),
            (801, 650, True),
            (900, 651, False),
            (901, 651, True),
            (901, 750, True),
            (1000, 751, False),
            (1001, 751, True),
            (1400, 550, False),
            (1400, 551, True),
            (1400, 1450, True),
            (1400, 1451, False),
            (1401, 1450, False),
        )
        for width, height, expected in cases:
            with self.subTest(width=width, height=height):
                configuration = {"L": width, "H": height, "ouverture": "OF"}
                violations = self.validate(configuration)
                rule_ids = [rule["id"] for rule in violations]
                self.assertEqual("R06" in rule_ids, expected)

    def test_required_opening_satisfies_active_obligations(self) -> None:
        for width, height in ((900, 650), (1000, 750), (1200, 850)):
            with self.subTest(width=width, height=height):
                configuration = {"L": width, "H": height, "ouverture": "OB1"}
                self.assertEqual(self.validate(configuration), [])

    def test_violation_payloads_and_input_preservation(self) -> None:
        rules = {rule["id"]: rule for rule in self.product["contraintes"]}
        cases = (
            (280, 280, {"R01": ("L",), "R02": ("H",), "R03": ("L", "H")}),
            (900, 650, {"R06": ("L", "H", "ouverture")}),
            (1500, 2400, {"R04": ("L", "H"), "R09": ("L", "H")}),
            (900, 500, {"R12": ("L", "H")}),
        )
        for width, height, involved_variables in cases:
            with self.subTest(width=width, height=height):
                configuration = {
                    "L": width,
                    "H": height,
                    "ouverture": "OF",
                    "traverse": ["TRAVERSE"],
                }
                original = deepcopy(configuration)
                expected = [
                    {
                        "id": rule_id,
                        "si": rules[rule_id]["si"],
                        "alors": rules[rule_id]["alors"],
                        "message": rules[rule_id]["message"],
                        "variables": {name: original[name] for name in names},
                    }
                    for rule_id, names in involved_variables.items()
                ]
                self.assertEqual(self.validate(configuration), expected)
                self.assertEqual(configuration, original)
