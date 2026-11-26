"""Prompt envoyé au LLM (collé dans claude.ai pour la démo, envoyé par l'API dans agent.py).

Le LLM reçoit : les consignes, le format du plan (JSON Schema), un exemple, la description des séries de
l'extrait (et, si demandé, l'extrait complet), le texte des pages utiles. Il répond par un plan JSON.
"""

import json

from . import plan

CONSIGNES = """Tu référence des produits industriels (menuiseries, stores, fermetures) pour un configurateur web.
À partir des documents du fabricant (tarif PDF, notes) et de l'extrait d'une grille Excel déjà lu par
un programme, tu produis un PLAN JSON. Un programme l'exécute pour générer les fiches produit
(produit.schema.json) et le catalogue (catalogue.schema.json), puis un humain relit ce dont tu doutes.

Règles impératives :
1. Tu ne recopies JAMAIS une grille de prix. Une table du plan désigne une SÉRIE de l'extrait
   (ex. "cases.prix", "plus_values.traverse") et associe chaque dimension ('l', 'h') à une variable.
   Le programme recopie les nombres lui-même et vérifie chaque case.
2. Les montants écrits en toutes lettres dans le document (forfait, plus-value fixe, pourcentage) vont
   dans une ligne de prix {"const": n} avec sa "source". Le programme vérifie que le nombre figure à la
   page citée.
3. Chaque contrainte et chaque ligne de prix cite sa source : "document" = nom exact d'un document
   listé plus bas, "page" = numéro de page PHYSIQUE du PDF (1 = première page du fichier).
   Pour une valeur venant de l'Excel : "document" = "<fichier>#<feuille>", "page" = 1.
4. Identifiants : ^[A-Za-z0-9_]+$, courts et parlants (largeur, hauteur, ouverture, oscillo_battant…).
   Libellés en français, tels qu'un client les lirait dans un configurateur.
5. Règles métier (le plus important) : transcris chaque règle écrite en toutes lettres.
   - interdiction / impossibilité de fabrication -> contrainte, effet {"bloquer": true} ou {"interdire": …}
   - association obligatoire -> contrainte, effet {"imposer": {"var": …, "valeur": …}}
   - modification de prix -> ligne de prix conditionnelle ("si")
   Conditions : {"inf"|"inf_egal"|"sup"|"sup_egal"|"egal"|"contient": [opérande, opérande]},
   {"et": [...]}, {"ou": [...]}, {"non": …}, {"ref": nom} ; une variable s'écrit {"var": "id"},
   une chaîne seule est une valeur littérale (id d'option). Une condition réutilisée plusieurs fois
   se déclare une fois dans "conditions" et s'utilise avec {"ref": nom}.
   Lignes de prix : appliquées dans l'ordre ; opérateurs "ajouter", "soustraire", "pourcentage"
   (valeur en %, appliquée à "assiette" = id d'une ligne précédente, sinon au total courant),
   "multiplier".
   Lecture des grilles : cote immédiatement supérieure. Une case vide = configuration indisponible.
6. N'invente rien. Si une règle est ambiguë, illisible (graphique, zone colorée), ou incomplète,
   transcris ce que tu peux avec une confiance basse et explique le doute dans "relecture.<élément>.note",
   ou ajoute une question dans "ambiguites".
7. "relecture" : pour CHAQUE élément ('produit', 'total', 'variables.<id>', 'tables.<id>',
   'lignes_prix.<id>', 'contraintes.<id>', 'conditions.<nom>') donne une confiance entre 0 et 1 et une
   note courte (justification, page, doute). Une condition nommée n'a pas de champ source : mets sa
   page dans "relecture.conditions.<nom>.source". Sois honnête : l'humain ne relira en détail que ce qui
   est sous 0,9.
8. Réponds UNIQUEMENT par le JSON du plan, sans texte autour, dans un bloc ```json."""

EXEMPLE = {
    "fournisseur": {"nom": "Nom du fabricant"},
    "categories": [{"id": "fenetres", "libelle": "Fenêtres", "ordre": 1}],
    "produits": [{
        "id": "EXEMPLE_1", "libelle": "Exemple de fenêtre", "categorie": "fenetres", "ordre": 1,
        "extrait": "Tarifs",
        "variables": [
            {"id": "largeur", "libelle": "Largeur", "type": "nombre", "unite": "mm"},
            {"id": "hauteur", "libelle": "Hauteur", "type": "nombre", "unite": "mm"},
            {"id": "options", "libelle": "Options", "type": "choix", "multiple": True, "obligatoire": False,
             "options": [{"id": "traverse", "libelle": "Traverse"}]}],
        "tables": [
            {"id": "prix_base", "serie": "cases.prix", "axes": {"largeur": "l", "hauteur": "h"}},
            {"id": "pv_traverse", "serie": "plus_values.traverse", "axes": {"largeur": "l"}}],
        "lignes_prix": [
            {"id": "base", "libelle": "Prix de base", "valeur": {"table": "prix_base"},
             "source": {"document": "Tarifs.xlsx#Feuil1", "page": 1}},
            {"id": "lp_traverse", "libelle": "Plus-value traverse", "si": {"contient": [{"var": "options"}, "traverse"]},
             "valeur": {"table": "pv_traverse"}, "source": {"document": "Tarifs.xlsx#Feuil1", "page": 1}}],
        "contraintes": [
            {"id": "largeur_mini", "si": {"inf": [{"var": "largeur"}, 300]}, "alors": [{"bloquer": True}],
             "message": "Largeur minimale : 300 mm.", "source": {"document": "tarif.pdf", "page": 12}}],
        "total": {"arrondi": 0},
        "relecture": {
            "contraintes.largeur_mini": {"confiance": 0.95, "note": "Écrit p.12 : « largeur mini 300 »."}},
        "ambiguites": ["La page 12 ne dit pas si la hauteur a aussi un minimum."]}]}


def construire(extraits, sources_excel, documents, pages=None, avec_valeurs=True, notes_ordre=""):
    """extraits {nom: extrait}, documents {nom: [texte par page]}, pages {nom: [n° de page]} ou None."""
    morceaux = [CONSIGNES]
    if notes_ordre:
        morceaux.append("Consignes particulières :\n" + notes_ordre)
    morceaux.append("## Format du plan (JSON Schema)\n```json\n"
                    + json.dumps(plan.schema_plan(), ensure_ascii=False, separators=(",", ":")) + "\n```")
    morceaux.append("## Exemple (fictif) de plan\n```json\n"
                    + json.dumps(EXEMPLE, ensure_ascii=False, indent=1) + "\n```")
    for nom, ex in extraits.items():
        src = sources_excel[nom]["document"]
        morceaux.append(f"## Extrait « {nom} » (document {src}, page 1)\n"
                        "Séries disponibles (dimensions, cotes, cases renseignées) :\n```json\n"
                        + json.dumps(plan.resume_extrait(ex), ensure_ascii=False) + "\n```")
        if avec_valeurs:
            morceaux.append("Valeurs de l'extrait, POUR COMPRENDRE LA GRILLE UNIQUEMENT (zones, sauts de "
                            "prix, cases vides). Ne les recopie pas : désigne la série.\n```json\n"
                            + json.dumps({k: ex[k] for k in ("cases", "plus_values") if k in ex},
                                         ensure_ascii=False, separators=(",", ":")) + "\n```")
    morceaux.append("## Documents disponibles\n" + "\n".join(
        f"- {nom} : {len(t)} page(s)" for nom, t in documents.items()))
    for nom, textes in documents.items():
        choix = (pages or {}).get(nom) or range(1, len(textes) + 1)
        for n in choix:
            if 1 <= n <= len(textes) and textes[n - 1]:
                morceaux.append(f"### [document: {nom} | page {n}]\n{textes[n - 1]}")
    morceaux.append("Si un PDF est joint à la conversation, appuie-toi aussi sur sa mise en page "
                    "(zones grisées, schémas) et cite toujours la page physique du document d'origine.")
    for nom, n in (pages or {}).items():
        morceaux.append(
            f"ATTENTION : le PDF joint ne contient qu'un extrait de {nom} : ses pages 1, 2, 3… "
            f"sont, dans l'ordre, les pages {', '.join(map(str, n))} du document d'origine. "
            f"Dans les sources, écris toujours \"document\": \"{nom}\" et le numéro d'origine "
            f"(ex. {n[-1] if len(n) == 1 else n[1]}), jamais le numéro dans l'extrait joint.")
    return "\n\n".join(morceaux)


def extraire_json(texte):
    """Récupère le JSON d'une réponse (bloc ```json … ``` ou texte brut)."""
    debut = texte.find("```json")
    if debut >= 0:
        fin = texte.find("```", debut + 7)
        texte = texte[debut + 7: fin if fin >= 0 else None]
    return json.loads(texte)
