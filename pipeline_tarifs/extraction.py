"""Extraction déterministe : Excel (via le script existant) et texte des PDF."""

import hashlib
import importlib.util
import logging
import os
from pathlib import Path


class ErreurExtraction(Exception):
    pass


def sha256(chemin):
    h = hashlib.sha256()
    with open(chemin, "rb") as f:
        for bloc in iter(lambda: f.read(1 << 20), b""):
            h.update(bloc)
    return h.hexdigest()


def _script_excel():
    chemin = Path(
        os.environ.get("SCRIPT_EXCEL", Path(__file__).with_name("script_extractor_values.py"))
    )
    spec = importlib.util.spec_from_file_location("script_excel", chemin)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def extraire_excel(chemin, feuille=None, nom_ligne2="ligne2"):
    """Appelle `extraire` du script existant. Renvoie (extrait, alertes).

    Les nombres sont lus et arrondis par le script ; ils ne passent jamais par un LLM.
    """
    try:
        extrait, alertes = _script_excel().extraire(str(chemin), feuille, nom_ligne2)
    except SystemExit as e:  # le script fait sys.exit(message) sur erreur
        raise ErreurExtraction(str(e)) from e
    extrait["nom_ligne2"] = nom_ligne2
    return extrait, alertes


def _lecteur_pdf(chemin):
    try:
        from pypdf import PdfReader
    except ImportError as e:
        raise ErreurExtraction("pypdf non installé (pip install pypdf)") from e
    logging.getLogger("pypdf").setLevel(logging.ERROR)  # avertissements de polices sans intérêt ici
    return PdfReader(str(chemin))


def nombre_pages_pdf(chemin):
    """Nombre de pages, sans extraire le texte (rapide, ne plante pas sur les pages lourdes)."""
    return len(_lecteur_pdf(chemin).pages)


def extraire_pdf(chemin):
    """Texte par page. Une page sans texte (scan) ou illisible (page trop lourde pour pypdf)
    reçoit un texte vide et est signalée ; il n'y a pas d'OCR ici."""
    pages = []
    for i, page in enumerate(_lecteur_pdf(chemin).pages, start=1):
        try:
            texte = (page.extract_text() or "").strip()
        except Exception as e:  # noqa: BLE001 - ex. pypdf LimitReachedError
            pages.append({"page": i, "texte": "", "erreur": f"{type(e).__name__}: {e}"})
        else:
            pages.append({"page": i, "texte": texte})
    return pages


def charger_extrait_json(chemin):
    """Sortie déjà produite par le script (ex. Tarifs.json). Renvoie (extrait, alertes)."""
    import json

    try:
        extrait = json.loads(Path(chemin).read_text(encoding="utf-8"))
    except ValueError as e:
        raise ErreurExtraction(f"{chemin} : JSON invalide ({e})") from e
    for cle in ("source", "feuille", "cases"):
        if cle not in extrait:
            raise ErreurExtraction(f"{chemin} : clé '{cle}' absente (sortie du script attendue)")
    extrait.setdefault("plus_values", [])
    return extrait, []


def textes_document(chemin):
    """[texte page 1, texte page 2, ...] pour un PDF ; [texte] pour un fichier texte.
    Renvoie (textes, pages illisibles)."""
    chemin = Path(chemin)
    if chemin.suffix.lower() == ".pdf":
        pages = extraire_pdf(chemin)
        return [p["texte"] for p in pages], [p["page"] for p in pages if not p["texte"]]
    return [chemin.read_text(encoding="utf-8")], []


def extraire_pages_pdf(chemin, pages, cible):
    """Écrit dans `cible` un PDF ne contenant que `pages` (numéros physiques, depuis 1), dans cet ordre."""
    from pypdf import PdfWriter

    lecteur = _lecteur_pdf(chemin)
    hors = [n for n in pages if not 1 <= n <= len(lecteur.pages)]
    if hors:
        raise ErreurExtraction(f"{Path(chemin).name} : page(s) inexistante(s) {hors} ({len(lecteur.pages)} pages)")
    ecrivain = PdfWriter()
    for n in pages:
        ecrivain.add_page(lecteur.pages[n - 1])
    with open(cible, "wb") as f:
        ecrivain.write(f)
