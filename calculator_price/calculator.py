"""Calcul du prix d'un produit pour un client,
a partir de exemples/produits/OF1.json.

Mode interactif (pose les questions) :
    python3 calculator_price/calculator.py

Mode direct (arguments) :
    python3 calculator_price/calculator.py L=1000 H=1200 traverse=TRAVERSE
"""

import sys
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from price_calcul import load_base, compute_price, parse_arguments

BASE = Path(__file__).resolve().parents[1] / "exemples" / "produits" / "OF1.json"


def euros(x):
    """Arrondi commercial a l'euro.

    0,5 est arrondi vers le haut, contrairement a round().
    """
    return int(Decimal(str(x)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def ask_number(variable):
    while True:
        texte = input(f"{variable['libelle']} : ").strip().replace(",", ".")
        try:
            nombre = float(texte)
        except ValueError:
            print("  -> Merci de saisir un nombre.")
            continue
        return int(nombre) if nombre.is_integer() else nombre


def ask_choice(variable):
    options = variable["options"]
    obligatoire = variable.get("obligatoire", False)
    defaut = variable.get("defaut")

    print(f"{variable['libelle']} :")
    if not obligatoire:
        print("  0. Aucun(e)")
    for i, option in enumerate(options, 1):
        marque = " (par défaut)" if option["id"] == defaut else ""
        print(f"  {i}. {option['libelle']}{marque}")

    while True:
        texte = input("  Votre choix : ").strip()
        if texte == "":
            if defaut is not None or not obligatoire:
                return defaut
        elif texte.isdigit():
            n = int(texte)
            if n == 0 and not obligatoire:
                return None
            if 1 <= n <= len(options):
                return options[n - 1]["id"]
        print("  -> Choix invalide.")


def collect_input(base):
    saisie = {}
    for variable in base["variables"]:
        if variable["type"] == "nombre":
            valeur = ask_number(variable)
        else:
            valeur = ask_choice(variable)
            if valeur is not None and variable.get("multiple"):
                valeur = [valeur]
        if valeur is not None:
            saisie[variable["id"]] = valeur
    return saisie


def option_label(base, vid, valeur):
    if isinstance(valeur, list):
        return ", ".join(option_label(base, vid, v) for v in valeur)
    for variable in base["variables"]:
        if variable["id"] == vid and variable["type"] == "choix":
            for option in variable["options"]:
                if option["id"] == valeur:
                    return option["libelle"]
    return valeur


def display_for_client(base, r):
    print()
    print("=" * 72)
    print(f"  {r['produit']['libelle']}")
    print("=" * 72)
    for variable in base["variables"]:
        valeur = r["variables"].get(variable["id"])
        if valeur is None:
            continue
        libelle = option_label(base, variable["id"], valeur)
        print(f"  {variable['libelle']:<20} {libelle}")

    if r["messages"]:
        print()
        for message in r["messages"]:
            print(f"  ⚠ {message}")
            print("    (votre choix a été ajusté automatiquement)")

    if r["erreurs"]:
        print()
        print("  Impossible de calculer un prix pour cette configuration :")
        for erreur in r["erreurs"]:
            print(f"  ✗ {erreur}")
        print("-" * 72)
        print(f"  {'PRIX TOTAL':<57} {euros(r['total']):>10} €")
        print("=" * 72)
        return False

    # Chaque ligne est arrondie a l'euro, et le total affiche est la somme
    # des lignes arrondies : le client retombe toujours sur le meme compte.
    print("-" * 72)
    total = 0
    for ligne in r["lignes"]:
        if ligne["compte_dans_total"] and ligne["valeur"] is not None:
            montant = euros(ligne["valeur"])
            total += montant
            print(f"  {ligne['libelle']:<57} {montant:>10} €")
    print("-" * 72)
    print(f"  {'PRIX TOTAL':<57} {total:>10} €")
    print("=" * 72)
    return True


def main():
    base = load_base(BASE)
    if len(sys.argv) > 1:
        saisie = parse_arguments(base, sys.argv[1:])
    else:
        print(f"Configuration : {base['produit']['libelle']}\n")
        saisie = collect_input(base)
    ok = display_for_client(base, compute_price(base, saisie))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nAbandon.")
        sys.exit(1)
