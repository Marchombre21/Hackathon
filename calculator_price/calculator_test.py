"""Tests du calcul de prix.

    python3 calculator_price/calculator_test.py

Les prix attendus sont lus a la main dans la grille de exemples/produits/OF1.json
(lecture "cote superieure" : 950 -> colonne 1000).
"""

from pathlib import Path

from price_calcul import load_base, compute_price

BASE = load_base(
    Path(__file__).resolve().parents[1] / "exemples" / "produits" / "OF1.json"
)

# (description, saisie, attendu)
# attendu : "total"     -> prix total attendu (0 si bloque)
#           "erreur"    -> morceau du message d'erreur attendu
#           "ouverture" -> ouverture finale attendue
#           "message"   -> True si une contrainte doit avoir force un choix
TESTS = [
    # --- Prix simples lus dans la grille
    ("Cote exacte 1000 x 1250",
     {"L": 1000, "H": 1250}, {"total": 542.65, "ouverture": "OF"}),
    ("Arrondi a la cote superieure 950 x 1200 -> 1000 x 1250",
     {"L": 950, "H": 1200}, {"total": 542.65}),
    ("Valeur decimale 950.5 x 1200",
     {"L": 950.5, "H": 1200}, {"total": 542.65}),
    ("Plus petite case 380 x 550 : 355.14 + forfait 140",
     {"L": 380, "H": 550}, {"total": 495.14}),
    ("Sans contrainte 1000 x 1000 (L pas > 1000, pas d'OB force)",
     {"L": 1000, "H": 1000},
     {"total": 504.74, "ouverture": "OF", "message": False}),
    ("OB1 choisi hors zone : 426.81 + plus-value OB 94",
     {"L": 600, "H": 1000, "ouverture": "OB1"},
     {"total": 520.81, "ouverture": "OB1", "message": False}),

    # --- Plus-value traverse
    ("Traverse 1000 x 1200 : 542.65 + 105.43",
     {"L": 1000, "H": 1200, "traverse": ["TRAVERSE"]}, {"total": 648.08}),
    ("Traverse + OB force 1200 x 1000 : 804.98 + 112.31",
     {"L": 1200, "H": 1000, "traverse": ["TRAVERSE"]},
     {"total": 917.29, "ouverture": "OB1"}),

    # --- Forfait petites dimensions (+140)
    ("Petite largeur 350 x 1000 : 408.16 + 140",
     {"L": 350, "H": 1000}, {"total": 548.16}),
    ("Petites L et H 500 x 500 : 363.75 + 140",
     {"L": 500, "H": 500}, {"total": 503.75}),
    ("Limite basse acceptee 305 x 370 : 355.14 + 140",
     {"L": 305, "H": 370}, {"total": 495.14}),
    ("Forfait limite L = 380 x 1000 : 408.16 + 140",
     {"L": 380, "H": 1000}, {"total": 548.16}),
    ("Pas de forfait L = 381 x 1000 : 416.78",
     {"L": 381, "H": 1000}, {"total": 416.78}),
    ("Forfait limite 600 x H = 550 : 373.76 + 140",
     {"L": 600, "H": 550}, {"total": 513.76}),
    ("Pas de forfait 600 x H = 551 : 384.05",
     {"L": 600, "H": 551}, {"total": 384.05}),

    # --- Contraintes qui forcent l'oscillo-battant
    ("R06 : 900 x 600 -> OB1 force",
     {"L": 900, "H": 600},
     {"total": 582.40, "ouverture": "OB1", "message": True}),
    ("R06 limite : 800 x 600 -> pas force",
     {"L": 800, "H": 600},
     {"total": 414.09, "ouverture": "OF", "message": False}),
    ("R07 : 1000 x 700 -> OB1 force",
     {"L": 1000, "H": 700},
     {"total": 615.87, "ouverture": "OB1", "message": True}),
    ("R08 : 1400 x 1450 -> OB1 force",
     {"L": 1400, "H": 1450},
     {"total": 1086.14, "ouverture": "OB1", "message": True}),

    # --- Contraintes bloquantes
    ("R01 : largeur 300 < 305",
     {"L": 300, "H": 1000}, {"total": 0, "erreur": "largeur ne peut pas"}),
    ("R02 : hauteur 300 < 305",
     {"L": 1000, "H": 300}, {"total": 0, "erreur": "hauteur ne peut pas"}),
    ("R03 : 360 x 360, aucun cote >= 370",
     {"L": 360, "H": 360}, {"total": 0, "erreur": "370 mm"}),

    # --- Hors grille
    ("Largeur 1500 > max 1400",
     {"L": 1500, "H": 1000}, {"total": 0, "erreur": "hors grille"}),
    ("Hauteur 2400 > max 2350",
     {"L": 1000, "H": 2400}, {"total": 0, "erreur": "hors grille"}),
    ("Case vide de la grille 1100 x 1550",
     {"L": 1100, "H": 1550},
     {"total": 0, "erreur": "largeur maximale est de 1 000"}),
    ("Case vide de la grille 1000 x 500",
     {"L": 1000, "H": 500},
     {"total": 0, "erreur": "largeur maximale est de 700"}),

    # --- Saisies invalides
    ("Hauteur manquante",
     {"L": 1000}, {"total": 0, "erreur": "obligatoire"}),
    ("Ouverture inconnue",
     {"L": 1000, "H": 1200, "ouverture": "XX"},
     {"total": 0, "erreur": "inconnue"}),
    ("Variable inconnue",
     {"L": 1000, "H": 1200, "couleur": "rouge"},
     {"total": 0, "erreur": "Variable inconnue"}),
]


def tests_from_base():
    """Convertit la section "tests" de OF1.json au format de TESTS."""
    tests = []
    for t in BASE.get("tests", []):
        if t["attendu"] == "refus":
            expected = {"total": 0, "erreur": ""}
        else:
            expected = {"total": t["attendu"]}
        expected.update(t.get("attendu_valeurs", {}))
        tests.append((f"[OF1.json] {t['nom']}", t["entree"], expected))
    return tests


def check(result, expected):
    """Renvoie la liste des problemes (vide si le test passe)."""
    problems = []
    if result["total"] != expected["total"]:
        problems.append(f"total attendu {expected['total']}, "
                        f"obtenu {result['total']}")
    if result["erreurs"] and result["lignes"]:
        problems.append("des montants sortent malgre le blocage : "
                        f"{result['lignes']}")
    if "erreur" in expected:
        if not any(expected["erreur"] in e for e in result["erreurs"]):
            problems.append(f"erreur contenant « {expected['erreur']} » "
                            f"attendue, obtenu {result['erreurs']}")
    elif result["erreurs"]:
        problems.append(f"erreur inattendue : {result['erreurs']}")
    ouverture = result["variables"]["ouverture"]
    if "ouverture" in expected and ouverture != expected["ouverture"]:
        problems.append(f"ouverture attendue {expected['ouverture']}, "
                        f"obtenu {ouverture}")
    a_message = bool(result["messages"])
    if "message" in expected and a_message != expected["message"]:
        problems.append("message de contrainte attendu : "
                        f"{expected['message']}, obtenu {result['messages']}")
    return problems


def main():
    passed = 0
    all_tests = TESTS + tests_from_base()
    for i, (description, saisie, expected) in enumerate(all_tests, 1):
        result = compute_price(BASE, saisie)
        problems = check(result, expected)

        status = "OK  " if not problems else "FAIL"
        print(f"[{status}] {i:2}. {description}")
        print(f"         saisie   : {saisie}")
        if result["total"] is not None:
            ouverture = result["variables"]["ouverture"]
            print(f"         prix     : {result['total']:.2f} €  "
                  f"(ouverture {ouverture})")
        for message in result["messages"]:
            print(f"         info     : {message}")
        for erreur in result["erreurs"]:
            print(f"         bloque   : {erreur}")
        for problem in problems:
            print(f"         >>> {problem}")
        print()
        passed += not problems

    print("=" * 60)
    print(f"{passed}/{len(all_tests)} tests reussis")
    return passed == len(all_tests)


if __name__ == "__main__":
    raise SystemExit(0 if main() else 1)
