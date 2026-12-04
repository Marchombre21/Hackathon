"""Demonstrate OF1 configuration repairs in Streamlit."""

import json
from html import escape
from pathlib import Path

import streamlit as st

from configuration_solver.fake_engine import make_validator
from configuration_solver.solver import solve
from opening_text import OPENING_LABELS, tilt_and_turn_change

PRODUCT_PATH = (
    Path(__file__).resolve().parents[1] / "exemples" / "produits" / "OF1.json"
)
DEMO_MODE = "Scénario de démonstration"
CUSTOM_MODE = "Configuration personnalisée"
SCENARIOS = {
    "Solutions équivalentes": (
        350,
        350,
        "Deux corrections de même ampleur, en largeur ou en hauteur.",
    ),
    "Réparations successives": (
        280,
        280,
        "Plusieurs incompatibilités demandent des corrections successives.",
    ),
    "Oscillo-battant obligatoire": (
        900,
        650,
        "Ces dimensions rendent l’option oscillo-battant obligatoire.",
    ),
    "Compromis de réparation": (
        1200,
        1500,
        "Comparez moins de changements à un écart de dimensions plus faible.",
    ),
    "Configuration valide": (
        500,
        650,
        "La configuration respecte déjà toutes les contraintes.",
    ),
    "Dimensions hors grille": (
        1500,
        2400,
        "Les deux dimensions dépassent les limites de la grille.",
    ),
}


def main() -> None:
    """Show the form and analyze submitted or applied configurations."""
    st.set_page_config(
        page_title="Assistant de réparation OF1",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    product = json.loads(PRODUCT_PATH.read_text(encoding="utf-8"))
    variables = {variable["id"]: variable for variable in product["variables"]}
    if "analyzed_configuration" not in st.session_state:
        st.session_state["mode"] = DEMO_MODE
        st.session_state["selected_scenario"] = next(iter(SCENARIOS))
        _load_scenario()

    with st.sidebar:
        st.header("Configuration du produit")
        st.markdown(f"**{product['produit']['libelle']}**")
        st.radio(
            "Mode de configuration",
            (DEMO_MODE, CUSTOM_MODE),
            index=None,
            key="mode",
            on_change=_switch_mode,
        )
        configuration = st.session_state["analyzed_configuration"]
        demo_mode = st.session_state["mode"] == DEMO_MODE
        if demo_mode:
            _show_scenario(configuration)
        sidebar_preview = st.empty()
        with st.form("configuration_form"):
            if not demo_mode:
                width, height = st.columns(2)
                width.number_input("Largeur (mm)", step=1, key="width")
                height.number_input("Hauteur (mm)", step=1, key="height")
                st.caption(f"{OPENING_LABELS['OF']} de série")
                st.checkbox("Oscillo-battant", key="tilt_and_turn")
                st.checkbox("Traverse intermédiaire", key="traverse")
            with st.expander("Options de recherche"):
                st.number_input(
                    "Budget d’évaluations",
                    min_value=1,
                    value=1000,
                    step=1,
                    key="max_iterations",
                )
            st.form_submit_button(
                "Analyser la configuration",
                type="primary",
                on_click=_submit_form,
            )

    if st.session_state.pop("needs_analysis", False):
        validate = make_validator(product)
        st.session_state["violations"] = validate(configuration)
        st.session_state["result"] = solve(
            configuration,
            product,
            validate,
            max_iterations=st.session_state["max_iterations"],
        )

    violations = st.session_state["violations"]
    result = st.session_state["result"]
    displayed_configurations = [configuration]
    if violations:
        displayed_configurations.extend(
            suggestion["configuration"] for suggestion in result["suggestions"]
        )
    scale = _preview_scale(displayed_configurations)
    with sidebar_preview:
        _show_window(configuration, scale)

    if not violations:
        st.caption(":green[Configuration valide]")
        return

    _show_assistant_header(product["produit"]["libelle"], configuration)
    _show_results(violations, result, variables, scale)


def _show_scenario(configuration: dict) -> None:
    """Display the selected preset and its read-only values."""
    st.selectbox(
        "Scénario",
        list(SCENARIOS),
        index=None,
        key="scenario",
        on_change=_load_scenario,
    )
    _, _, description = SCENARIOS[st.session_state["selected_scenario"]]
    st.caption(description)
    st.markdown(_configuration_details(configuration))


def _form_configuration() -> dict:
    """Read the current form values in the solver's format."""
    configuration = {
        "L": st.session_state["width"],
        "H": st.session_state["height"],
        "ouverture": "OB1" if st.session_state["tilt_and_turn"] else "OF",
    }
    if st.session_state["traverse"]:
        configuration["traverse"] = ["TRAVERSE"]
    return configuration


def _set_configuration(configuration: dict) -> None:
    """Save the configuration independently of which widgets are visible."""
    st.session_state["analyzed_configuration"] = configuration.copy()
    st.session_state["needs_analysis"] = True


def _populate_form() -> None:
    """Set the editable widgets before Streamlit renders them."""
    configuration = st.session_state["analyzed_configuration"]
    st.session_state["width"] = configuration["L"]
    st.session_state["height"] = configuration["H"]
    st.session_state["tilt_and_turn"] = configuration["ouverture"] == "OB1"
    st.session_state["traverse"] = "TRAVERSE" in configuration.get(
        "traverse", []
    )


def _load_scenario() -> None:
    """Load and analyze the selected preset."""
    label = (
        st.session_state.get("scenario")
        or st.session_state["selected_scenario"]
    )
    st.session_state["scenario"] = label
    st.session_state["selected_scenario"] = label
    width, height, _ = SCENARIOS[label]
    _set_configuration({"L": width, "H": height, "ouverture": "OF"})


def _switch_mode() -> None:
    """Load the preset or seed the editable fields from the current values."""
    if st.session_state["mode"] == DEMO_MODE:
        _load_scenario()
    else:
        _populate_form()


def _submit_form() -> None:
    """Request analysis using the preset or the newly submitted edits."""
    if st.session_state["mode"] == CUSTOM_MODE:
        _set_configuration(_form_configuration())
    else:
        st.session_state["needs_analysis"] = True


def _apply_suggestion(configuration: dict) -> None:
    """Apply the selected repair and show its editable configuration."""
    st.session_state["mode"] = CUSTOM_MODE
    _set_configuration(configuration)
    _populate_form()


def _preview_scale(configurations: list[dict]) -> float:
    """Fit all displayed windows to the same drawing area in rem per mm."""
    widest = max(
        1, max(configuration["L"] for configuration in configurations)
    )
    tallest = max(
        1, max(configuration["H"] for configuration in configurations)
    )
    return min(9 / widest, 6.2 / tallest)


def _show_window(configuration: dict, scale: float) -> None:
    """Draw a window at the shared scale with its configured options."""
    width = max(1, configuration["L"]) * scale
    height = max(1, configuration["H"]) * scale
    label = escape(_configuration_details(configuration), quote=True)
    traverse = (
        '<span class="of1-traverse"></span>'
        if configuration.get("traverse")
        else ""
    )
    tilt = (
        '<span class="of1-tilt"></span>'
        if configuration["ouverture"] == "OB1"
        else ""
    )
    st.html(f"""
        <style>
          .of1-diagram {{
            display: grid; place-items: center; min-height: 8.5rem;
            border-radius: 0.6rem; background: #edf6fa;
          }}
          .of1-window {{
            position: relative; box-sizing: border-box;
            border: 0.24rem solid #254d61; outline: 1px solid #254d61;
            outline-offset: 3px; background: #d4ebf5;
          }}
          .of1-handle {{
            position: absolute; right: 8%; top: 50%;
            width: min(0.25rem, 15%); height: min(1rem, 40%);
            transform: translateY(-50%); background: #254d61;
          }}
          .of1-tilt {{
            position: absolute; inset: 12% 16% 10%;
            border: 0.12rem dashed #2a6179; border-bottom: 0;
            transform: perspective(4rem) rotateX(-25deg);
            transform-origin: bottom;
          }}
          .of1-traverse {{
            position: absolute; inset: 32% 0 auto;
            border-top: 0.28rem solid #254d61;
          }}
        </style>
        <div class="of1-diagram" role="img" aria-label="{label}">
          <div class="of1-window"
               style="width: {width:.4f}rem; height: {height:.4f}rem;">
            {tilt}{traverse}<span class="of1-handle"></span>
          </div>
        </div>
    """)


def _show_assistant_header(product_name: str, configuration: dict) -> None:
    """Introduce the assistant and summarize the current configuration."""
    st.html("""
        <header style="background:#142e51;color:#fff;border-radius:.75rem;
                       padding:1.5rem 1.75rem;">
          <h1 style="color:inherit;margin:0;padding:0;font-size:2rem;">
            Assistant de réparation
          </h1>
          <p style="color:#e2ebf6;margin:.5rem 0 0;font-size:1rem;">
            Repérez les incompatibilités et choisissez les modifications
            qui vous conviennent.
          </p>
        </header>
    """)
    details = _configuration_details(configuration)
    st.markdown(f"**Configuration analysée** · {product_name} · {details}")


def _configuration_details(configuration: dict) -> str:
    """Format the dimensions and options for a read-only summary."""
    details = (
        f"{configuration['L']} × {configuration['H']} mm",
        OPENING_LABELS[configuration["ouverture"]],
        "Avec traverse" if configuration.get("traverse") else "Sans traverse",
    )
    return " · ".join(details)


def _show_results(
    violations: list[dict], result: dict, variables: dict, scale: float
) -> None:
    """Display incompatibilities, suggested repairs, and search statistics."""
    st.header("Incompatibilités détectées")
    messages = "\n".join(
        f"- {violation['message']}" for violation in violations
    )
    st.error(f"**Configuration invalide**\n\n{messages}")

    interrupted = result["status"] == "iteration_limit"
    if interrupted:
        st.warning("Recherche interrompue. Les résultats sont provisoires.")

    st.header("Suggestions proposées")
    st.caption(
        "Vous pouvez privilégier moins de changements ou conserver des "
        "dimensions plus proches."
    )
    suggestions = result["suggestions"]
    if not suggestions:
        st.info("Aucune suggestion valide trouvée.")
    for start in range(0, len(suggestions), 2):
        row = suggestions[start : start + 2]
        columns = st.columns(len(row), gap="medium")
        for index, (column, suggestion) in enumerate(
            zip(columns, row), start=start + 1
        ):
            with column:
                _show_suggestion(index, suggestion, variables, scale)

    with st.expander("Statistiques de recherche", expanded=False):
        status = "Interrompue (budget atteint)" if interrupted else "Épuisée"
        st.text(f"Statut                   {status}")
        st.text(f"Configurations évaluées  {result['evaluated_count']}")
        st.text(f"Candidats générés        {result['generated_count']}")
        st.text(f"Doublons                 {result['duplicate_count']}")
        st.text(f"Temps d’exécution        {result['elapsed_ms']:.2f} ms")


def _show_suggestion(
    index: int, suggestion: dict, variables: dict, scale: float
) -> None:
    """Explain one repair and offer to apply it to the form."""
    configuration = suggestion["configuration"]
    changes = [
        _describe_change(change, variables) for change in suggestion["changes"]
    ]
    title = _suggestion_title([action for action, _, _, _ in changes])
    with st.container(border=True):
        dimensions = f"{configuration['L']} × {configuration['H']} mm"
        opening = OPENING_LABELS[configuration["ouverture"]]
        st.markdown(f"### :green[{title}]")
        st.caption(f"{dimensions} · {opening}")
        _show_window(configuration, scale)
        for _, label, current, target in changes:
            st.markdown(f"**{label}**  \n{current} → :green[**{target}**]")
        st.button(
            "Appliquer cette suggestion",
            key=f"apply_{index}",
            on_click=_apply_suggestion,
            args=(configuration,),
            disabled=not changes,
        )
        count = suggestion["modified_variables"]
        variation = suggestion["numerical_variation_mm"]
        elements = "élément modifié" if count <= 1 else "éléments modifiés"
        st.caption(f"{count} {elements} · {variation} mm d’écart total")


def _suggestion_title(actions: list[str]) -> str:
    """Turn the actual repair actions into a short title."""
    if not actions:
        return "Aucune modification nécessaire"
    if len(actions) == 1:
        return actions[0]
    clauses = [actions[0], *(action.lower() for action in actions[1:])]
    return f"{', '.join(clauses[:-1])} et {clauses[-1]}"


def _describe_change(
    change: dict, variables: dict
) -> tuple[str, str, str, str]:
    """Return the action, label, original value, and proposed value."""
    variable = change["variable"]
    current = change["current"]
    target = change["target"]
    if variable == "ouverture":
        action, before, after = tilt_and_turn_change(current, target)
        return action, "Oscillo-battant", before, after
    if variable == "traverse":
        label = "Traverse intermédiaire"
        verb = "Ajouter" if target else "Retirer"
        before = "Avec traverse" if current else "Sans traverse"
        after = "Avec traverse" if target else "Sans traverse"
        return f"{verb} la traverse intermédiaire", label, before, after

    definition = variables[variable]
    label = definition["libelle"]
    if definition["type"] == "nombre":
        unit = definition["unite"]
        label = label.removesuffix(f" ({unit})")
        verb = "Réduire" if target < current else "Augmenter"
        return (
            f"{verb} la {label.lower()}",
            label,
            f"{current} {unit}",
            f"{target} {unit}",
        )
    return (
        f"Modifier {label.lower()}",
        label,
        _value_text(current),
        _value_text(target),
    )


def _value_text(value: object) -> str:
    """Format a value from the solver's change list."""
    if isinstance(value, list):
        return ", ".join(map(str, value)) or "Aucune sélection"
    if value is None:
        return "Aucune sélection"
    return str(value)


if __name__ == "__main__":
    main()
