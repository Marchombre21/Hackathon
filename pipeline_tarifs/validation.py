"""Validations automatiques : schéma et sémantique (le rejeu des grilles est dans plan.rejouer)."""

import json
import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker


DOSSIER_SCHEMAS = Path(os.environ.get("DOSSIER_SCHEMAS", Path(__file__).parent / "schemas"))


@dataclass
class Rapport:
    erreurs: list = field(default_factory=list)
    avertissements: list = field(default_factory=list)

    @property
    def ok(self):
        return not self.erreurs


@lru_cache(maxsize=None)
def charger_schema(nom):
    return json.loads((DOSSIER_SCHEMAS / f"{nom}.schema.json").read_text(encoding="utf-8"))


def _chemin(e):
    return "/".join(str(x) for x in e.absolute_path) or "(racine)"


def valider_schema(doc, nom, schema=None):
    v = Draft202012Validator(schema or charger_schema(nom), format_checker=FormatChecker())  # ex. format "date"
    return [f"{_chemin(e)} : {e.message[:200]}" for e in sorted(v.iter_errors(doc), key=_chemin)]


def _refs_condition(c, variables, conditions):
    if not isinstance(c, dict):
        return
    for k, v in c.items():
        if k in ("et", "ou"):
            for x in v:
                _refs_condition(x, variables, conditions)
        elif k == "non":
            _refs_condition(v, variables, conditions)
        elif k == "ref":
            conditions.add(v)
        else:
            for op in v:
                if isinstance(op, dict) and "var" in op:
                    variables.add(op["var"])


def valider_semantique(p):
    """Contrôles que le JSON Schema ne couvre pas."""
    r = Rapport()
    E, A = r.erreurs, r.avertissements
    var = {v["id"]: v for v in p["variables"]}
    tables = {t["id"]: t for t in p["tables"]}
    conds = p.get("conditions", {})

    for sec in ("variables", "tables", "lignes_prix", "contraintes"):
        ids = [x["id"] for x in p.get(sec, [])]
        for d in sorted({i for i in ids if ids.count(i) > 1}):
            E.append(f"{sec} : id en double '{d}'")

    for v in p["variables"]:
        if v["type"] == "choix":
            oids = [o["id"] for o in v["options"]]
            for d in sorted({i for i in oids if oids.count(i) > 1}):
                E.append(f"variables.{v['id']} : option en double '{d}'")
            if "defaut" in v and v["defaut"] not in oids:
                E.append(f"variables.{v['id']} : défaut '{v['defaut']}' absent des options")

    for t in p["tables"]:
        tid, axes, co = t["id"], t["axes"], t["coordonnees"]
        for ax in axes:
            if ax not in var or var[ax]["type"] != "nombre":
                E.append(f"tables.{tid} : l'axe '{ax}' n'est pas une variable numérique")
        if set(co) != set(axes):
            E.append(f"tables.{tid} : coordonnees {sorted(co)} différent des axes {axes}")
            continue
        for ax, c in co.items():
            if any(b <= a for a, b in zip(c, c[1:])):
                E.append(f"tables.{tid} : coordonnées de '{ax}' non strictement croissantes")
        n = [len(co[ax]) for ax in axes]
        val = t["valeurs"]
        if len(axes) == 1:
            if len(val) != n[0] or any(isinstance(x, list) for x in val):
                E.append(f"tables.{tid} : valeurs incohérentes avec les coordonnées ({n[0]} attendues)")
        elif len(val) != n[0] or any(not isinstance(x, list) or len(x) != n[1] for x in val):
            E.append(f"tables.{tid} : valeurs incohérentes avec les coordonnées ({n[0]}x{n[1]} attendues)")
        flat = [y for x in val for y in (x if isinstance(x, list) else [x])]
        if any(y is not None and y < 0 for y in flat):
            A.append(f"tables.{tid} : valeurs négatives")

    def verifier(c, ou):
        vs, cs = set(), set()
        _refs_condition(c, vs, cs)
        E.extend(f"{ou} : variable inconnue '{x}'" for x in sorted(vs - set(var)))
        E.extend(f"{ou} : condition nommée inconnue '{x}'" for x in sorted(cs - set(conds)))
        return cs

    graphe = {nom: verifier(c, f"conditions.{nom}") for nom, c in conds.items()}

    def cycle(n, pile):
        if n in pile:
            return True
        return any(cycle(m, pile | {n}) for m in graphe.get(n, ()) if m in graphe)

    for n in graphe:
        if cycle(n, frozenset()):
            E.append(f"conditions.{n} : référence cyclique")

    vues = set()
    for lp in p["lignes_prix"]:
        ou = f"lignes_prix.{lp['id']}"
        if "si" in lp:
            verifier(lp["si"], ou)
        if "table" in lp["valeur"] and lp["valeur"]["table"] not in tables:
            E.append(f"{ou} : table inconnue '{lp['valeur']['table']}'")
        if "assiette" in lp and lp["assiette"] not in vues:
            E.append(f"{ou} : assiette '{lp['assiette']}' n'est pas une ligne précédente")
        vues.add(lp["id"])
    utilisees = {lp["valeur"].get("table") for lp in p["lignes_prix"]}
    for tid in tables:
        if tid not in utilisees:
            A.append(f"tables.{tid} : table non utilisée")

    imposes, interdits = set(), set()
    for c in p["contraintes"]:
        ou = f"contraintes.{c['id']}"
        verifier(c["si"], ou)
        for e in c["alors"]:
            for k in ("imposer", "interdire"):
                if k not in e:
                    continue
                vv = e[k]
                d = var.get(vv["var"])
                if not d or d["type"] != "choix":
                    E.append(f"{ou} : '{vv['var']}' n'est pas une variable de choix")
                elif vv["valeur"] not in {o["id"] for o in d["options"]}:
                    E.append(f"{ou} : option inconnue '{vv['valeur']}' pour {vv['var']}")
                (imposes if k == "imposer" else interdits).add((vv["var"], vv["valeur"]))
    for v, o in sorted(imposes & interdits):
        A.append(f"contradiction possible : '{o}' de {v} est imposé par une contrainte et interdit par une autre")
    return r


def valider_produit(p):
    """Schéma puis sémantique. Le rejeu des grilles (plan.rejouer) est appelé à part."""
    r = Rapport()
    r.erreurs += valider_schema(p, "produit")
    if r.erreurs:
        return r
    s = valider_semantique(p)
    r.erreurs += s.erreurs
    r.avertissements += s.avertissements
    return r
