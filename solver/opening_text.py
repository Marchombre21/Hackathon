"""Use the same opening terminology in the Streamlit and CLI views."""

OPENING_LABELS = {
    "OF": "Ouverture à la française",
    "OB1": "Ouverture à la française avec option oscillo-battant",
}


def tilt_and_turn_change(current: str, target: str) -> tuple[str, str, str]:
    """Return the action and before/after labels for an option change."""
    option_states = {"OF": "Sans option", "OB1": "Avec option"}
    action = "Ajouter" if target == "OB1" else "Retirer"
    return (
        f"{action} l'option oscillo-battant",
        option_states[current],
        option_states[target],
    )
