"""Découpage d'un produit en éléments relisables (clé -> valeur) et lecture en clair."""

import json

SECTIONS = ("variables", "tables", "lignes_prix", "contraintes")


def elements(p):
    """Éléments relisables, clés : 'produit', 'variables.<id>', 'tables.<id>',
    'lignes_prix.<id>', 'contraintes.<id>', 'conditions.<nom>', 'total'."""
    out = {"produit": p["produit"]}
    for sec in SECTIONS:
        for x in p.get(sec, []):
            out[f"{sec}.{x['id']}"] = x
    for nom, c in p.get("conditions", {}).items():
        out[f"conditions.{nom}"] = c
    out["total"] = p["total"]
    return out


def remplacer(p, cle, valeur):
    if cle in ("produit", "total"):
        p[cle] = valeur
        return
    sec, _, ident = cle.partition(".")
    if sec == "conditions":
        p["conditions"][ident] = valeur
        return
    for i, x in enumerate(p[sec]):
        if x["id"] == ident:
            p[sec][i] = valeur
            return
    raise KeyError(cle)


def sans_source(x):
    """Copie sans les clés 'source' (le nom du fichier change d'une version à l'autre)."""
    if isinstance(x, dict):
        return {k: sans_source(v) for k, v in x.items() if k != "source"}
    if isinstance(x, list):
        return [sans_source(v) for v in x]
    return x


def info(origine, confiance, note=""):
    return {"origine": origine, "confiance": confiance, "statut": "a_relire", "note": note}


def synchroniser_meta(meta, p, origine="humain"):
    """Aligne les métadonnées sur les éléments réels du produit."""
    elems = elements(p)
    for cle in list(meta["elements"]):
        if cle not in elems:
            del meta["elements"][cle]
    for cle in elems:
        meta["elements"].setdefault(cle, info(origine, 1.0 if origine == "humain" else 0.5))


# --- lecture en clair (relecture humaine) -----------------------------------------------
_OPS = {"inf": "<", "inf_egal": "≤", "sup": ">", "sup_egal": "≥", "egal": "=", "contient": "contient"}


def _operande(o):
    if isinstance(o, dict) and "var" in o:
        return o["var"]
    return json.dumps(o, ensure_ascii=False) if isinstance(o, str) else str(o)


def condition_lisible(c, profondeur=0):
    if not isinstance(c, dict) or len(c) != 1:
        return json.dumps(c, ensure_ascii=False)
    (k, v), = c.items()
    if k in ("et", "ou"):
        morceaux = [condition_lisible(x, profondeur + 1) for x in v]
        texte = f" {k.upper()} ".join(morceaux)
        return f"({texte})" if profondeur and len(morceaux) > 1 else texte
    if k == "non":
        return f"NON {condition_lisible(v, profondeur + 1)}"
    if k == "ref":
        return f"[{v}]"
    return f"{_operande(v[0])} {_OPS.get(k, k)} {_operande(v[1])}"


def _effet(e):
    if "bloquer" in e:
        return "BLOQUER la configuration"
    k = "imposer" if "imposer" in e else "interdire"
    return f"{k.upper()} {e[k]['var']} = {e[k]['valeur']}"


def lisible(cle, el):
    """Phrase en clair pour un élément, ou None."""
    sec = cle.split(".")[0]
    if sec == "conditions":
        return condition_lisible(el)
    if sec == "contraintes":
        return (f"SI {condition_lisible(el['si'])}\nALORS {' ; '.join(_effet(e) for e in el['alors'])}"
                f"\nMessage : {el['message']}")
    if sec == "lignes_prix":
        v = el["valeur"]
        montant = f"table {v['table']}" if "table" in v else f"{v['const']} (montant écrit par le LLM)"
        op = el.get("operateur", "ajouter")
        assiette = f" de la ligne {el['assiette']}" if "assiette" in el else ""
        si = f"SI {condition_lisible(el['si'])} : " if "si" in el else "TOUJOURS : "
        return f"{si}{op} {montant}{' %' if op == 'pourcentage' else ''}{assiette}  — « {el['libelle']} »"
    if sec == "variables":
        opts = ", ".join(f"{o['id']} « {o['libelle']} »" for o in el.get("options", []))
        return f"{el['id']} « {el['libelle']} » ({el['type']}{', multiple' if el.get('multiple') else ''}" \
               f"{', ' + el['unite'] if el.get('unite') else ''}){' : ' + opts if opts else ''}"
    return None
