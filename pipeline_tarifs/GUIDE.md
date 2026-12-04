# Guide du pipeline — étape par étape

Le parcours standard applique un plan enregistré aux documents du fabricant, puis publie un catalogue et une fiche JSON par produit après relecture. Ce guide détaille les sous-commandes et la variante qui utilise un modèle de langage.

Le LLM **décide** : structure, ids, libellés, catégories, et surtout la transcription des règles écrites en toutes lettres.
Le programme **recopie et vérifie** : les nombres des grilles, les sources, les fichiers, les empreintes, les numéros de snapshot.

Toutes les commandes se lancent **depuis la racine du dépôt**.

---

## 0. Dossier de données

```bash
export PIPELINE_RACINE=sorties/pipeline
```

- Indique **où le pipeline écrit ses données** (versions, snapshots, fiches publiées). Par défaut : `donnees/`. Le code (`pipeline_tarifs/`) n'est jamais dedans.
- L'`export` ne vaut que pour le terminal courant. Dans un nouveau terminal, il faut le refaire, ou ajouter `--racine sorties/pipeline` juste après `pipeline_tarifs` dans chaque commande.

Pour effacer les résultats de démonstration et la relecture, utiliser `make clean-demo`.

```
Elcia/
  pipeline_tarifs/     le code
  sorties/pipeline/        créé par le pipeline
    RESIDENCE_PVC/
      v1/              espace de travail (brouillon, puis figé à la publication)
      produits/        fiches publiées : produits/<id>/<sha256>.json
      snapshots/       catalogues publiés : snapshots/<n>/catalogue.json
```

---

## 1. `preparer` : rassembler les sources et écrire le prompt

```bash
uv run --locked python -m pipeline_tarifs preparer RESIDENCE_PVC v1 \
    --extrait exemples/tarifs/Tarifs.json \
    --pdf exemples/tarifs/Tarif_Residence_PVC_2021_V3.pdf --pages 2,26,60 --nom-fournisseur "Résidence PVC" \
    --consignes "Ne référencer que la fenêtre 1 vantail de la feuille Excel (grille p.26)…"
```

Le `\` en fin de ligne veut dire que la commande continue à la ligne suivante.

| Élément | Rôle |
|---|---|
| `uv run` | Lance la commande dans l'environnement Python du projet (dépendances installées). |
| `python -m pipeline_tarifs` | Exécute le dossier `pipeline_tarifs/` comme programme (`__main__.py` → `cli.py`). |
| `preparer` | La sous-commande : étape 1. |
| `RESIDENCE_PVC` | Id du fournisseur → dossier `sorties/pipeline/RESIDENCE_PVC/` et `fournisseur.id` du catalogue. Lettres, chiffres, `_`. |
| `v1` | Nom de l'**espace de travail** → `sorties/pipeline/RESIDENCE_PVC/v1/`. Ce n'est pas le numéro de snapshot (attribué à la publication). |
| `--extrait Tarifs.json` | Sortie déjà produite par le script d'extraction Excel. Copiée dans `v1/sources/` (preuve) et `v1/extraits/Tarifs.json`. Le nom `Tarifs` vient du champ `source` du JSON (`Tarifs.xlsx`) : c'est ce que le LLM met dans `"extrait": "Tarifs"`. |
| `--excel X.xlsx` | Variante : lance le script lui-même (avec `--feuille`, `--nom-ligne2`). Il faut l'une des deux options. |
| `--pdf …` | Tarif papier. Copié dans `sources/`, texte lu page par page dans `v1/textes/` (environ 40 s pour 76 pages). Ce texte sert à vérifier les sources et à afficher une page pendant la relecture. Répétable. |
| `--pages 2,26,60` | Seules ces pages vont dans le prompt. `preparer` écrit aussi `v1/a_joindre_<pdf>_p….pdf`, qui ne contient que ces pages, et précise dans le prompt de citer les **numéros d'origine** (dans l'extrait, la page 26 devient la page 2). Le texte des 76 pages reste stocké : une page citée hors de cette liste est quand même vérifiée. |
| `--nom-fournisseur "…"` | Nom lisible → `fournisseur.nom` du catalogue. Par défaut : l'id. |
| `--consignes "…"` | Texte libre ajouté au prompt (ex. limiter le périmètre à un produit). |
| `--notes fichier.txt` | (facultatif) Notes d'expert, traitées comme un document d'une page, citables comme source. |
| `--sans-valeurs` | (facultatif) N'envoie que la forme des séries (cotes, nombre de cases), pas les prix. Le LLM ne peut alors plus repérer la zone grise par les sauts de prix. |

**Produit** dans `v1/` : `etat.json`, `sources/`, `extraits/`, `textes/`, `a_joindre_….pdf`, **`prompt.md`**.

Relancer `preparer` sur la même version ne duplique rien : les sources sont reconnues par leur sha256, et le prompt est réécrit. Seule exception : une version publiée est figée, et `preparer` refuse.

---

## 2. Choix du plan

La démo Make utilise `exemples/tarifs/plan_FEN_1_V.json`. Les étapes ci-dessous décrivent la variante manuelle sur un document autorisé. Le mode API utilise la sous-commande `agent` après préparation, avec `ANTHROPIC_API_KEY` et éventuellement `MODELE_AGENT`.

### Variante claude.ai

1. Nouvelle conversation.
2. Joindre `v1/a_joindre_….pdf`.
3. Coller le contenu de `v1/prompt.md`.
4. Enregistrer la réponse, par exemple dans `sorties/pipeline/RESIDENCE_PVC/v1/reponse.json`. L'emplacement est libre, mais pas dans `pipeline_tarifs/`.
   - `.json` ou `.md`, peu importe : le programme accepte du JSON brut ou une réponse contenant un bloc ` ```json … ``` `.
   - Si la réponse contient du texte autour **sans** bloc ` ```json `, ne copier que le JSON (bouton « copier » du bloc de code).

La réponse est un **plan** : variables, tables (désignées par série, jamais de valeurs), lignes de prix, contraintes, conditions, catégorie, et pour chaque élément une confiance et une note (`relecture`), plus des questions ouvertes (`ambiguites`).

---

## 3. `importer-plan` : exécuter le plan (tout ou rien)

```bash
uv run --locked python -m pipeline_tarifs importer-plan RESIDENCE_PVC v1 \
    --fichier exemples/tarifs/plan_FEN_1_V.json --par demo
```

1. **Lecture et contrôle du plan** : format, ids, aucune valeur dans les tables, catégorie, extrait et séries existants.
2. **Construction de la fiche** : chaque table désigne une série (`cases.prix`, `plus_values.traverse`…). Le programme **recopie lui-même** les nombres depuis l'extrait, puis les **revérifie case par case** (rejeu). Variables, conditions, lignes de prix et contraintes sont reprises du plan.
3. **Validation automatique** :
   - schéma `produit.schema.json` ;
   - sémantique : variables et options référencées existantes, pas de cycle, pas de contradiction imposer/interdire ;
   - sources : document et page existants ;
   - **chaque nombre écrit par le LLM figure dans le texte de la page citée**. Sinon, alerte et confiance ramenée à 0,3.
4. **Écriture** dans `v1/` :
   - `produits/<id>.json` : la fiche de travail ;
   - `meta/<id>.meta.json` : confiance, note, statut `a_relire` par élément, lien table → série ;
   - `catalogue.json` : brouillon ;
   - copie de la réponse dans `sources/`.

En cas de rejet du plan, le programme conserve le brouillon et écrit le diagnostic dans `v1/retour_plan.txt`. Il suffit de le recoller dans la même conversation claude.ai, puis de relancer l'import.

Message affiché, par exemple : `19 éléments, dont 7 à relire en détail (confiance < 0.9 ou alerte), 2 ambiguïté(s)`.

> **Piège** : si le LLM change l'id du produit d'un import à l'autre, le nouvel import **ajoute** un produit au lieu de remplacer l'ancien. Retirer l'ancien :
> ```bash
> uv run --locked python -m pipeline_tarifs retirer-produit RESIDENCE_PVC v1 --produit ANCIEN_ID --par relecteur
> ```

---

## 4. `relire` : relecture humaine dans le terminal

```bash
uv run --locked python -m pipeline_tarifs relire RESIDENCE_PVC v1 --par relecteur
```

1. Affiche le résultat de la validation automatique et les **questions ouvertes** du LLM (à poser au fabricant).
2. Propose de **valider en bloc** les éléments où le LLM est confiant (≥ seuil) et sans alerte.
3. Présente les autres **un par un**, du moins sûr au plus sûr :
   - confiance, note du LLM, alertes, source (document + page) ;
   - **lecture en clair** (« SI largeur > 800 ET hauteur ≤ 650 ALORS IMPOSER ouverture = oscillo_battant ») puis le JSON ;
   - pour une table : série recopiée, cotes, nombre de cases, cases vides.

| Touche | Action |
|---|---|
| `v` | Valider. |
| `e` | Éditer le JSON (nano ; `Ctrl+O`, `Entrée`, `Ctrl+X`). La modification est revalidée : refusée si elle casse le schéma, les références ou le **rejeu**. Un prix de grille ne se corrige donc pas ici, mais dans l'Excel. Acceptée → `valide`, origine `humain`, inscrite dans `corrections.jsonl` (avant/après). |
| `s` | Supprimer (contraintes, lignes de prix, conditions). Revalidé et journalisé. |
| `t` | Afficher le texte de la page source. |
| `p` | Passer (reste à relire). |
| `q` | Quitter. Ce qui est validé est conservé ; relancer `relire` reprend là où on s'était arrêté. |

4. À la fin, le **catalogue** (catégories, rangement) est présenté à son tour : `v` / `e` / `p`.

Pour examiner une règle incertaine du plan fourni, afficher sa page source avec `t` avant de décider de la valider.

---

## 5. `publier` : figer et produire les JSON finaux

```bash
uv run --locked python -m pipeline_tarifs publier RESIDENCE_PVC v1 --par relecteur
```

1. **Contrôles** (refus si un seul échoue) : validation automatique, **tous les éléments validés**, catalogue relu et pas modifié depuis, catalogue conforme à `catalogue.schema.json`.
2. **Fiche produit** :
   - mise en **forme canonique** (voir plus bas), puis calcul de son **sha256** ;
   - écrite dans `produits/<id>/<sha256>.json`, en lecture seule ;
   - le nom du fichier *est* l'empreinte du contenu ;
   - une fiche identique déjà publiée est réutilisée, pas réécrite.
3. **Catalogue** :
   - numéro de snapshot suivant (1, 2, 3…), date du jour, `precedent` ;
   - champ `fichier` de chaque produit = `produits/<id>/<sha256>.json` ;
   - écrit dans `snapshots/<n>/catalogue.json`, en lecture seule, jamais écrasé.
4. **Gel de la version** :
   - `v1/manifest.json` (sha256 de chaque fichier de travail) ;
   - tout `v1/` en lecture seule ;
   - statut `publie` dans `etat.json`, avec auteur et date.

Fichiers à transmettre à l'équipe : `snapshots/<n>/catalogue.json` + les `produits/<id>/<sha256>.json` qu'il référence.

---

## 6. `verifier-snapshot` : contrôler une publication

```bash
uv run --locked python -m pipeline_tarifs verifier-snapshot RESIDENCE_PVC 1
```

Lecture seule. Elle vérifie :
- le catalogue (schéma, numéro) ;
- pour chaque produit :
  - le fichier existe ;
  - le sha256 du fichier égale son nom ;
  - le sha256 de sa forme canonique égale son nom ;
  - les ids sont cohérents (fiche, dossier, catalogue).

« OK » signifie que le catalogue pointe vers des fiches intactes. Le configurateur ou le calculateur peut refaire ce contrôle avant de charger un snapshot.

---

## 7. Corriger après publication

```bash
uv run --locked python -m pipeline_tarifs nouvelle-version RESIDENCE_PVC v1 v2   # copie de v1, modifiable
# … importer-plan / relire sur v2 …
uv run --locked python -m pipeline_tarifs publier RESIDENCE_PVC v2 --par relecteur   # snapshot 2, "precedent": 1
uv run --locked python -m pipeline_tarifs diff RESIDENCE_PVC v1 v2 --produit OF1  # différences élément par élément
```

Les éléments identiques à ceux validés dans la version de base gardent leur validation, et une fiche inchangée garde la même empreinte : le même fichier est réutilisé.

Autres commandes : `statut F V` (avancement de la relecture, historique), `valider F V` (validation automatique seule).

---

## Notions

**Série** : une colonne de l'extrait du script Excel. `cases.<champ>` a 2 dimensions (l, h), par exemple `cases.prix` ou `cases.ligne2` (valeur du vitrage). `plus_values.<champ>` a 1 dimension (l), par exemple `plus_values.traverse`. Le LLM désigne une série, le programme recopie.

**Rejeu** : reconstruction de chaque table à partir de sa série, puis comparaison case par case avec la fiche. Il garantit qu'aucun prix de grille n'a été modifié, ni par le LLM ni à la main.

**Confiance** : note de 0 à 1 que le LLM donne à chaque élément. Elle décide de ce qui est proposé en bloc (≥ 0,9) et de ce qui est relu un par un. Le programme l'abaisse à 0,3 quand un nombre écrit par le LLM est absent de la page citée.

**Forme canonique** — Le pipeline sérialise chaque fiche en JSON compact, avec les clés triées et les caractères accentués en UTF-8. Il calcule ensuite son empreinte SHA-256. Deux fiches identiques ainsi sérialisées partagent le même fichier publié.

**Version et snapshot** : une **version** (`v1`, `v2`…) est un espace de travail : un brouillon qu'on prépare, importe, relit, puis fige. Un **snapshot** (1, 2, 3…) est une publication : le champ `snapshot` du catalogue, entier croissant imposé par `catalogue.schema.json`. Une version abandonnée ne devient jamais un snapshot. L'identité exacte du contenu est portée par le sha256 de chaque fiche (champ `fichier`), pas par le numéro de snapshot.

