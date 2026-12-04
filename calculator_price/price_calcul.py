"""Calcule le prix d'un produit a partir d'une base JSON
(variables, tables, lignes de prix, contraintes).

Utilisation en ligne de commande :
    python3 calculator_price/price_calcul.py exemples/produits/OF1.json L=950 H=1200
    python3 calculator_price/price_calcul.py exemples/produits/OF1.json \
        L=950 H=1200 ouverture=OB1 traverse=TRAVERSE

Utilisation depuis un autre script :
    from price_calcul import load_base, compute_price
    base = load_base("exemples/produits/OF1.json")
    resultat = compute_price(base, {"L": 950, "H": 1200})
    print(resultat["total"])
"""

import json
import operator
import sys
from bisect import bisect_left


class OutOfGrid(Exception):
    """La valeur demandee n'existe pas dans la table."""


# ---------------------------------------------------------------- lecture

def load_base(chemin):
    with open(chemin, encoding="utf-8") as f:
        return json.load(f)


# Seuls comportements geres : sous le minimum -> premiere cote,
# au-dessus du maximum ou case vide -> refus.
HORS_LIMITES_DEFAUT = {
    "sous_min": "premiere_valeur",
    "sur_max": "refuser",
    "valeur_nulle": "refuser",
}


def read_table(table, variables):
    """Lit une table a 1 ou 2 axes.

    Lecture "cote_superieure" : on prend la premiere cote de la table
    superieure ou egale a la valeur saisie (950 -> colonne 1000).
    """
    if table.get("lecture") != "cote_superieure":
        raise ValueError(f"Mode de lecture non gere : {table.get('lecture')}")
    limites = {**HORS_LIMITES_DEFAUT, **table.get("hors_limites", {})}
    for cle, mode in limites.items():
        if HORS_LIMITES_DEFAUT.get(cle) != mode:
            raise ValueError(f"hors_limites.{cle} = {mode} non gere.")

    cellule = table["valeurs"]
    for axe in table["axes"]:
        cotes = table["coordonnees"][axe]
        valeur = variables.get(axe)
        if valeur is None:
            raise OutOfGrid("")  # deja signale comme champ obligatoire
        i = bisect_left(cotes, valeur)
        if i == len(cotes):
            raise OutOfGrid(
                f"{axe} = {valeur} dépasse le maximum de la table "
                f"« {table['id']} » ({cotes[-1]})."
            )
        cellule = cellule[i]

    if cellule is None:
        raise OutOfGrid(
            f"Pas de valeur dans la table « {table['id']} » "
            "pour ces dimensions."
        )
    return cellule


# ------------------------------------------------------------- expressions

COMPARISONS = {
    "egal": operator.eq,
    "inf": operator.lt,
    "inf_egal": operator.le,
    "sup": operator.gt,
    "sup_egal": operator.ge,
}


def resolve_value(expr, ctx):
    """Resout {"var": ...}, {"ref": ...}, {"const": ...}, {"table": ...}
    ou une valeur brute.
    """
    if not isinstance(expr, dict):
        return expr
    if "var" in expr:
        return ctx["variables"].get(expr["var"])
    if "ref" in expr:
        if ctx["lignes"] is None:
            raise ValueError(
                f"Une contrainte ne peut pas dependre d'un prix : {expr}"
            )
        return ctx["lignes"].get(expr["ref"])
    if "const" in expr:
        return expr["const"]
    if "table" in expr:
        return read_table(ctx["tables"][expr["table"]], ctx["variables"])
    raise ValueError(f"Expression inconnue : {expr}")


def evaluate_condition(condition, ctx):
    """Evalue un bloc "si". Une valeur absente rend la comparaison fausse."""
    if len(condition) != 1:
        raise ValueError(
            f"Une condition doit avoir un seul operateur : {condition}"
        )
    (op, args), = condition.items()

    if op == "et":
        return all(evaluate_condition(c, ctx) for c in args)
    if op == "ou":
        return any(evaluate_condition(c, ctx) for c in args)
    if op == "non":
        return not evaluate_condition(args, ctx)
    if op == "ref":
        # Condition nommee, definie dans la section "conditions" de la base.
        if args not in ctx["conditions"]:
            raise ValueError(f"Condition inconnue : {args}")
        return evaluate_condition(ctx["conditions"][args], ctx)

    a, b = (resolve_value(x, ctx) for x in args)
    if op == "contient":
        if a is None:
            return False
        # Liste : appartenance.
        # Choix unique : egalite stricte (pas de sous-chaine).
        return b in a if isinstance(a, list) else a == b
    if op in COMPARISONS:
        if a is None or b is None:
            return False
        return COMPARISONS[op](a, b)
    raise ValueError(f"Operateur inconnu : {op}")


# ------------------------------------------------------------------ saisie

def prepare_variables(base, saisie):
    """Applique les valeurs par defaut et verifie la saisie."""
    definitions = {v["id"]: v for v in base["variables"]}
    erreurs = []

    for cle in saisie:
        if cle not in definitions:
            erreurs.append(f"Variable inconnue : {cle}.")

    variables = {}
    for vid, d in definitions.items():
        valeur = saisie.get(vid, d.get("defaut"))
        if valeur is None:
            if d["type"] == "nombre" or d.get("obligatoire"):
                erreurs.append(f"{d['libelle']} est obligatoire.")
        elif d["type"] == "nombre":
            est_nombre = isinstance(valeur, (int, float))
            if isinstance(valeur, bool) or not est_nombre:
                erreurs.append(f"{d['libelle']} doit être un nombre.")
                valeur = None
        elif d["type"] == "choix":
            ids = [o["id"] for o in d["options"]]
            if d.get("multiple"):
                valeur = valeur if isinstance(valeur, list) else [valeur]
                inconnues = [v for v in valeur if v not in ids]
            else:
                inconnues = [] if valeur in ids else [valeur]
            for v in inconnues:
                erreurs.append(f"{d['libelle']} : option « {v} » inconnue.")
            if inconnues:
                valeur = None
        variables[vid] = valeur
    return variables, erreurs


# ------------------------------------------- etape 1 : verification des regles

def apply_adjustments(base, ctx):
    """Applique les contraintes "imposer" (ajustement d'un choix).

    Un ajustement peut en declencher un autre : on recommence tant que
    ca bouge. Renvoie les messages a afficher au client.
    """
    variables = ctx["variables"]
    messages = []
    for _ in range(10):
        modifie = False
        for contrainte in base.get("contraintes", []):
            for action in contrainte["alors"]:
                if "imposer" not in action and "forcer" not in action:
                    continue
                if not evaluate_condition(contrainte["si"], ctx):
                    continue
                cible = action.get("imposer") or action["forcer"]
                if variables.get(cible["var"]) != cible["valeur"]:
                    variables[cible["var"]] = cible["valeur"]
                    messages.append(contrainte["message"])
                    modifie = True
        if not modifie:
            return messages
    raise RuntimeError(
        "Les contraintes se contredisent (boucle de « imposer »)."
    )


def blocking_errors(base, ctx):
    """Renvoie les messages des contraintes "bloquer" declenchees."""
    erreurs = []
    for contrainte in base.get("contraintes", []):
        for action in contrainte["alors"]:
            if action.get("bloquer"):
                if evaluate_condition(contrainte["si"], ctx):
                    erreurs.append(contrainte["message"])
            elif "imposer" not in action and "forcer" not in action:
                raise ValueError(f"Action inconnue : {action}")
    return erreurs


def check_rules(base, ctx, erreurs_saisie):
    """Etape 1 : ajuste la configuration puis liste les erreurs bloquantes.

    Aucun prix n'est calcule ici : les contraintes ne portent que sur
    les variables saisies. Renvoie (erreurs, messages).
    """
    ctx["lignes"] = None  # interdit aux contraintes de lire un prix
    messages = apply_adjustments(base, ctx)
    erreurs = list(erreurs_saisie) + blocking_errors(base, ctx)
    return erreurs, messages


# ------------------------------------------------- etape 2 : calcul du prix

def compute_line(ligne, ctx, detail, erreurs):
    """Calcule une ligne de prix et l'ajoute a detail."""
    if "si" in ligne and not evaluate_condition(ligne["si"], ctx):
        return
    try:
        valeur = resolve_value(ligne["valeur"], ctx)
    except OutOfGrid as e:
        valeur = None
        if str(e) and str(e) not in erreurs:
            erreurs.append(str(e))
    ctx["lignes"][ligne["id"]] = valeur
    detail.append({
        "id": ligne["id"],
        "libelle": ligne["libelle"],
        "valeur": valeur,
        "compte_dans_total": ligne.get("compte_dans_total", True),
    })


def compute_lines(base, ctx):
    """Etape 2 : prix de base, puis regles de variation du prix.

    - prix de base : lignes sans condition "si" (ex. lecture de la grille) ;
    - variations   : lignes avec condition "si" (forfaits, plus-values).
    Renvoie (lignes detaillees, erreurs de table).
    """
    detail, erreurs = [], []
    ctx["lignes"] = {}
    lignes_prix = base["lignes_prix"]
    prix_de_base = [ligne for ligne in lignes_prix if "si" not in ligne]
    variations = [ligne for ligne in lignes_prix if "si" in ligne]
    for ligne in prix_de_base + variations:
        compute_line(ligne, ctx, detail, erreurs)
    return detail, erreurs


def compute_price(base, saisie):
    """Renvoie un dict : variables, lignes, messages, erreurs, total.

    1. verification des regles (saisie, ajustements, contraintes bloquantes) ;
    2. calcul du prix (prix de base + variations), seulement si 1. est ok.
    Des qu'il y a une erreur bloquante : total vaut 0 et lignes est vide.
    """
    variables, erreurs_saisie = prepare_variables(base, saisie)
    ctx = {
        "variables": variables,
        "tables": {t["id"]: t for t in base["tables"]},
        "conditions": base.get("conditions", {}),
        "lignes": None,
    }

    # Etape 1 : les regles
    erreurs, messages = check_rules(base, ctx, erreurs_saisie)

    # Etape 2 : le prix (filet de securite : une case vide de la grille
    # non couverte par une contrainte reste une erreur)
    lignes, total = [], 0
    if not erreurs:
        lignes, erreurs = compute_lines(base, ctx)
    if erreurs:
        lignes = []
    else:
        somme = sum(
            ligne["valeur"] for ligne in lignes if ligne["compte_dans_total"]
        )
        total = round(somme, base.get("total", {}).get("arrondi", 2))

    return {
        "produit": base["produit"],
        "variables": variables,
        "lignes": lignes,
        "messages": messages,
        "erreurs": erreurs,
        "total": total,
    }


# ------------------------------------------------------- ligne de commande

def parse_arguments(base, arguments):
    types = {v["id"]: v["type"] for v in base["variables"]}
    multiples = {v["id"] for v in base["variables"] if v.get("multiple")}
    saisie = {}
    for arg in arguments:
        cle, _, texte = arg.partition("=")
        if cle in multiples:
            saisie[cle] = [t for t in texte.split(",") if t]
        elif types.get(cle) == "nombre":
            try:
                nombre = float(texte.replace(",", "."))
                saisie[cle] = int(nombre) if nombre.is_integer() else nombre
            except ValueError:
                saisie[cle] = texte
        else:
            saisie[cle] = texte
    return saisie


def print_result(resultat):
    produit = resultat["produit"]
    print(f"{produit['libelle']} ({produit['id']})")
    choix = ", ".join(f"{k}={v}" for k, v in resultat["variables"].items())
    print("Choix :", choix)
    for ligne in resultat["lignes"]:
        if ligne["valeur"] is None:
            continue
        marque = "" if ligne["compte_dans_total"] else "  (hors total)"
        print(f"  {ligne['id']:<9} {ligne['libelle']:<28} "
              f"{ligne['valeur']:>10.2f}{marque}")
    for message in resultat["messages"]:
        print("INFO   :", message)
    for erreur in resultat["erreurs"]:
        print("BLOQUE :", erreur)
    print(f"TOTAL  : {resultat['total']:.2f}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    base = load_base(sys.argv[1])
    print_result(compute_price(base, parse_arguments(base, sys.argv[2:])))
