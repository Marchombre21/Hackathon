#!/usr/bin/env python3
"""Convertit une grille de tarif Excel en JSON "liste plate".

Mise en page attendue (celle de la grille Equilibre Plus 80) :
  - une ligne d'en-tete : "L" puis les largeurs (380, 500, 600...) ;
  - pour chaque hauteur, DEUX lignes : les prix, puis une seconde valeur ;
  - la hauteur est ecrite dans la colonne "L" (a gauche et/ou a droite) ;
  - en bas, des lignes de plus-values dont le libelle commence par "+".

Utilisation :
    pip install openpyxl
    python extraire_tarif.py tarif.xlsx
    python extraire_tarif.py tarif.xlsx sortie.json --feuille "Feuil1" \
        --nom-ligne2 plus_value_ob
"""

import argparse
import json
import re
import sys
import unicodedata
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from openpyxl import load_workbook


def arrondi(x):
    """Arrondit a l'unite, 0,5 vers le haut (354,5 -> 355).

    On n'utilise pas round() : Python arrondit 0,5 vers le nombre pair
    (round(354.5) donne 354), ce qui n'est pas l'arrondi commercial.
    """
    return int(Decimal(str(x)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def nombre(valeur):
    """Renvoie le nombre contenu dans la cellule, arrondi a l'unite,
    sinon None.
    """
    if isinstance(valeur, bool) or valeur is None:
        return None
    if isinstance(valeur, (int, float)):
        return arrondi(valeur)
    if isinstance(valeur, str):
        texte = re.sub(r"[\s €]", "", valeur).replace(",", ".")
        try:
            float(texte)
        except ValueError:
            return None
        return arrondi(texte)
    return None


def texte(valeur):
    """Renvoie le texte d'une cellule (hors nombres), sinon None."""
    if isinstance(valeur, str) and valeur.strip() and nombre(valeur) is None:
        return " ".join(valeur.split())
    return None


def cle_plus_value(libelle):
    """'+value traverse' -> 'traverse' ; '+ value seuil alu' -> 'seuil_alu'."""
    decompose = unicodedata.normalize("NFKD", libelle)
    sans_accent = decompose.encode("ascii", "ignore").decode()
    mots = re.sub(r"[^a-z0-9]+", " ", sans_accent.lower()).split()
    mots = [m for m in mots if m not in ("value", "plus")]
    return "_".join(mots) or "plus_value"


def trouver_entete(lignes):
    """Cherche la ligne contenant 'L' et au moins deux largeurs."""
    for i, ligne in enumerate(lignes):
        a_un_L = any(isinstance(c, str) and c.strip().upper() == "L" for c in ligne)
        largeurs = {j: nombre(c) for j, c in enumerate(ligne) if nombre(c) is not None}
        if a_un_L and len(largeurs) >= 2:
            return i, largeurs
    sys.exit(
        "Erreur : ligne d'en-tete introuvable " "(cellule 'L' suivie des largeurs)."
    )


def extraire(chemin, feuille=None, nom_ligne2="ligne2"):
    # data_only=True : on lit le resultat des formules, pas les formules.
    classeur = load_workbook(chemin, data_only=True)
    ws = classeur[feuille] if feuille else classeur.active
    lignes = [list(row) for row in ws.iter_rows(values_only=True)]

    i_entete, largeurs = trouver_entete(lignes)  # {index colonne: largeur}
    autres_colonnes = [j for j in range(len(lignes[i_entete])) if j not in largeurs]

    cases, plus_values, alertes = [], {}, []
    en_attente = None  # premiere ligne (prix) d'une hauteur
    libelle_pv = None  # libelle de plus-value en cours

    for i in range(i_entete + 1, len(lignes)):
        ligne = lignes[i]
        no = i + 1  # numero de ligne Excel, pour les messages
        valeurs = {
            larg: nombre(ligne[j])
            for j, larg in largeurs.items()
            if j < len(ligne) and nombre(ligne[j]) is not None
        }
        hauteur = next(
            (
                nombre(ligne[j])
                for j in autres_colonnes
                if j < len(ligne) and nombre(ligne[j]) is not None
            ),
            None,
        )
        libelle = next(
            (
                texte(ligne[j])
                for j in autres_colonnes
                if j < len(ligne) and texte(ligne[j])
            ),
            None,
        )

        # Lignes de plus-values (libelle commencant par "+")
        if libelle and libelle.startswith("+"):
            libelle_pv = cle_plus_value(libelle)
        if libelle_pv:
            if valeurs:
                plus_values.setdefault(libelle_pv, {}).update(valeurs)
            continue

        if not valeurs:
            continue  # ligne vide ou ligne "H"

        # Grille : les lignes vont par deux (prix, puis seconde valeur)
        if en_attente is None:
            en_attente = {"no": no, "hauteur": hauteur, "valeurs": valeurs}
            continue

        h = en_attente["hauteur"]
        if h is None:
            h = hauteur
        if h is None:
            sys.exit(
                "Erreur : hauteur introuvable pour les lignes "
                f"{en_attente['no']}-{no}."
            )
        if set(en_attente["valeurs"]) != set(valeurs):
            alertes.append(
                f"H {h} : les deux lignes n'ont pas les memes "
                "colonnes remplies "
                f"(lignes {en_attente['no']}-{no})."
            )
        for larg in sorted(en_attente["valeurs"]):
            case = {"l": larg, "h": h, "prix": en_attente["valeurs"][larg]}
            if larg in valeurs:
                case[nom_ligne2] = valeurs[larg]
            cases.append(case)
        en_attente = None

    if en_attente is not None:
        alertes.append(
            f"Ligne {en_attente['no']} : ligne de prix sans " "seconde ligne, ignoree."
        )

    # Plus-values : une entree par largeur
    liste_pv = []
    for larg in sorted(largeurs.values()):
        entree = {"l": larg}
        entree.update({cle: v[larg] for cle, v in plus_values.items() if larg in v})
        if len(entree) > 1:
            liste_pv.append(entree)

    alertes += controler(cases)
    return {
        "source": Path(chemin).name,
        "feuille": ws.title,
        "cases": cases,
        "plus_values": liste_pv,
    }, alertes


def controler(cases):
    """Controles de coherence : un prix doit augmenter avec la largeur
    et la hauteur.
    """
    alertes = []
    prix = {(c["l"], c["h"]): c["prix"] for c in cases}
    if len(prix) != len(cases):
        alertes.append("Des cases (l, h) apparaissent en double.")
    for axe, nom in ((0, "largeur"), (1, "hauteur")):
        groupes = {}
        for cle, p in prix.items():
            groupes.setdefault(cle[1 - axe], []).append((cle[axe], p))
        for fixe, serie in groupes.items():
            serie.sort()
            for (a, pa), (b, pb) in zip(serie, serie[1:]):
                if pb < pa:
                    autre = "H" if axe == 0 else "L"
                    alertes.append(
                        f"{autre} {fixe} : le prix baisse "
                        f"quand la {nom} "
                        f"passe de {a} a {b} ({pa} -> {pb})."
                    )
    return alertes


def main():
    p = argparse.ArgumentParser(description="Grille de tarif Excel -> JSON")
    p.add_argument("excel", help="fichier .xlsx")
    p.add_argument(
        "sortie", nargs="?", help="fichier JSON (defaut : meme nom en .json)"
    )
    p.add_argument("--feuille", help="nom de la feuille (defaut : feuille active)")
    p.add_argument(
        "--nom-ligne2",
        default="ligne2",
        help="nom du champ pour la seconde valeur de chaque case",
    )
    a = p.parse_args()

    resultat, alertes = extraire(a.excel, a.feuille, a.nom_ligne2)
    sortie = Path(a.sortie) if a.sortie else Path(a.excel).with_suffix(".json")
    contenu = json.dumps(resultat, ensure_ascii=False, indent=2)
    sortie.write_text(contenu, encoding="utf-8")

    cases = resultat["cases"]
    print(
        f"{len(cases)} cases, {len({c['h'] for c in cases})} hauteurs, "
        f"{len({c['l'] for c in cases})} largeurs, "
        f"{len(resultat['plus_values'])} lignes de plus-values -> {sortie}"
    )
    for msg in alertes:
        print("ALERTE :", msg)


if __name__ == "__main__":
    main()
