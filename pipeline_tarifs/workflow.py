"""Espace de travail versionné : brouillon -> publie.

Arborescence : <racine>/<fournisseur>/<version>/
    etat.json            statut, historique (auteur, date), sources (sha256), version de base, catalogue relu
    sources/             fichiers d'origine, jamais écrasés (nom = sha256 tronqué + nom)
    extraits/<nom>.json  sortie du script Excel + source (fichier#feuille) ; base du rejeu
    textes/<nom>.json    texte des documents, page par page (vérification des sources, relecture)
    prompt.md            prompt à coller dans claude.ai (commande preparer)
    produits/<id>.json   copie de travail du produit (conforme à produit.schema.json)
    meta/<id>.meta.json  catégorie, lien table -> série, confiance / note / statut par élément, ambiguïtés
    catalogue.json       brouillon d'index (catégories, produits), sans snapshot/date/fichier
    corrections.jsonl    corrections humaines (avant/après), pour améliorer les prompts
Une version publiée est figée (manifest.json + fichiers en lecture seule).

Publication (catalogue.schema.json) : chaque produit est écrit une seule fois dans
    <racine>/<fournisseur>/produits/<id>/<sha256>.json     (immuable, partagé entre snapshots)
    <racine>/<fournisseur>/snapshots/<n>/catalogue.json    (n croissant, jamais réécrit)
"""

import hashlib
import json
import os
import re
import shutil
import stat
from datetime import date, datetime, timezone
from pathlib import Path

from . import plan as plan_mod
from . import structure, validation
from .extraction import sha256

SCHEMA_VERSION = "1.0"
TRANSITIONS = {"brouillon": ["publie"], "publie": []}


class ErreurWorkflow(Exception):
    pass


def maintenant():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _lire_json(chemin):
    return json.loads(Path(chemin).read_text(encoding="utf-8"))


def _ecrire_json(chemin, data):
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def forme_canonique(obj):
    """Sérialisation normalisée d'une fiche produit : clés triées, sans espaces, UTF-8.

    HYPOTHÈSE à confirmer avec ELCIA : le schéma dit « clés triées, sérialisation normalisée » sans
    préciser séparateurs ni échappement des caractères non ASCII. Toute la logique d'empreinte passe
    par cette fonction : la changer ici suffit.
    """
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def empreinte(obj):
    return hashlib.sha256(forme_canonique(obj)).hexdigest()


def _ids_catalogue(categories):
    for c in categories:
        for p in c.get("produits", []):
            yield p["id"]
        yield from _ids_catalogue(c.get("sous_categories", []))


class Espace:
    def __init__(self, racine, fournisseur, version):
        if not re.fullmatch(r"[A-Za-z0-9_.\-]+", version):
            raise ValueError(f"Nom de version invalide : {version!r}")
        if not re.fullmatch(r"[A-Za-z0-9_]+", fournisseur):
            raise ValueError("L'id fournisseur doit respecter ^[A-Za-z0-9_]+$ (catalogue.schema.json)")
        if version in ("produits", "snapshots"):
            raise ValueError(f"Nom de version réservé : {version!r}")
        self.fournisseur, self.version = fournisseur, version
        self.dossier_fournisseur = Path(racine) / fournisseur
        self.dossier = self.dossier_fournisseur / version

    # --- état ----------------------------------------------------------------------
    def existe(self):
        return (self.dossier / "etat.json").exists()

    def etat(self):
        if not self.existe():
            raise ErreurWorkflow(f"Version introuvable : {self.dossier} (lancer 'preparer' d'abord)")
        return _lire_json(self.dossier / "etat.json")

    def _ecrire_etat(self, e):
        _ecrire_json(self.dossier / "etat.json", e)

    def initialiser(self, nom_fournisseur, base=None):
        if self.existe():
            return
        for d in ("sources", "produits", "meta", "extraits", "textes"):
            (self.dossier / d).mkdir(parents=True, exist_ok=True)
        self._ecrire_etat({
            "fournisseur": {"id": self.fournisseur, "nom": nom_fournisseur}, "version": self.version,
            "statut": "brouillon", "base": base, "sources": [],
            "historique": [{"de": None, "vers": "brouillon", "par": "systeme", "date": maintenant(),
                            "commentaire": "création"}]})

    def _modifiable(self):
        s = self.etat()["statut"]
        if s != "brouillon":
            raise ErreurWorkflow(f"Version en statut '{s}' : modification interdite "
                                 "(version publiée : créer une nouvelle version).")

    # --- sources, extraits, textes ---------------------------------------------------
    def ajouter_source(self, chemin):
        self._modifiable()
        chemin = Path(chemin)
        h = sha256(chemin)
        cible = self.dossier / "sources" / f"{h[:12]}_{chemin.name}"
        if not cible.exists():  # jamais d'écrasement
            shutil.copy2(chemin, cible)
        e = self.etat()
        if not any(s["sha256"] == h for s in e["sources"]):
            e["sources"].append({"nom": chemin.name, "fichier": cible.name, "sha256": h, "date": maintenant()})
            self._ecrire_etat(e)
        return h

    def ajouter_extrait(self, nom, extrait, source):
        self._modifiable()
        _ecrire_json(self.dossier / "extraits" / f"{nom}.json", {"source": source, "extrait": extrait})

    def ajouter_textes(self, nom, textes):
        self._modifiable()
        _ecrire_json(self.dossier / "textes" / f"{nom}.json", textes)

    def extraits(self):
        """{nom: extrait}"""
        return {f.stem: _lire_json(f)["extrait"] for f in sorted((self.dossier / "extraits").glob("*.json"))}

    def sources_excel(self):
        return {f.stem: _lire_json(f)["source"] for f in sorted((self.dossier / "extraits").glob("*.json"))}

    def documents(self):
        """{nom: [texte par page]} : documents texte + fichiers Excel (une page, sans texte)."""
        docs = {f.stem: _lire_json(f) for f in sorted((self.dossier / "textes").glob("*.json"))}
        for s in self.sources_excel().values():
            docs.setdefault(s["document"].split("#")[0], [""])
        return docs

    # --- produits ----------------------------------------------------------------------
    def produits_ids(self):
        return sorted(p.stem for p in (self.dossier / "produits").glob("*.json"))

    def charger_produit(self, pid):
        return (_lire_json(self.dossier / "produits" / f"{pid}.json"),
                _lire_json(self.dossier / "meta" / f"{pid}.meta.json"))

    def sauver_produit(self, produit, meta):
        self._modifiable()
        pid = produit["produit"]["id"]
        structure.synchroniser_meta(meta, produit)
        _ecrire_json(self.dossier / "produits" / f"{pid}.json", produit)
        _ecrire_json(self.dossier / "meta" / f"{pid}.meta.json", meta)

    def sauver_meta(self, pid, meta):
        self._modifiable()
        _ecrire_json(self.dossier / "meta" / f"{pid}.meta.json", meta)

    def journaliser_correction(self, pid, cle, avant, apres, par):
        self._modifiable()
        with open(self.dossier / "corrections.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"date": maintenant(), "par": par, "produit": pid, "element": cle,
                                "avant": avant, "apres": apres}, ensure_ascii=False) + "\n")

    def importer_plan(self, plan, par):
        """Exécute le plan (tout ou rien), écrit produits, méta et catalogue. Renvoie les ids importés."""
        self._modifiable()
        resultats = plan_mod.executer(plan, self.extraits(), self.documents(), self.sources_excel())
        if plan.get("fournisseur", {}).get("nom"):
            e = self.etat()
            e["fournisseur"]["nom"] = plan["fournisseur"]["nom"]
            self._ecrire_etat(e)
        for produit, meta in resultats:
            for info in meta["elements"].values():
                info["propose_par"] = par
            self.sauver_produit(produit, meta)
        self._maj_catalogue(plan["categories"], [m for _, m in resultats])
        return [p["produit"]["id"] for p, _ in resultats]

    def retirer_produit(self, pid, par):
        """Retire un produit du brouillon (fiche, méta, entrée du catalogue). Journalisé."""
        self._modifiable()
        if pid not in self.produits_ids():
            raise ErreurWorkflow(f"Produit inconnu : '{pid}' (présents : {', '.join(self.produits_ids()) or '-'})")
        avant = self.charger_produit(pid)[0]
        cat = self.catalogue_brouillon()
        if cat is not None:
            for c in cat["categories"]:
                c["produits"] = [p for p in c.get("produits", []) if p["id"] != pid]
            cat["categories"] = [c for c in cat["categories"] if c["produits"] or c.get("sous_categories")]
            for c in cat["categories"]:
                if not c["produits"]:
                    del c["produits"]
            _ecrire_json(self.chemin_catalogue(), cat)
            e = self.etat()
            e.pop("catalogue_relu", None)
            self._ecrire_etat(e)
        self.journaliser_correction(pid, "produit", avant, None, par)
        (self.dossier / "produits" / f"{pid}.json").unlink()
        (self.dossier / "meta" / f"{pid}.meta.json").unlink()

    # --- catalogue -------------------------------------------------------------------
    def chemin_catalogue(self):
        return self.dossier / "catalogue.json"

    def catalogue_brouillon(self):
        c = self.chemin_catalogue()
        return _lire_json(c) if c.exists() else None

    def _maj_catalogue(self, categories, metas):
        """Fusionne les catégories du plan dans le brouillon et y range les produits importés."""
        f = self.etat()["fournisseur"]
        cat = self.catalogue_brouillon() or {"schema_version": SCHEMA_VERSION, "categories": []}
        cat["fournisseur"] = {"id": f["id"], "nom": f["nom"]}
        par_id = {c["id"]: c for c in cat["categories"]}
        for c in categories:
            cible = par_id.get(c["id"])
            if cible is None:
                cible = par_id[c["id"]] = {"id": c["id"], "libelle": c["libelle"], "produits": []}
                cat["categories"].append(cible)
            cible["libelle"] = c["libelle"]
            if "ordre" in c:
                cible["ordre"] = c["ordre"]
        importes = {m["produit_id"] for m in metas}
        for c in cat["categories"]:
            c["produits"] = [p for p in c.get("produits", []) if p["id"] not in importes]
        for m in metas:
            p = self.charger_produit(m["produit_id"])[0]
            entree = {"id": m["produit_id"], "libelle": p["produit"]["libelle"]}
            if m.get("ordre") is not None:
                entree["ordre"] = m["ordre"]
            par_id[m["categorie"]]["produits"].append(entree)
        cat["categories"] = [c for c in cat["categories"] if c["produits"] or c.get("sous_categories")]
        for c in cat["categories"]:
            if not c["produits"]:
                del c["produits"]
        _ecrire_json(self.chemin_catalogue(), cat)
        e = self.etat()
        e.pop("catalogue_relu", None)  # le catalogue a changé : à relire
        self._ecrire_etat(e)

    def marquer_catalogue_relu(self, par):
        e = self.etat()
        e["catalogue_relu"] = {"par": par, "date": maintenant(), "empreinte": empreinte(self.catalogue_brouillon())}
        self._ecrire_etat(e)

    def catalogue_relu(self):
        r = self.etat().get("catalogue_relu")
        cat = self.catalogue_brouillon()
        return bool(r and cat is not None and r["empreinte"] == empreinte(cat))

    def _snapshot_courant(self):
        """(n, précédent, date) : ceux déjà publiés pour cette version, sinon les prochains."""
        e = self.etat()
        if e.get("snapshot"):
            return e["snapshot"], e.get("precedent"), e["date_snapshot"]
        d = self.dossier_fournisseur / "snapshots"
        nums = sorted(int(x.name) for x in d.iterdir() if x.is_dir() and x.name.isdigit()) if d.exists() else []
        return (nums[-1] + 1 if nums else 1), (nums[-1] if nums else None), date.today().isoformat()

    def catalogue_projete(self):
        """Catalogue tel qu'il sera publié : brouillon + snapshot/date/precedent + fichiers à empreinte.
        Renvoie (catalogue ou None, erreurs de cohérence)."""
        cat = self.catalogue_brouillon()
        if cat is None:
            return None, ["catalogue.json absent (importer un plan d'abord)"]
        n, precedent, jour = self._snapshot_courant()
        cat["snapshot"], cat["date"] = n, jour
        cat.pop("precedent", None)
        if precedent is not None:
            cat["precedent"] = precedent
        erreurs, vus = [], []

        def parcourir(categories):
            for c in categories:
                for p in c.get("produits", []):
                    vus.append(p["id"])
                    f = self.dossier / "produits" / f"{p['id']}.json"
                    if not f.exists():
                        erreurs.append(f"catalogue : produit '{p['id']}' sans fichier")
                        continue
                    fiche = _lire_json(f)
                    if fiche.get("produit", {}).get("id") != p["id"]:
                        erreurs.append(f"catalogue : produit.id différent de l'id '{p['id']}' dans {f.name}")
                    p["fichier"] = f"produits/{p['id']}/{empreinte(fiche)}.json"
                parcourir(c.get("sous_categories", []))

        parcourir(cat["categories"])
        for pid in sorted(set(self.produits_ids()) - set(vus)):
            erreurs.append(f"catalogue : produit '{pid}' absent du catalogue")
        for pid in sorted({x for x in vus if vus.count(x) > 1}):
            erreurs.append(f"catalogue : produit '{pid}' en double")
        return cat, erreurs

    def valider_catalogue(self):
        cat, erreurs = self.catalogue_projete()
        if cat is None:
            return erreurs
        return erreurs + validation.valider_schema(cat, "catalogue")

    def _ecrire_snapshot(self):
        """Écrit (sans jamais écraser) les fiches à empreinte et le catalogue du snapshot."""
        n, precedent, jour = self._snapshot_courant()
        cat, erreurs = self.catalogue_projete()
        erreurs += validation.valider_schema(cat, "catalogue")
        if erreurs:
            raise ErreurWorkflow("Catalogue invalide : " + " ; ".join(erreurs))
        base = self.dossier_fournisseur
        cible_snapshot = base / "snapshots" / str(n) / "catalogue.json"
        if cible_snapshot.exists():
            raise ErreurWorkflow(f"Le snapshot {n} existe déjà : aucune réécriture possible.")
        for pid in self.produits_ids():
            fiche = self.charger_produit(pid)[0]
            octets, h = forme_canonique(fiche), empreinte(fiche)
            cible = base / "produits" / pid / f"{h}.json"
            if cible.exists():
                if sha256(cible) != h:
                    raise ErreurWorkflow(f"Fichier publié altéré : {cible}")
                continue  # fiche identique déjà publiée : réutilisée telle quelle
            cible.parent.mkdir(parents=True, exist_ok=True)
            tmp = cible.with_name(cible.name + ".tmp")
            tmp.write_bytes(octets)
            tmp.chmod(0o444)
            os.replace(tmp, cible)
        _ecrire_json(cible_snapshot, cat)
        cible_snapshot.chmod(0o444)
        return n, precedent, jour

    # --- validations -----------------------------------------------------------------
    def valider_produit(self, pid, produit=None):
        """Schéma, sémantique, sources et rejeu des grilles. `produit` : candidat (relecture)."""
        p, meta = self.charger_produit(pid)
        p = produit if produit is not None else p
        r = validation.valider_produit(p)
        if r.ok:
            r.erreurs += plan_mod.rejouer(p, meta["tables"], self.extraits())
            erreurs_src, _ = plan_mod.verifier_sources(structure.elements(p), self.documents())
            r.erreurs += erreurs_src
        return r

    def valider_tout(self):
        return {pid: self.valider_produit(pid) for pid in self.produits_ids()}

    def _exiger_validation_auto(self):
        if not self.produits_ids():
            raise ErreurWorkflow("Aucun produit dans cette version.")
        for pid, r in self.valider_tout().items():
            if not r.ok:
                raise ErreurWorkflow(f"Produit '{pid}' : validation automatique en échec ({len(r.erreurs)} erreur(s)).")

    def restants(self, pid):
        p, meta = self.charger_produit(pid)
        if set(meta["elements"]) != set(structure.elements(p)):
            raise ErreurWorkflow(f"Produit '{pid}' : métadonnées désynchronisées.")
        return sorted(k for k, i in meta["elements"].items() if i["statut"] != "valide")

    def _exiger_relecture_complete(self):
        for pid in self.produits_ids():
            r = self.restants(pid)
            if r:
                raise ErreurWorkflow(f"Produit '{pid}' : {len(r)} élément(s) non validé(s) : " + ", ".join(r[:8]))
        if not self.catalogue_relu():
            raise ErreurWorkflow("Catalogue non relu (ou modifié depuis la relecture) : lancer 'relire'.")

    # --- cycle de statuts ------------------------------------------------------------
    def transition(self, vers, par, commentaire=""):
        e = self.etat()
        de = e["statut"]
        if vers not in TRANSITIONS[de]:
            raise ErreurWorkflow(f"Transition {de} -> {vers} interdite.")
        if not par:
            raise ErreurWorkflow("Auteur de la transition obligatoire (--par).")
        if vers == "publie":
            self._exiger_validation_auto()
            self._exiger_relecture_complete()
            erreurs = self.valider_catalogue()
            if erreurs:
                raise ErreurWorkflow("Catalogue invalide : " + " ; ".join(erreurs))
            e["snapshot"], e["precedent"], e["date_snapshot"] = self._ecrire_snapshot()
        e["statut"] = vers
        e["historique"].append({"de": de, "vers": vers, "par": par, "date": maintenant(),
                                "commentaire": commentaire})
        self._ecrire_etat(e)
        if vers == "publie":
            self._figer()

    def _fichiers(self):
        return sorted(f for f in self.dossier.rglob("*")
                      if f.is_file() and f.name not in ("etat.json", "manifest.json"))

    def _figer(self):
        manifest = {str(f.relative_to(self.dossier)): sha256(f) for f in self._fichiers()}
        _ecrire_json(self.dossier / "manifest.json", manifest)
        for f in self.dossier.rglob("*"):
            f.chmod(f.stat().st_mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))

    def verifier_integrite(self):
        """Compare les fichiers au manifest écrit à la publication. Renvoie la liste des écarts."""
        m = _lire_json(self.dossier / "manifest.json")
        ecarts = [f"modifié : {k}" for k, h in m.items()
                  if not (self.dossier / k).exists() or sha256(self.dossier / k) != h]
        ecarts += [f"ajouté : {f.relative_to(self.dossier)}" for f in self._fichiers()
                   if str(f.relative_to(self.dossier)) not in m]
        return ecarts

    # --- nouvelle version, report des validations, diff --------------------------------
    @classmethod
    def nouvelle_version(cls, racine, fournisseur, ancienne, nouvelle):
        base, neuf = cls(racine, fournisseur, ancienne), cls(racine, fournisseur, nouvelle)
        if neuf.existe():
            raise ErreurWorkflow(f"La version {nouvelle} existe déjà.")
        eb = base.etat()
        neuf.initialiser(eb["fournisseur"]["nom"], base=ancienne)
        for sous in ("sources", "extraits", "textes", "produits", "meta"):
            for f in (base.dossier / sous).glob("*"):
                shutil.copyfile(f, neuf.dossier / sous / f.name)
        for nom in ("catalogue.json", "prompt.md"):
            if (base.dossier / nom).exists():
                shutil.copyfile(base.dossier / nom, neuf.dossier / nom)
        e = neuf.etat()
        e["sources"] = eb["sources"]
        neuf._ecrire_etat(e)
        for f in neuf.dossier.rglob("*"):  # les copies d'une version figée sont en lecture seule
            f.chmod(f.stat().st_mode | stat.S_IWUSR)
        return neuf

    def reporter_validations(self, base):
        """Marque 'valide' les éléments identiques à ceux validés dans la version `base`."""
        n = 0
        for pid in set(self.produits_ids()) & set(base.produits_ids()):
            p, meta = self.charger_produit(pid)
            pb, mb = base.charger_produit(pid)
            eb = structure.elements(pb)
            for cle, el in structure.elements(p).items():
                if (cle in eb and structure.sans_source(eb[cle]) == structure.sans_source(el)
                        and mb["elements"].get(cle, {}).get("statut") == "valide"):
                    meta["elements"][cle].update(statut="valide", par="report", date=maintenant(),
                                                 note=f"Identique à la version {base.version} (validée).")
                    n += 1
            self.sauver_meta(pid, meta)
        cat, cat_base = self.catalogue_brouillon(), base.catalogue_brouillon()
        if cat is not None and cat == cat_base and base.etat().get("catalogue_relu"):
            self.marquer_catalogue_relu("report")
        return n


def diff(a, b, pid):
    """Différences élément par élément entre deux versions d'un produit."""
    ea, eb = (structure.elements(x.charger_produit(pid)[0]) for x in (a, b))
    sortie = []
    for k in sorted(set(ea) | set(eb)):
        if k not in ea:
            sortie.append(f"+ {k} (ajouté)")
        elif k not in eb:
            sortie.append(f"- {k} (supprimé)")
        elif structure.sans_source(ea[k]) != structure.sans_source(eb[k]):
            if k.startswith("tables.") and ea[k]["coordonnees"] == eb[k]["coordonnees"]:
                def plat(t):
                    return [y for x in t["valeurs"] for y in (x if isinstance(x, list) else [x])]
                n = sum(1 for u, v in zip(plat(ea[k]), plat(eb[k])) if u != v)
                sortie.append(f"~ {k} ({n} cellule(s) modifiée(s))")
            else:
                sortie.append(f"~ {k} (modifié)")
    return sortie


def verifier_snapshot(dossier_fournisseur, n):
    """Contrôle un snapshot publié : schéma, empreintes, ids. Renvoie la liste des erreurs."""
    base = Path(dossier_fournisseur)
    chem = base / "snapshots" / str(n) / "catalogue.json"
    if not chem.exists():
        return [f"snapshot {n} introuvable"]
    cat = _lire_json(chem)
    erreurs = validation.valider_schema(cat, "catalogue")
    if erreurs:
        return erreurs
    if cat["snapshot"] != n:
        erreurs.append(f"numéro de snapshot incohérent ({cat['snapshot']} dans le fichier)")

    def produits(categories):
        for c in categories:
            yield from c.get("produits", [])
            yield from produits(c.get("sous_categories", []))

    for p in produits(cat["categories"]):
        f = base / p["fichier"]
        if not f.exists():
            erreurs.append(f"{p['fichier']} : fichier introuvable")
            continue
        h = f.stem
        if sha256(f) != h:
            erreurs.append(f"{p['fichier']} : contenu différent de l'empreinte (fichier altéré ?)")
        fiche = _lire_json(f)
        if empreinte(fiche) != h:
            erreurs.append(f"{p['fichier']} : l'empreinte de la forme canonique ne correspond pas au nom")
        if fiche.get("produit", {}).get("id") != p["id"] or f.parent.name != p["id"]:
            erreurs.append(f"{p['fichier']} : id incohérent (catalogue '{p['id']}')")
    return erreurs
