"""Exercise the OF1 demo through its command-line interface."""

import json
import subprocess
import sys
import unittest
from pathlib import Path

from demo import format_verbose_report
from tests.catalogue import load_of1

DEMO_PATH = Path(__file__).resolve().parents[1] / "demo.py"


class DemoTests(unittest.TestCase):
    """Check the report contents and optional demo arguments."""

    def test_reports_the_initial_violation_and_both_tied_repairs(self) -> None:
        report = json.loads(self._run_demo("350", "350", "OF"))
        self.assertEqual(
            report["initial_configuration"],
            {"L": 350, "H": 350, "ouverture": "OF"},
        )
        self.assertEqual(
            [v["id"] for v in report["initial_violations"]], ["R03"]
        )
        self.assertEqual(report["status"], "exhausted")
        self.assertIn("exhausted", report["status_message"])
        self.assertEqual(report["evaluated_count"], 3)
        self.assertEqual(report["generated_count"], 2)
        self.assertEqual(report["duplicate_count"], 0)
        self.assertGreaterEqual(report["elapsed_ms"], 0)
        self.assertEqual(
            [s["changes"] for s in report["suggestions"]],
            [
                [
                    {
                        "variable": side,
                        "current": 350,
                        "target": 370,
                        "numerical_variation_mm": 20,
                    }
                ]
                for side in ("L", "H")
            ],
        )

    def test_reports_interruption_and_preserves_optional_traverse(
        self,
    ) -> None:
        report = json.loads(
            self._run_demo(
                "350", "350", "OB1", "--traverse", "--max-iterations", "2"
            )
        )
        self.assertEqual(report["status"], "iteration_limit")
        self.assertIn("interrupted", report["status_message"])
        self.assertEqual(report["evaluated_count"], 2)
        self.assertEqual(
            report["initial_configuration"]["traverse"], ["TRAVERSE"]
        )
        (suggestion,) = report["suggestions"]
        self.assertEqual(suggestion["configuration"]["traverse"], ["TRAVERSE"])
        self.assertEqual(suggestion["configuration"]["ouverture"], "OB1")

    def test_verbose_report_displays_sections_and_original_rule_message(
        self,
    ) -> None:
        text = self._run_demo("350", "350", "OF", "--traverse", "-v")
        headings = [
            "Initial configuration",
            "Constraint violations",
            "Proposed suggestions",
            "Search statistics and termination",
        ]
        self.assertEqual(
            [line for line in text.splitlines() if line in headings], headings
        )
        rule = next(
            rule for rule in load_of1()["contraintes"] if rule["id"] == "R03"
        )
        self.assertIn(f"R03  {rule['message']}", text)
        self.assertIn(
            "L=350, H=350, Ouverture à la française, traverse=[TRAVERSE]", text
        )
        self.assertIn("Suggestion 2", text)
        self.assertIn("Modified variables   1", text)
        self.assertIn("Numerical variation  20 mm", text)
        self.assertIn("L  350 -> 370  (20 mm)", text)
        self.assertIn("H  350 -> 370  (20 mm)", text)
        self.assertIn("Evaluated configurations  3", text)
        self.assertIn("Generated candidates       2", text)
        self.assertIn("Duplicate candidates       0", text)
        self.assertRegex(text, r"Elapsed\s+\d+\.\d+ ms")
        self.assertIn("Search exhausted", text)
        self.assertNotIn("\x1b[", text)

    def test_verbose_status_marks_interrupted_suggestions_as_provisional(
        self,
    ) -> None:
        text = self._run_demo(
            "350", "350", "OF", "--verbose", "--max-iterations", "2"
        )
        self.assertIn("Suggestion 1", text)
        self.assertNotIn("Suggestion 2", text)
        self.assertIn("Search interrupted", text)
        self.assertIn("Suggestions are provisional.", text)

    def test_verbose_empty_sections_have_explicit_messages(self) -> None:
        valid = self._run_demo("500", "650", "OF", "-v")
        self.assertIn("No violations.", valid)
        self.assertIn("No changes.", valid)
        interrupted = self._run_demo(
            "350", "350", "OF", "-v", "--max-iterations", "1"
        )
        self.assertIn("No valid suggestions found.", interrupted)

    def test_verbose_formatter_can_color_violations_and_suggestions(
        self,
    ) -> None:
        report = json.loads(self._run_demo("350", "350", "OF"))
        text = format_verbose_report(report, use_color=True)
        self.assertIn("\x1b[31mR03\x1b[0m", text)
        self.assertIn("\x1b[32mSuggestion 1\x1b[0m", text)

    def test_verbose_report_describes_adding_the_oscillo_battant_option(
        self,
    ) -> None:
        text = self._run_demo("900", "650", "OF", "--verbose")
        self.assertIn("L=900, H=650, Ouverture à la française\n", text)
        self.assertIn(
            "Ouverture à la française avec option oscillo-battant", text
        )
        self.assertIn(
            "Ajouter l'option oscillo-battant  (Sans option -> Avec option)",
            text,
        )
        self.assertNotIn("ouverture  OF -> OB1", text)

    def test_json_preserves_legacy_codes_and_rule_ids(self) -> None:
        report = json.loads(self._run_demo("900", "650", "OF"))
        self.assertEqual(report["initial_configuration"]["ouverture"], "OF")
        self.assertEqual(report["initial_violations"][0]["id"], "R06")
        (suggestion,) = report["suggestions"]
        self.assertEqual(suggestion["configuration"]["ouverture"], "OB1")
        self.assertEqual(suggestion["resolved_constraints"], ["R06"])

    @staticmethod
    def _run_demo(*arguments: str) -> str:
        """Run the demo and return its stdout."""
        completed = subprocess.run(
            [sys.executable, "-B", str(DEMO_PATH), *arguments],
            check=True,
            capture_output=True,
            encoding="utf-8",
        )
        return completed.stdout
