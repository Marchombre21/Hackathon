# CLAUDE.md — hackathon ELCIA x 42 Lyon

## Contexte

Hackathon pour ELCIA (Brignais) : rendre les produits industriels (menuiseries, stores, fermetures) compatibles avec des configurateurs web, avec les mêmes mécanismes d'un fabricant à l'autre et les règles métier propres à chacun. Entrées chez un fabricant : Excel (grilles, plus-values), PDF/catalogues, exports ERP/PIM, savoir non documenté.

Équipe de 4, dossiers mélangés dans ce dépôt :
- `pipeline_tarifs/` : **ma partie** (Bruno). Documents fabricant → LLM → relecture humaine → JSON publiés (catalogue + un fichier par produit).
- `script_extraction_values/` : script d'extraction Excel d'origine + `Tarifs.xlsx` / `Tarifs.json` (démo). Copie identique dans `pipeline_tarifs/script_extractor_values.py`.
- `calculator_price/` (calcul du prix), `solver/`, `ui/` : autres membres. **Le calcul du prix n'est pas dans `pipeline_tarifs`.**
- `donnees/` : ancienne sortie d'une version précédente du pipeline (format obsolète), peut être supprimée.

Démo : un seul produit, fenêtre 1 vantail (OF1, page 26 du PDF `Tarif_Residence_PVC_2021_V3.pdf`), à partir de `script_extraction_values/Tarifs.json`. Présentation : 27/11/2026 au matin.

## Principe directeur

- Le LLM **décide de la structure** (variables, ids, libellés, catégories) et **transcrit les règles écrites en toutes lettres** (contraintes, lignes de prix conditionnelles) : c'est la difficulté principale.
- Le LLM **ne recopie jamais une grille** : dans le plan, une table désigne une **série** de l'extrait (`cases.prix`, `plus_values.traverse`…). Le programme recopie les nombres et vérifie chaque case (rejeu). Le LLM peut voir les valeurs (pour repérer les zones, sauts de prix) ; ça ne pose pas de problème.
- Les montants écrits dans le texte (forfait 140 €, plus-value OB 94 €) sont écrits par le LLM en `{"const": n}` avec source ; le programme vérifie que le nombre figure à la page citée, sinon alerte + confiance 0,3.
- Tout ce qui vient du LLM a une confiance ; l'humain valide en bloc ce qui est ≥ seuil (0,9) et relit un par un le reste. Rien n'est publié sans validation de chaque élément et du catalogue.
- Le programme (pas le LLM) gère : fichiers, forme canonique, sha256, nom `produits/<id>/<sha>.json`, champ `fichier` du catalogue, numéro de snapshot, immuabilité.

## Schémas

- `pipeline_tarifs/schemas/produit.schema.json`, `catalogue.schema.json` : les bons (aux dernières nouvelles). Partagés avec l'équipe : **ne pas modifier sans demander**.
- Le format du **plan** (réponse du LLM) est généré par `plan.schema_plan()` à partir de `produit.schema.json` (tables remplacées par `{id, serie, axes, hors_limites?}`, plus `relecture` et `ambiguites`).
- Champ `tests` du schéma produit : non utilisé (roadmap).

## Architecture (`pipeline_tarifs/`)

```
Excel ─script_extractor_values.py─► extrait ─┐
PDF / notes ─pypdf─► texte par page ─────────┼─► prompt.md ─► claude.ai (démo) / API (agent.py)
                                             │                    │ plan JSON
                                             └──── plan.executer ◄┘  (tout ou rien ; erreurs -> retour_plan.txt)
                                                     │ tables recopiées des séries, rejeu, sources vérifiées
                                    workflow.Espace : relecture -> publication (snapshot, sha256, figé)
```

| Module | Rôle |
|---|---|
| `script_extractor_values.py` | Script d'origine, ne pas casser `extraire(chemin, feuille, nom_ligne2) -> (extrait, alertes)`. |
| `extraction.py` | Appel du script (`SCRIPT_EXCEL`), lecture d'un extrait JSON déjà produit, texte des PDF par page, sha256. |
| `prompt.py` | Consignes + format du plan + exemple + séries de l'extrait (+ valeurs) + texte des pages. Partagé claude.ai / API. |
| `plan.py` | Format du plan, séries de l'extrait, `construire_table` (recopie), `rejouer` (case par case), `verifier_sources`, `executer`. |
| `validation.py` | Schéma (`FormatChecker`) + sémantique (ids, axes, références, cycles, contradictions imposer/interdire). |
| `structure.py` | Découpage en éléments relisables + lecture en clair des conditions/contraintes/lignes. |
| `workflow.py` | Espace versionné, import du plan, catalogue brouillon, relecture du catalogue, publication, `verifier_snapshot`, `nouvelle_version`, report des validations, `diff`. |
| `agent.py` | Mode API (tool use forcé sur le schéma du plan, 3 essais avec retour des erreurs). Testé avec un faux client seulement. |
| `cli.py` | Commandes. |
| `exemples/plan_FEN_1_V.json` | Plan d'essai écrit à la main (simule la réponse de claude.ai) pour OF1. |

## Commandes (depuis la racine du dépôt)

```
uv run python -m pipeline_tarifs preparer F V (--extrait Tarifs.json | --excel X.xlsx [--feuille …]) --pdf P.pdf [--pages 2,26,60] [--notes n.txt] [--nom-fournisseur "…"] [--sans-valeurs] [--consignes "…"]
uv run python -m pipeline_tarifs importer-plan F V --fichier reponse.md --par NOM     # .json ou réponse avec bloc ```json
uv run python -m pipeline_tarifs agent F V --par NOM          # mode API (ANTHROPIC_API_KEY, MODELE_AGENT)
uv run python -m pipeline_tarifs relire F V --par NOM [--seuil 0.9] [--produit ID]
uv run python -m pipeline_tarifs publier F V --par NOM
uv run python -m pipeline_tarifs verifier-snapshot F N
uv run python -m pipeline_tarifs valider | statut F V
uv run python -m pipeline_tarifs retirer-produit F V --produit ID --par NOM   # brouillon seulement ; un ré-import avec un autre id AJOUTE un produit
uv run python -m pipeline_tarifs nouvelle-version F V_ancienne V_nouvelle
uv run python -m pipeline_tarifs diff F V_a V_b --produit ID
```
Options globales : `--racine` (ou `PIPELINE_RACINE`, défaut `donnees`). Autres variables : `SCRIPT_EXCEL`, `DOSSIER_SCHEMAS`, `EDITOR` (édition en relecture, défaut nano).

## Arborescence des données

```
<racine>/<fournisseur>/
  <version>/   etat.json, sources/, extraits/, textes/, prompt.md, produits/<id>.json, meta/<id>.meta.json,
               catalogue.json (brouillon), corrections.jsonl, retour_plan.txt, manifest.json (à la publication)
  produits/<id>/<sha256>.json     fiches publiées (forme canonique, immuables, partagées entre snapshots)
  snapshots/<n>/catalogue.json    catalogue publié
```
Statuts de version : `brouillon` → `publie` (figé). Statut d'élément : `a_relire` / `valide`. Correction après publication = `nouvelle-version` + nouveau plan ; les éléments identiques gardent leur validation.

## Conventions

- Identifiants `^[A-Za-z0-9_]+$`. Source Excel : `document = "<fichier>#<feuille>"`, `page = 1`. Source PDF : page physique (depuis 1).
- Correction humaine refusée si elle casse la validation ou le rejeu. Corriger un prix = corriger l'Excel.
- Imports tout ou rien. Écrire en français.

## Interprétations à confirmer avec ELCIA

- Forme canonique (empreinte) : JSON compact, clés triées, `ensure_ascii=False`, UTF-8 (`workflow.forme_canonique`).
- `ligne2` de la grille = **valeur du vitrage** (p.2), sert aux plus/moins-values vitrage (p.60). Pas une plus-value.
- Zone grise p.26 (« obligatoirement en OB et déjà chiffré ») : explique les sauts de prix (L 900 H 650 = 582 > H 750 = 435). Non lisible dans le texte : le LLM la reconstruit depuis les valeurs, confiance basse.

## Roadmap (à présenter)

- Outil d'extraction exposé en serveur MCP, appelé par le LLM sur chaque feuille ; mode API avec clé.
- Interface de relecture à deux volets (élément douteux / page du PDF).
- Questionnaire guidé pour le savoir d'experts non documenté.
- Champ `tests` (cas de prix attendus) en lien avec le calculateur ; fichier d'écarts entre snapshots (`precedent`).
- `mapping` des autres mises en page Excel (le script ne lit que « L × H + plus-values ») ; OCR des pages scannées (p.15-16 sans texte).
- Tests automatisés (pytest) : aucun pour l'instant, vérifié à la main de bout en bout.

## Règles de travail pour Claude Code

- Demander avant de toucher aux schémas, à `forme_canonique` ou à l'immuabilité des publications.
- Ne jamais mettre de valeurs de grille dans un plan : toujours une série.
- Après modification, rejouer : `preparer` → `importer-plan` (exemples/plan_FEN_1_V.json) → `relire` → `publier` → `verifier-snapshot`, puis `nouvelle-version` + `importer-plan` + `publier` pour vérifier la réutilisation des empreintes. Utiliser une `--racine` jetable.
- Dépendances via `uv` ; Python ≥ 3.12.
