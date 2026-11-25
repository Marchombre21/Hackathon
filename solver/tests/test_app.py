"""Check Streamlit rendering and callbacks without starting a server."""

import re
import runpy
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from tests.catalogue import load_of1

APP_PATH = Path(__file__).resolve().parents[1] / "app.py"


class StreamlitViewTests(unittest.TestCase):
    """Check opening semantics and how the repair assistant presents them."""

    def setUp(self) -> None:
        self.streamlit = MagicMock()
        self.streamlit.session_state = {
            "max_iterations": 1000,
        }
        self.streamlit.columns.side_effect = lambda count, **_: [
            MagicMock() for _ in range(count)
        ]
        with patch.dict(sys.modules, {"streamlit": self.streamlit}):
            self.app = runpy.run_path(str(APP_PATH))
        self.app["main"]()

    def test_mandatory_option_is_explained_and_can_be_applied(self) -> None:
        self._choose_scenario("Oscillo-battant obligatoire")

        self.streamlit.sidebar.__enter__.assert_called_once_with()
        self.assertEqual(
            self.streamlit.set_page_config.call_args.kwargs[
                "initial_sidebar_state"
            ],
            "expanded",
        )
        self.streamlit.header.assert_any_call("Incompatibilités détectées")
        self.streamlit.header.assert_any_call("Suggestions proposées")
        self.streamlit.markdown.assert_any_call(
            "900 × 650 mm · Ouverture à la française · Sans traverse"
        )

        rule = next(
            rule for rule in load_of1()["contraintes"] if rule["id"] == "R06"
        )
        self.streamlit.error.assert_called_once_with(
            f"**Configuration invalide**\n\n- {rule['message']}"
        )
        self.assertEqual(
            self.streamlit.session_state["violations"][0]["id"], "R06"
        )
        self.streamlit.markdown.assert_any_call(
            "### :green[Ajouter l'option oscillo-battant]"
        )
        self.streamlit.markdown.assert_any_call(
            "**Oscillo-battant**  \nSans option → :green[**Avec option**]"
        )
        original_preview, repair_preview = self._window_previews()
        self.assertNotIn('class="of1-tilt"', original_preview)
        self.assertIn('class="of1-tilt"', repair_preview)

        apply_button = self.streamlit.button.call_args.kwargs
        apply_button["on_click"](*apply_button["args"])
        self._rerun()
        state = self.streamlit.session_state
        self.assertEqual(state["mode"], "Configuration personnalisée")
        self.assertEqual((state["width"], state["height"]), (900, 650))
        self.assertTrue(self.streamlit.session_state["tilt_and_turn"])
        self.assertEqual(state["analyzed_configuration"]["ouverture"], "OB1")
        self.streamlit.selectbox.assert_not_called()
        self.streamlit.checkbox.assert_any_call(
            "Oscillo-battant", key="tilt_and_turn"
        )
        self._assert_assistant_hidden()

    def test_valid_preset_hides_assistant_and_replaces_previous_repairs(
        self,
    ) -> None:
        self.streamlit.markdown.assert_any_call(
            "### :green[Augmenter la largeur]"
        )
        self._choose_scenario("Configuration valide")
        self._assert_assistant_hidden()
        self.streamlit.selectbox.assert_called_once()

        self._choose_scenario("Oscillo-battant obligatoire")
        self.streamlit.header.assert_any_call("Suggestions proposées")
        self.streamlit.markdown.assert_any_call(
            "### :green[Ajouter l'option oscillo-battant]"
        )
        self.assertEqual(self.streamlit.button.call_count, 1)

    def test_main_area_summarizes_configuration_and_groups_suggestions(
        self,
    ) -> None:
        self._switch_mode("Configuration personnalisée")
        self.streamlit.session_state["traverse"] = True
        submit = self.streamlit.form_submit_button.call_args.kwargs["on_click"]
        submit()
        self._rerun()

        self.assertTrue(
            any(
                "Assistant de réparation" in call.args[0]
                for call in self.streamlit.html.call_args_list
            )
        )
        self.streamlit.markdown.assert_any_call(
            "**Configuration analysée** · Fenêtre 1 vantail · 350 × 350 mm · "
            "Ouverture à la française · Avec traverse"
        )
        self.streamlit.columns.assert_any_call(2, gap="medium")
        self.assertEqual(self.streamlit.container.call_count, 2)
        self.streamlit.markdown.assert_any_call(
            "### :green[Augmenter la largeur]"
        )
        self.streamlit.markdown.assert_any_call(
            "### :green[Augmenter la hauteur]"
        )
        self.streamlit.markdown.assert_any_call(
            "**Largeur**  \n350 mm → :green[**370 mm**]"
        )
        previews = self._window_previews()
        configurations = ((350, 350), (370, 350), (350, 370))
        self.assertEqual(len(previews), len(configurations))
        scales = []
        for preview, (width, height) in zip(previews, configurations):
            self.assertIn(f"{width} × {height} mm", preview)
            self.assertIn('class="of1-traverse"', preview)
            (drawing_size,) = re.findall(
                r"width: ([\d.]+)rem; height: ([\d.]+)rem;", preview
            )
            drawn_width, drawn_height = map(float, drawing_size)
            scales.extend((drawn_width / width, drawn_height / height))
        for scale in scales:
            self.assertAlmostEqual(scale, scales[0], places=6)
        self.streamlit.expander.assert_any_call(
            "Statistiques de recherche", expanded=False
        )

    def test_titles_describe_combined_changes_and_metrics_are_secondary(
        self,
    ) -> None:
        self._choose_scenario("Compromis de réparation")

        self.streamlit.markdown.assert_any_call(
            "### :green[Réduire la largeur]"
        )
        self.streamlit.markdown.assert_any_call(
            "### :green[Réduire la hauteur et "
            "ajouter l'option oscillo-battant]"
        )
        self.streamlit.markdown.assert_any_call(
            "**Hauteur**  \n1500 mm → :green[**1450 mm**]"
        )
        captions = [
            call.args[0] for call in self.streamlit.caption.call_args_list
        ]
        self.assertIn("1 élément modifié · 200 mm d’écart total", captions)
        self.assertEqual(
            captions[-1], "2 éléments modifiés · 50 mm d’écart total"
        )

    def test_option_changes_describe_additions_and_removals_explicitly(
        self,
    ) -> None:
        variables = {
            variable["id"]: variable for variable in load_of1()["variables"]
        }
        cases = (
            (
                "traverse",
                None,
                ["TRAVERSE"],
                "Ajouter la traverse intermédiaire",
                "Sans traverse",
                "Avec traverse",
            ),
            (
                "traverse",
                ["TRAVERSE"],
                [],
                "Retirer la traverse intermédiaire",
                "Avec traverse",
                "Sans traverse",
            ),
            (
                "ouverture",
                "OB1",
                "OF",
                "Retirer l'option oscillo-battant",
                "Avec option",
                "Sans option",
            ),
        )
        for variable, current, target, action, before, after in cases:
            with self.subTest(variable=variable, target=target):
                actual_action, _, actual_before, actual_after = self.app[
                    "_describe_change"
                ](
                    {
                        "variable": variable,
                        "current": current,
                        "target": target,
                    },
                    variables,
                )
                self.assertEqual(
                    (actual_action, actual_before, actual_after),
                    (action, before, after),
                )

    def test_optional_checkbox_switches_only_the_internal_option_code(
        self,
    ) -> None:
        self._choose_scenario("Configuration valide")
        self._switch_mode("Configuration personnalisée")
        submit = self.streamlit.form_submit_button.call_args.kwargs["on_click"]

        for selected, code in ((True, "OB1"), (False, "OF")):
            with self.subTest(selected=selected):
                self.streamlit.session_state["tilt_and_turn"] = selected
                submit()
                self.app["main"]()
                result = self.streamlit.session_state["result"]
                (suggestion,) = result["suggestions"]
                self.assertEqual(
                    suggestion["configuration"],
                    {"L": 500, "H": 650, "ouverture": code},
                )
                self.assertEqual(suggestion["changes"], [])

    def test_demo_mode_shows_read_only_preset_and_can_analyze_it(self) -> None:
        state = self.streamlit.session_state
        self.assertEqual(state["mode"], "Scénario de démonstration")
        self.assertEqual(
            self.streamlit.radio.call_args.args[1],
            (
                "Scénario de démonstration",
                "Configuration personnalisée",
            ),
        )
        self.streamlit.caption.assert_any_call(
            "Deux corrections de même ampleur, en largeur ou en hauteur."
        )
        self.streamlit.checkbox.assert_not_called()
        self.assertNotIn("width", state)
        self.assertIn(
            "of1-window", self.streamlit.html.call_args_list[0].args[0]
        )

        state["max_iterations"] = 1
        submit = self.streamlit.form_submit_button.call_args.kwargs["on_click"]
        submit()
        self._rerun()
        self.assertEqual(state["result"]["status"], "iteration_limit")

    def test_switching_modes_restores_the_selected_scenario(self) -> None:
        self._choose_scenario("Réparations successives")
        self._switch_mode("Configuration personnalisée")
        state = self.streamlit.session_state
        self.assertEqual((state["width"], state["height"]), (280, 280))
        self.streamlit.selectbox.assert_not_called()

        # Streamlit discards the selector's widget key when it is hidden.
        del state["scenario"]
        self._switch_mode("Scénario de démonstration")
        self.assertEqual(state["scenario"], "Réparations successives")
        self.streamlit.selectbox.assert_called_once()
        self.streamlit.checkbox.assert_not_called()

    def test_form_key_is_separate_from_saved_configuration(self) -> None:
        state = self.streamlit.session_state
        state["configuration"] = {"L": 900, "H": 650, "ouverture": "OF"}
        self._rerun()
        form_key = self.streamlit.form.call_args.args[0]
        self.assertNotIn(form_key, state)

    def _assert_assistant_hidden(self) -> None:
        """Check that a valid configuration shows its sidebar and status."""
        self.streamlit.caption.assert_any_call(":green[Configuration valide]")
        self.streamlit.header.assert_called_once_with(
            "Configuration du produit"
        )
        self.streamlit.expander.assert_called_once_with("Options de recherche")
        self.streamlit.form_submit_button.assert_called_once()
        self.streamlit.container.assert_not_called()
        self.streamlit.button.assert_not_called()
        self.streamlit.html.assert_called_once()
        self.assertEqual(len(self._window_previews()), 1)

    def _window_previews(self) -> list[str]:
        """Return the schematic HTML in rendering order."""
        return [
            call.args[0]
            for call in self.streamlit.html.call_args_list
            if 'class="of1-diagram"' in call.args[0]
        ]

    def _choose_scenario(self, label: str) -> None:
        """Simulate selecting a preset and rerunning the app."""
        self.streamlit.session_state["scenario"] = label
        self.streamlit.selectbox.call_args.kwargs["on_change"]()
        self._rerun()

    def _switch_mode(self, mode: str) -> None:
        """Simulate a change of the sidebar's mode radio button."""
        self.streamlit.session_state["mode"] = mode
        self.streamlit.radio.call_args.kwargs["on_change"]()
        self._rerun()

    def _rerun(self) -> None:
        """Capture only the widget calls made on the next run."""
        self.streamlit.reset_mock()
        self.app["main"]()
