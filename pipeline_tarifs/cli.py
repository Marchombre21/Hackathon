"""Ligne de commande du pipeline : documents fabricant -> LLM -> relecture -> JSON publiés.

    # 1. préparer : sources + extrait Excel + prompt à coller dans claude.ai
    python -m pipeline_tarifs preparer F V --extrait Tarifs.json --pdf tarif.pdf --pages 2,26,60
    python -m pipeline_tarifs preparer F V --excel Tarifs.xlsx [--feuille …] --pdf tarif.pdf
    # 2. coller <version>/prompt.md dans claude.ai (joindre le PDF), enregistrer la réponse, puis :
    python -m pipeline_tarifs importer-plan F V --fichier reponse.md --par alice
    #    (mode API, idée finale : python -m pipeline_tarifs agent F V --par alice)
    # 3. relire ce dont le LLM doute, puis publier
    python -m pipeline_tarifs relire   F V --par bob [--seuil 0.9]
    python -m pipeline_tarifs publier  F V --par bob
    python -m pipeline_tarifs verifier-snapshot F N
    # autres
    python -m pipeline_tarifs valider | statut F V
    python -m pipeline_tarifs retirer-produit F V --produit ID --par bob   # ex. après un ré-import qui a changé l'id
    python -m pipeline_tarifs nouvelle-version F V_ancienne V_nouvelle
    python -m pipeline_tarifs diff F V_a V_b --produit ID
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from copy import deepcopy
from pathlib import Path

from . import extraction, plan, prompt, structure
from .workflow import Espace, ErreurWorkflow, diff, maintenant, verifier_snapshot

SEUIL_DEFAUT = 0.9


def _espace(a):
    return Espace(a.racine, a.fournisseur, a.version)


def _afficher_rapport(pid, r):
    print(f"[{pid}] validation automatique : {'OK' if r.ok else 'ÉCHEC'}")
    for e in r.erreurs:
        print("  ERREUR :", e)
    for w in r.avertissements:
        print("  attention :", w)


# --- 1. préparation --------------------------------------------------------------------
def cmd_preparer(a):
    if not a.excel and not a.extrait:
        sys.exit("Erreur : --excel ou --extrait obligatoire.")
    esp = _espace(a)
    esp.initialiser(a.nom_fournisseur or a.fournisseur)
    if a.excel:
        esp.ajouter_source(a.excel)
        extrait, alertes = extraction.extraire_excel(a.excel, a.feuille, a.nom_ligne2)
        fichier_excel = Path(a.excel).name
    else:
        esp.ajouter_source(a.extrait)
        extrait, alertes = extraction.charger_extrait_json(a.extrait)
        fichier_excel = extrait["source"]
    nom = Path(fichier_excel).stem
    esp.ajouter_extrait(nom, extrait, {"document": f"{fichier_excel}#{extrait['feuille']}", "page": 1})
    for al in alertes:
        print("attention (extraction) :", al)

    for doc in (a.pdf or []) + (a.notes or []):
        esp.ajouter_source(doc)
        textes, illisibles = extraction.textes_document(doc)
        esp.ajouter_textes(Path(doc).name, textes)
        if illisibles:
            print(f"attention : {Path(doc).name} : pages sans texte (pas d'OCR) : {illisibles}")

    pages = None
    if a.pages:
        n = [int(x) for x in a.pages.split(",")]
        pages = {Path(d).name: n for d in a.pdf or []}
        for d in a.pdf or []:
            cible = esp.dossier / f"a_joindre_{Path(d).stem}_p{'-'.join(map(str, n))}.pdf"
            extraction.extraire_pages_pdf(d, n, cible)
            print(f"PDF à joindre dans claude.ai (pages {a.pages} seulement) : {cible}")
    texte = prompt.construire(esp.extraits(), esp.sources_excel(), esp.documents(), pages,
                              avec_valeurs=not a.sans_valeurs, notes_ordre=a.consignes or "")
    chemin = esp.dossier / "prompt.md"
    chemin.write_text(texte, encoding="utf-8")
    print(f"Extrait « {nom} » : {len(extrait['cases'])} cases, séries : "
          f"{', '.join(plan.series(extrait))}")
    print(f"Prompt écrit ({len(texte)} caractères) : {chemin}")
    print("Étape suivante : coller ce prompt dans claude.ai (joindre le PDF), enregistrer la réponse "
          "dans un fichier, puis lancer importer-plan.")


# --- 2. import du plan ------------------------------------------------------------------
def _importer(esp, p, par, fichier=None):
    try:
        ids = esp.importer_plan(p, par)
    except plan.ErreurPlan as e:
        retour = esp.dossier / "retour_plan.txt"
        texte = ("Le plan est refusé par le programme. Corrige ces erreurs et renvoie le plan complet :\n"
                 + "\n".join(f"- {x}" for x in e.erreurs))
        retour.write_text(texte + "\n", encoding="utf-8")
        print(texte)
        print(f"\nImport refusé : rien n'a été modifié. Message à recoller dans claude.ai : {retour}")
        sys.exit(1)
    if fichier:
        esp.ajouter_source(fichier)
    base = esp.etat().get("base")
    if base:
        n = esp.reporter_validations(Espace(esp.dossier_fournisseur.parent, esp.fournisseur, base))
        print(f"{n} élément(s) identiques à la version {base} : validation reportée.")
    for pid in ids:
        _, meta = esp.charger_produit(pid)
        el = meta["elements"]
        doute = sum(1 for i in el.values() if i["confiance"] < SEUIL_DEFAUT or i.get("alertes"))
        print(f"[{pid}] importé : {len(el)} éléments, dont {doute} à relire en détail "
              f"(confiance < {SEUIL_DEFAUT} ou alerte), {len(meta['ambiguites'])} ambiguïté(s).")
        _afficher_rapport(pid, esp.valider_produit(pid))
    print("Étape suivante : relire.")


def cmd_importer_plan(a):
    esp = _espace(a)
    try:
        p = prompt.extraire_json(Path(a.fichier).read_text(encoding="utf-8"))
    except ValueError as e:
        sys.exit(f"JSON du plan illisible : {e}")
    _importer(esp, p, a.par, a.fichier)


def cmd_agent(a):
    from . import agent

    esp = _espace(a)
    texte = (esp.dossier / "prompt.md").read_text(encoding="utf-8")
    try:
        p = agent.proposer_plan(esp, texte)
    except plan.ErreurPlan as e:
        sys.exit("Échec de l'agent :\n" + "\n".join(e.erreurs))
    chemin = esp.dossier / f"plan_agent_{maintenant()[:19].replace(':', '')}.json"
    chemin.write_text(json.dumps(p, ensure_ascii=False, indent=2), encoding="utf-8")
    _importer(esp, p, a.par, chemin)


def cmd_retirer_produit(a):
    esp = _espace(a)
    esp.retirer_produit(a.produit, a.par)
    print(f"Produit '{a.produit}' retiré du brouillon {a.fournisseur}/{a.version} (journalisé dans corrections.jsonl).")
    print("Produits restants :", ", ".join(esp.produits_ids()) or "-")


# --- contrôles -----------------------------------------------------------------------
def cmd_valider(a):
    esp = _espace(a)
    ok = True
    for pid, r in esp.valider_tout().items():
        _afficher_rapport(pid, r)
        ok &= r.ok
    erreurs = esp.valider_catalogue()
    for e in erreurs:
        print("  CATALOGUE :", e)
    sys.exit(0 if ok and not erreurs else 1)


def cmd_statut(a):
    esp = _espace(a)
    e = esp.etat()
    print(f"{a.fournisseur}/{a.version} : {e['statut']} (base : {e.get('base') or '-'})"
          + (f", snapshot {e['snapshot']}" if e.get("snapshot") else ""))
    for pid in esp.produits_ids():
        _, meta = esp.charger_produit(pid)
        n = len(meta["elements"])
        v = sum(1 for i in meta["elements"].values() if i["statut"] == "valide")
        print(f"  {pid} : {v}/{n} éléments validés")
    print(f"  catalogue : {'relu' if esp.catalogue_relu() else 'à relire'}")
    for h in e["historique"]:
        print(f"  {h['date']} {h['de']} -> {h['vers']} par {h['par']} {h['commentaire']}")


# --- 3. relecture ---------------------------------------------------------------------
def _resume_table(t, info):
    n = [len(t["coordonnees"][x]) for x in t["axes"]]
    plat = [y for x in t["valeurs"] for y in (x if isinstance(x, list) else [x])]
    cotes = ", ".join(f"{x} {c[0]}→{c[-1]} ({len(c)} cotes)" for x, c in t["coordonnees"].items())
    return (f"table {t['id']} = série « {info.get('serie')} » recopiée par programme, vérifiée case par case\n"
            f"  axes : {cotes} ; {' x '.join(map(str, n))} cases, {plat.count(None)} vide(s)\n"
            f"  lecture : {t['lecture']} ; hors limites : {json.dumps(t['hors_limites'], ensure_ascii=False)}")


def _afficher_element(cle, el, info):
    print(f"\n--- {cle} | confiance {info['confiance']:.2f} | origine {info['origine']}")
    if info.get("note"):
        print("Note du LLM :", info["note"])
    for al in info.get("alertes", []):
        print("ALERTE :", al)
    src = _source(el, info)
    if src:
        print(f"Source : {src['document']} p.{src['page']}")
    if cle.startswith("tables."):
        print(_resume_table(el, info))
        return
    phrase = structure.lisible(cle, el)
    if phrase:
        print("En clair :\n  " + phrase.replace("\n", "\n  "))
    texte = json.dumps(el, ensure_ascii=False, separators=(", ", ": "))
    print("JSON :", texte if len(texte) <= 1500 else texte[:1500] + " … (tronqué)")


def _editer(el):
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
        json.dump(el, f, ensure_ascii=False, indent=2)
    try:
        subprocess.call([os.environ.get("EDITOR", "nano"), f.name])
        return json.loads(Path(f.name).read_text(encoding="utf-8"))
    finally:
        os.unlink(f.name)


def _source(el, info):
    """Source de l'élément, sinon celle donnée par le LLM dans sa relecture (conditions nommées)."""
    s = el.get("source") if isinstance(el, dict) else None
    return s or info.get("source")


def _texte_source(esp, el, info):
    src = _source(el, info)
    if not src:
        print("Pas de source citée pour cet élément.")
        return
    doc = src["document"].split("#")[0]
    textes = esp.documents().get(doc, [])
    t = textes[src["page"] - 1] if 0 < src["page"] <= len(textes) else ""
    print(f"===== {doc} p.{src['page']} =====\n{t or '(pas de texte : fichier Excel ou page scannée)'}\n=====")


def _supprimer(p, cle):
    sec, _, ident = cle.partition(".")
    if sec == "conditions":
        del p["conditions"][ident]
        if not p["conditions"]:
            del p["conditions"]
    else:
        p[sec] = [x for x in p[sec] if x["id"] != ident]


def _relire_produit(esp, pid, par, seuil):
    p, meta = esp.charger_produit(pid)
    _afficher_rapport(pid, esp.valider_produit(pid))
    for amb in meta["ambiguites"]:
        print("Question ouverte du LLM :", amb)

    def maj(cle, statut, note=None):
        meta["elements"][cle].update(statut=statut, par=par, date=maintenant())
        if note:
            meta["elements"][cle]["note"] = note
        esp.sauver_meta(pid, meta)

    els = meta["elements"]
    bloc = sorted(k for k, i in els.items()
                  if i["statut"] != "valide" and i["confiance"] >= seuil and not i.get("alertes"))
    if bloc:
        print(f"\n{len(bloc)} élément(s) où le LLM est confiant (≥ {seuil}) et sans alerte :")
        for k in bloc:
            print(f"  {k} ({els[k]['confiance']:.2f}) {els[k].get('note', '')}")
        if input("Les valider en bloc ? [o/N] ").strip().lower() == "o":
            for k in bloc:
                maj(k, "valide")

    reste = sorted((k for k, i in els.items() if i["statut"] != "valide"), key=lambda k: els[k]["confiance"])
    for i, cle in enumerate(reste, 1):
        elems = structure.elements(p)
        if cle not in elems:
            continue
        print(f"\n[{i}/{len(reste)}]", end="")
        _afficher_element(cle, elems[cle], els[cle])
        supprimable = cle.split(".")[0] in ("contraintes", "lignes_prix", "conditions")
        choix = "[v]alider / [e]diter / " + ("[s]upprimer / " if supprimable else "") + \
                "[t]exte de la page source / [p]asser / [q]uitter ? "
        while True:
            rep = input(choix).strip().lower()
            if rep == "v":
                maj(cle, "valide")
            elif rep == "t":
                _texte_source(esp, elems[cle], els[cle])
                continue
            elif rep in ("e", "s"):
                if rep == "s" and not supprimable:
                    continue
                cand = deepcopy(p)
                if rep == "s":
                    _supprimer(cand, cle)
                    nouveau = None
                else:
                    try:
                        nouveau = _editer(elems[cle])
                    except ValueError as e:
                        print("JSON invalide :", e)
                        continue
                    if nouveau == elems[cle]:
                        print("Aucune modification.")
                        continue
                    if isinstance(nouveau, dict) and "id" in nouveau and nouveau["id"] != elems[cle].get("id"):
                        print("Changer l'id d'un élément est interdit (supprimer puis ré-importer un plan).")
                        continue
                    structure.remplacer(cand, cle, nouveau)
                r = esp.valider_produit(pid, cand)
                if not r.ok:
                    _afficher_rapport(pid, r)
                    print("Modification refusée. (Pour corriger un prix de grille : corriger l'Excel, "
                          "nouvelle version, ré-importer.)")
                    continue
                esp.journaliser_correction(pid, cle, elems[cle], nouveau, par)
                p = cand
                esp.sauver_produit(p, meta)
                if rep == "e":
                    els[cle].update(origine="humain", confiance=1.0, alertes=[])
                    maj(cle, "valide", "Corrigé par le relecteur.")
                else:
                    print(f"{cle} supprimé.")
            elif rep == "p":
                pass
            elif rep == "q":
                return False
            else:
                continue
            break
    return True


def _relire_catalogue(esp, par):
    if esp.catalogue_relu():
        return
    while True:
        cat = esp.catalogue_brouillon()
        print("\n--- catalogue (catégories et rangement proposés par le LLM)")
        print(json.dumps(cat, ensure_ascii=False, indent=2))
        rep = input("[v]alider / [e]diter / [p]asser ? ").strip().lower()
        if rep == "v":
            esp.marquer_catalogue_relu(par)
            return
        if rep == "p":
            return
        if rep == "e":
            try:
                nouveau = _editer(cat)
            except ValueError as e:
                print("JSON invalide :", e)
                continue
            chemin = esp.chemin_catalogue()
            ancien = chemin.read_text(encoding="utf-8")
            chemin.write_text(json.dumps(nouveau, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            erreurs = esp.valider_catalogue()
            if erreurs:
                chemin.write_text(ancien, encoding="utf-8")
                print("Modification refusée :\n  " + "\n  ".join(erreurs))
                continue
            esp.journaliser_correction("catalogue", "catalogue", cat, nouveau, par)


def cmd_relire(a):
    esp = _espace(a)
    esp._modifiable()
    ids = [a.produit] if a.produit else esp.produits_ids()
    for pid in ids:
        print(f"\n========== {pid} ==========")
        if not _relire_produit(esp, pid, a.par, a.seuil):
            print("Relecture interrompue.")
            cmd_statut(a)
            return
    _relire_catalogue(esp, a.par)
    print("\nRelecture terminée.")
    cmd_statut(a)


# --- 4. publication -------------------------------------------------------------------
def cmd_publier(a):
    esp = _espace(a)
    esp.transition("publie", a.par, a.commentaire or "")
    n = esp.etat()["snapshot"]
    cat = esp.dossier_fournisseur / "snapshots" / str(n) / "catalogue.json"
    print(f"Snapshot {n} publié : {cat}")
    for pid in esp.produits_ids():
        print(f"  {pid} -> {_fichier(cat, pid)}")
    print("Version figée (manifest.json, fichiers en lecture seule). Correction = nouvelle-version.")


def _fichier(cat, pid):
    def chercher(categories):
        for c in categories:
            for p in c.get("produits", []):
                if p["id"] == pid:
                    return p["fichier"]
            r = chercher(c.get("sous_categories", []))
            if r:
                return r
    return chercher(json.loads(cat.read_text(encoding="utf-8"))["categories"])


def cmd_verifier_snapshot(a):
    erreurs = verifier_snapshot(Path(a.racine) / a.fournisseur, a.numero)
    for e in erreurs:
        print("ERREUR :", e)
    print(f"Snapshot {a.numero} : " + ("OK" if not erreurs else "ÉCHEC"))
    sys.exit(1 if erreurs else 0)


def cmd_nouvelle_version(a):
    neuf = Espace.nouvelle_version(a.racine, a.fournisseur, a.version, a.nouvelle)
    print(f"Version {a.nouvelle} créée depuis {a.version} : {neuf.dossier}")


def cmd_diff(a):
    lignes = diff(Espace(a.racine, a.fournisseur, a.version), Espace(a.racine, a.fournisseur, a.autre), a.produit)
    print("\n".join(lignes) or "Aucune différence.")


def main(argv=None):
    p = argparse.ArgumentParser(prog="pipeline_tarifs", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--racine", default=os.environ.get("PIPELINE_RACINE", "donnees"))
    sub = p.add_subparsers(dest="cmd", required=True)

    def commande(nom, fn, *, par=False, **kw):
        s = sub.add_parser(nom, **kw)
        s.add_argument("fournisseur")
        s.add_argument("version")
        if par:
            s.add_argument("--par", required=True, help="auteur de l'action")
        s.set_defaults(fn=fn)
        return s

    s = commande("preparer", cmd_preparer, help="sources + extrait + prompt pour le LLM")
    s.add_argument("--excel", help="grille Excel (lue par script_extractor_values.py)")
    s.add_argument("--feuille")
    s.add_argument("--nom-ligne2", default="ligne2")
    s.add_argument("--extrait", help="sortie JSON déjà produite par le script (ex. Tarifs.json)")
    s.add_argument("--pdf", action="append", help="tarif / catalogue PDF (répétable)")
    s.add_argument("--notes", action="append", help="notes texte d'expert (répétable)")
    s.add_argument("--pages", help="pages des PDF à inclure dans le prompt, ex. 2,26,60 (défaut : toutes)")
    s.add_argument("--sans-valeurs", action="store_true", help="ne pas montrer les valeurs de l'extrait au LLM")
    s.add_argument("--consignes", help="consigne libre ajoutée au prompt (ex. 'ne traiter que OF1')")
    s.add_argument("--nom-fournisseur")
    s = commande("importer-plan", cmd_importer_plan, par=True, help="importe la réponse du LLM (tout ou rien)")
    s.add_argument("--fichier", required=True, help="réponse du LLM (.json ou texte avec un bloc ```json)")
    commande("agent", cmd_agent, par=True, help="mode API : le LLM produit le plan (ANTHROPIC_API_KEY)")
    s = commande("retirer-produit", cmd_retirer_produit, par=True, help="retire un produit d'un brouillon")
    s.add_argument("--produit", required=True)
    commande("valider", cmd_valider)
    commande("statut", cmd_statut)
    s = commande("relire", cmd_relire, par=True)
    s.add_argument("--produit")
    s.add_argument("--seuil", type=float, default=SEUIL_DEFAUT,
                   help="confiance à partir de laquelle on propose une validation en bloc")
    s = commande("publier", cmd_publier, par=True)
    s.add_argument("--commentaire")
    s = sub.add_parser("verifier-snapshot")
    s.add_argument("fournisseur")
    s.add_argument("numero", type=int)
    s.set_defaults(fn=cmd_verifier_snapshot)
    s = commande("nouvelle-version", cmd_nouvelle_version)
    s.add_argument("nouvelle")
    s = commande("diff", cmd_diff)
    s.add_argument("autre", help="version à comparer")
    s.add_argument("--produit", required=True)

    a = p.parse_args(argv)
    try:
        a.fn(a)
    except (ErreurWorkflow, extraction.ErreurExtraction, ValueError) as e:
        sys.exit(f"Erreur : {e}")


if __name__ == "__main__":
    main()
