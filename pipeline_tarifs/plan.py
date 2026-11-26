"""Plan : ce que le LLM décide (structure, libellés, règles), sans jamais recopier une grille.

Le LLM écrit un plan JSON. Le programme l'exécute :
  - les tables sont remplies par programme à partir des SÉRIES de l'extrait (sortie du script Excel) ;
  - les variables, conditions, lignes de prix et contraintes sont reprises du plan (format produit.schema.json) ;
  - chaque élément reçoit une confiance et une note, utilisées pour la relecture humaine.

Séries d'un extrait (script_extractor_values.py) :
    "cases.<champ>"        2 dimensions (l, h)   ex. cases.prix, cases.ligne2
    "plus_values.<champ>"  1 dimension  (l)      ex. plus_values.traverse
Une table du plan désigne une série et associe chaque dimension à une variable :
    {"id": "prix_base", "serie": "cases.prix", "axes": {"largeur": "l", "hauteur": "h"}}

Format complet du plan : voir `schema_plan()` (sert aussi d'outil pour l'API).
"""

import json
import re
from copy import deepcopy

from . import structure, validation

DIMENSIONS = ("l", "h")
HORS_LIMITES_DEFAUT = {"sous_min": "premiere_valeur", "sur_max": "refuser", "valeur_nulle": "refuser"}
CONFIANCE_DEFAUT = 0.5
SCHEMA_VERSION = "1.0"


class ErreurPlan(Exception):
    def __init__(self, erreurs):
        super().__init__("; ".join(erreurs))
        self.erreurs = erreurs


# --- format du plan ------------------------------------------------------------------
def schema_plan():
    """JSON Schema du plan. Réutilise les définitions de produit.schema.json."""
    p = deepcopy(validation.charger_schema("produit"))
    d = p["$defs"]
    ident = {"$ref": "#/$defs/identifiant"}
    d["table_plan"] = {
        "type": "object", "required": ["id", "serie", "axes"], "additionalProperties": False,
        "properties": {
            "id": ident,
            "serie": {"type": "string", "pattern": r"^(cases|plus_values)\.[A-Za-z0-9_]+$",
                      "description": "Série de l'extrait à recopier (jamais de valeurs dans le plan)."},
            "axes": {"type": "object", "minProperties": 1, "maxProperties": 2,
                     "propertyNames": {"pattern": "^[A-Za-z0-9_]+$"},
                     "additionalProperties": {"enum": list(DIMENSIONS)},
                     "description": "variable -> dimension de l'extrait ('l' ou 'h'), dans l'ordre des axes."},
            "hors_limites": p["$defs"]["table"]["properties"]["hors_limites"],
        },
    }
    d["relecture"] = {
        "type": "object", "required": ["confiance"], "additionalProperties": False,
        "properties": {"confiance": {"type": "number", "minimum": 0, "maximum": 1},
                       "note": {"type": "string", "description": "Justification ou doute, pour le relecteur."},
                       "source": {"$ref": "#/$defs/source",
                                  "description": "Page justifiant l'élément s'il n'a pas de champ source (conditions)."}},
    }
    d["produit_plan"] = {
        "type": "object", "additionalProperties": False,
        "required": ["id", "libelle", "categorie", "extrait", "variables", "tables", "lignes_prix"],
        "properties": {
            "id": ident,
            "libelle": {"type": "string", "minLength": 1},
            "attributs": {"type": "object"},
            "categorie": ident,
            "ordre": {"type": "integer"},
            "extrait": {"type": "string", "description": "Nom de l'extrait (fichier Excel) utilisé."},
            "variables": p["properties"]["variables"],
            "tables": {"type": "array", "items": {"$ref": "#/$defs/table_plan"}},
            "conditions": p["properties"]["conditions"],
            "lignes_prix": p["properties"]["lignes_prix"],
            "contraintes": p["properties"]["contraintes"],
            "total": p["properties"]["total"],
            "relecture": {"type": "object", "additionalProperties": {"$ref": "#/$defs/relecture"},
                          "description": "Élément ('variables.<id>', 'tables.<id>', 'lignes_prix.<id>', "
                                         "'contraintes.<id>', 'conditions.<nom>', 'produit', 'total') -> confiance + note."},
            "ambiguites": {"type": "array", "items": {"type": "string"},
                           "description": "Questions ouvertes, informations manquantes."},
        },
    }
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Plan de référencement",
        "type": "object", "additionalProperties": False, "required": ["categories", "produits"],
        "properties": {
            "fournisseur": {"type": "object", "additionalProperties": False,
                            "properties": {"nom": {"type": "string", "minLength": 1}}},
            "categories": {"type": "array", "minItems": 1, "items": {
                "type": "object", "required": ["id", "libelle"], "additionalProperties": False,
                "properties": {"id": ident, "libelle": {"type": "string", "minLength": 1},
                               "ordre": {"type": "integer"}}}},
            "produits": {"type": "array", "minItems": 1, "items": {"$ref": "#/$defs/produit_plan"}},
        },
        "$defs": d,
    }


# --- séries de l'extrait --------------------------------------------------------------
def series(extrait):
    """{nom de série: {"dimensions": [...], "points": {(dims...): valeur}}}."""
    out = {}
    for liste in ("cases", "plus_values"):
        for e in extrait.get(liste, []):
            dims = tuple(d for d in DIMENSIONS if d in e)
            for k, v in e.items():
                if k in DIMENSIONS:
                    continue
                s = out.setdefault(f"{liste}.{k}", {"dimensions": list(dims), "points": {}})
                s["points"][tuple(e[d] for d in dims)] = v
    return out


def resume_extrait(extrait):
    """Description des séries (dimensions, cotes), pour le prompt."""
    out = {}
    for nom, s in series(extrait).items():
        cotes = {d: sorted({p[i] for p in s["points"]}) for i, d in enumerate(s["dimensions"])}
        n = 1
        for c in cotes.values():
            n *= len(c)
        out[nom] = {"dimensions": s["dimensions"], "cotes": cotes, "cases_renseignees": len(s["points"]),
                    "cases_vides": n - len(s["points"])}
    return out


def construire_table(t, extrait, source):
    """Table conforme au schéma produit, valeurs RECOPIÉES de la série. Lève KeyError/ValueError."""
    s = series(extrait)[t["serie"]]
    axes = list(t["axes"])
    dims = [t["axes"][a] for a in axes]
    if sorted(dims) != sorted(s["dimensions"]):
        raise ValueError(f"la série {t['serie']} a pour dimensions {s['dimensions']}, le plan donne {dims}")
    pos = [s["dimensions"].index(d) for d in dims]
    cotes = [sorted({p[i] for p in s["points"]}) for i in pos]

    def valeur(*coord):
        cle = [None] * len(coord)
        for c, i in zip(coord, pos):
            cle[i] = c
        return s["points"].get(tuple(cle))

    if len(axes) == 1:
        valeurs = [valeur(a) for a in cotes[0]]
    else:
        valeurs = [[valeur(a, b) for b in cotes[1]] for a in cotes[0]]
    return {"id": t["id"], "axes": axes, "lecture": "cote_superieure",
            "hors_limites": dict(t.get("hors_limites", HORS_LIMITES_DEFAUT)),
            "coordonnees": {a: c for a, c in zip(axes, cotes)}, "valeurs": valeurs, "source": dict(source)}


def rejouer(produit, liens, extraits):
    """Chaque case de chaque table liée à une série doit être identique à la série (aucun calcul)."""
    erreurs = []
    tables = {t["id"]: t for t in produit["tables"]}
    for tid, lien in liens.items():
        if tid not in tables:
            erreurs.append(f"rejeu : table '{tid}' absente du produit")
            continue
        ex = extraits.get(lien["extrait"])
        if ex is None:
            erreurs.append(f"rejeu : extrait '{lien['extrait']}' introuvable")
            continue
        attendu = construire_table({"id": tid, **lien}, ex, tables[tid].get("source", {}))
        t = tables[tid]
        if t["axes"] != attendu["axes"] or t["coordonnees"] != attendu["coordonnees"]:
            erreurs.append(f"rejeu : tables.{tid} : axes ou cotes différents de la série {lien['serie']}")
        elif t["valeurs"] != attendu["valeurs"]:
            plat = lambda v: [y for x in v for y in (x if isinstance(x, list) else [x])]  # noqa: E731
            n = sum(1 for a, b in zip(plat(t["valeurs"]), plat(attendu["valeurs"])) if a != b)
            erreurs.append(f"rejeu : tables.{tid} : {n} case(s) différente(s) de la série {lien['serie']}")
    for t in produit["tables"]:
        if t["id"] not in liens:
            erreurs.append(f"rejeu : tables.{t['id']} n'est liée à aucune série (valeurs d'origine inconnue)")
    return erreurs


# --- contrôles des sources --------------------------------------------------------------
def _nombres(x):
    if isinstance(x, bool):
        return
    if isinstance(x, (int, float)):
        yield x
    elif isinstance(x, dict):
        for v in x.values():
            yield from _nombres(v)
    elif isinstance(x, list):
        for v in x:
            yield from _nombres(v)


def _present(n, texte):
    """Le nombre figure-t-il dans le texte (ex. 94 -> '94', 1,5 -> '1,5' ou '1.5') ?"""
    formes = {str(n)}
    if isinstance(n, float):
        formes = {f"{n:g}", f"{n:g}".replace(".", ",")}
    return any(re.search(rf"(?<![\d,.]){re.escape(f)}(?![\d])", texte) for f in formes)


def verifier_sources(elements, documents):
    """documents : {nom: [texte page 1, texte page 2, ...]}.
    Renvoie (erreurs, {clé élément: [avertissements]})."""
    erreurs, alertes = [], {}
    for cle, el in elements.items():
        s = el.get("source") if isinstance(el, dict) else None
        if s is None:
            continue
        doc = s["document"].split("#")[0]
        if doc not in documents:
            erreurs.append(f"{cle} : document inconnu '{s['document']}' (disponibles : {sorted(documents)})")
            continue
        pages = documents[doc]
        if s["page"] > len(pages):
            erreurs.append(f"{cle} : page {s['page']} inexistante dans {doc} ({len(pages)} pages)")
            continue
        texte = pages[s["page"] - 1]
        if not texte:
            continue  # page sans texte (Excel, scan) : rien à vérifier
        absents = sorted({n for n in _nombres({k: v for k, v in el.items() if k != "source"})
                          if not _present(n, texte)})
        if absents:
            alertes.setdefault(cle, []).append(
                f"nombre(s) écrit(s) par le LLM absent(s) du texte de {doc} p.{s['page']} : {absents}")
    return erreurs, alertes


# --- exécution -----------------------------------------------------------------------
def executer(plan, extraits, documents, sources_excel):
    """Plan -> [(produit, meta)]. Tout ou rien : lève ErreurPlan avec la liste complète des erreurs.

    extraits : {nom: extrait} ; documents : {nom: [texte par page]} ;
    sources_excel : {nom d'extrait: {"document": "fichier#feuille", "page": 1}}.
    """
    erreurs = validation.valider_schema(plan, "plan", schema=schema_plan())
    if erreurs:
        raise ErreurPlan(erreurs)
    cats = {c["id"] for c in plan["categories"]}
    resultat = []
    ids = [p["id"] for p in plan["produits"]]
    erreurs += [f"produit '{i}' en double dans le plan" for i in sorted({i for i in ids if ids.count(i) > 1})]

    for pp in plan["produits"]:
        pid = pp["id"]
        E = []
        if pp["categorie"] not in cats:
            E.append(f"catégorie inconnue '{pp['categorie']}' (déclarées : {sorted(cats)})")
        ex = extraits.get(pp["extrait"])
        if ex is None:
            E.append(f"extrait inconnu '{pp['extrait']}' (disponibles : {sorted(extraits)})")
            erreurs += [f"[{pid}] {e}" for e in E]
            continue
        dispo = series(ex)
        tables, liens = [], {}
        for t in pp["tables"]:
            if t["serie"] not in dispo:
                E.append(f"tables.{t['id']} : série inconnue '{t['serie']}' (disponibles : {sorted(dispo)})")
                continue
            try:
                tables.append(construire_table(t, ex, sources_excel[pp["extrait"]]))
            except ValueError as e:
                E.append(f"tables.{t['id']} : {e}")
                continue
            liens[t["id"]] = {"extrait": pp["extrait"], "serie": t["serie"], "axes": t["axes"]}

        produit = {"schema_version": SCHEMA_VERSION,
                   "produit": {"id": pid, "libelle": pp["libelle"],
                               **({"attributs": pp["attributs"]} if pp.get("attributs") else {})},
                   "variables": pp["variables"], "tables": tables,
                   **({"conditions": pp["conditions"]} if pp.get("conditions") else {}),
                   "lignes_prix": pp["lignes_prix"], "contraintes": pp.get("contraintes", []),
                   "total": pp.get("total", {"arrondi": 0})}
        if not E:
            r = validation.valider_produit(produit)
            E += r.erreurs
            E += rejouer(produit, liens, extraits)
        elems = structure.elements(produit)
        e_src, alertes = verifier_sources(elems, documents)
        e_rel, _ = verifier_sources({f"relecture.{k}": {"source": v["source"]} for k, v in
                                     pp.get("relecture", {}).items() if "source" in v}, documents)
        e_src += e_rel
        E += e_src
        connus = set(elems) | {f"tables.{t['id']}" for t in pp["tables"]}
        for cle in pp.get("relecture", {}):
            if cle not in connus:
                E.append(f"relecture : élément inconnu '{cle}' (connus : {', '.join(sorted(elems))})")
        if E:
            erreurs += [f"[{pid}] {e}" for e in E]
            continue

        meta = {"produit_id": pid, "categorie": pp["categorie"], "ordre": pp.get("ordre"),
                "tables": liens, "elements": {}, "ambiguites": list(pp.get("ambiguites", [])),
                "avertissements": r.avertissements}
        for cle in elems:
            rel = pp.get("relecture", {}).get(cle, {})
            info = structure.info("agent", rel.get("confiance", CONFIANCE_DEFAUT), rel.get("note", ""))
            if "source" in rel:
                info["source"] = rel["source"]
            if cle not in pp.get("relecture", {}):
                info["alertes"] = ["confiance non indiquée par le LLM"]
            for a in alertes.get(cle, []):
                info.setdefault("alertes", []).append(a)
                info["confiance"] = min(info["confiance"], 0.3)
            if cle.startswith("tables."):
                info["serie"] = liens[cle.split(".", 1)[1]]["serie"]
            meta["elements"][cle] = info
        resultat.append((produit, meta))
    if erreurs:
        raise ErreurPlan(erreurs)
    return resultat


def lire(chemin):
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except ValueError as e:
        raise ErreurPlan([f"JSON invalide : {e}"]) from e
