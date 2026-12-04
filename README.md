# Démonstrateurs ELCIA × 42 Lyon

Pendant une semaine de collaboration, l’équipe a exploré six façons de faciliter le référencement, le chiffrage et la configuration de menuiseries. La fenêtre à un vantail OF1 sert de fil conducteur. Chaque maquette possède son propre point d’entrée. Les exemples JSON permettent d’examiner les données utilisées par chaque maquette.

## Démarrage rapide

Prévoyez GNU Make, un terminal compatible POSIX, **uv** accessible depuis ce terminal et un navigateur moderne. Exécutez les commandes depuis la racine du dépôt. Le projet sélectionne **Python 3.13**. uv peut installer l’interpréteur et les dépendances lors de la première synchronisation, qui nécessite un accès réseau. Les deux environnements Python sont gérés séparément.

```sh
make help
make install
make demo-price
make demo-solver
```

Le premier exemple chiffre une fenêtre de 950 × 1 200 mm à **542,65 €**. Le second montre pourquoi 350 × 350 mm pose problème et quelles dimensions peuvent être corrigées. Pour le référencement, enchaîner `make demo-pipeline`, `make review-pipeline` et `make publish-pipeline`. Le parcours standard utilise le plan fourni et fonctionne sans compte ni appel à un LLM.

**Données de remise privée.** Les parcours métier supposent les six fichiers sous `exemples/` décrits ci-dessous. Leur diffusion reste soumise à l’accord d’ELCIA. Le PDF est volontairement ignoré par Git en attente de cet accord. Le pipeline utilise ce document pour contrôler les pages citées.

## Commandes

| Commande | Utilisation |
|---|---|
| `make` ou `make help` | Lister les commandes. |
| `make install` | Installer les deux projets uv depuis leurs verrous, Streamlit inclus. |
| `make demo-extraction` | Régénérer l’extrait dans `sorties/extraction/Tarifs.json`. |
| `make demo-pipeline` | Préparer, importer le plan et contrôler le brouillon. Une deuxième préparation demande une réinitialisation explicite. |
| `make review-pipeline` | Relire les éléments et le catalogue dans le terminal. |
| `make publish-pipeline` | Publier localement la version relue et vérifier son snapshot. |
| `make demo-price` | Calculer le tarif. Paramètres possibles, par exemple `L=1000 H=1250`. |
| `make calculator` | Choisir les dimensions et options au clavier. |
| `make demo-solver` | Examiner les corrections. Exemple de paramètres : `ARGS="900 650 OF --verbose"`. Sans `--verbose`, le script produit un rapport JSON. |
| `make app-solver` | Lancer Streamlit sur http://127.0.0.1:8501, port réglable avec `SOLVER_PORT`. |
| `make supplier-editor` | Servir l’éditeur de catalogue, URL affichée dans le terminal. |
| `make rules-editor` | Servir l’éditeur de règles, URL affichée dans le terminal. |
| `make test` | Exécuter les 40 tests de prix puis les 54 tests du solveur. |
| `make clean-demo` | Effacer les dossiers de sortie `extraction/` et `pipeline/`, **y compris relectures et publications de démo**. |

Les éditeurs utilisent le port 8000 par défaut. Pour en lancer deux simultanément, choisir par exemple `PORT=8001` pour le second. Ouvrir l’URL indiquée dans le navigateur. Les trois serveurs écoutent sur la boucle locale et s’arrêtent avec **Ctrl+C**.

## Expérimenter les six concepts

### 1. Extraire une grille fabricant

Pour éviter la ressaisie des tarifs, `make demo-extraction` lit la feuille du classeur, transforme les intersections hauteur/largeur en cases et relève les plus-values. Le témoin livré contient 166 cases et 11 lignes de plus-values. Deux alertes de baisse de prix entre hauteurs consécutives illustrent les contrôles de cohérence. L’extracteur conserve les valeurs du fabricant. Sa lecture dépend de la disposition de cette grille.

### 2. Référencer et publier un catalogue

Le fabricant fournit à la fois des tableaux et des règles en texte. `make demo-pipeline` prépare les sources et applique un plan préétabli à la grille. Le programme contrôle automatiquement les structures et recopie les valeurs. Avec `make review-pipeline`, examiner les règles, leur niveau de confiance et les ambiguïtés, puis valider le classement du produit. `make publish-pipeline` écrit la fiche et le catalogue local et vérifie leur intégrité. La relecture humaine est obligatoire. Les PDF scannés ne bénéficient pas d’OCR. [Parcours et résultats](pipeline_tarifs/README.md)

### 3. Expliquer le prix d’une fenêtre

`make demo-price` applique les règles et les options de la fiche OF1. La cote saisie peut être ramenée à la cote supérieure de la grille. Lire les lignes de prix, le total et les messages. Avec `make calculator`, refaire la simulation en saisissant les dimensions puis les options. Les résultats décrivent le tarif et les règles de cet exemple historique.

### 4. Proposer une configuration réalisable

`make demo-solver` part d’une saisie incompatible, explore des corrections et compare le nombre de changements et l’écart dimensionnel. `make app-solver` permet d’essayer un scénario et d’appliquer une suggestion. Le validateur représente sept contraintes OF1. Le budget d’évaluations peut interrompre la recherche. Le solveur ne calcule pas le devis.

### 5. Éditer un catalogue fournisseur

`make supplier-editor` ouvre un parcours de préparation de l’arborescence et des informations fournisseur. Essayer le catalogue intégré, modifier un libellé et télécharger le brouillon. Le sélecteur permet aussi d’importer un catalogue JSON. Le navigateur garde les pièces jointes en mémoire pendant la session. Le catalogue exporté contient leurs références. Conserver les fichiers associés séparément.

### 6. Éditer des règles produit

`make rules-editor` permet d’exprimer une condition et son effet avec un formulaire. Ouvrir la fiche intégrée ou importer `exemples/produits/POIGNEE_RUSTIQUE.json`, examiner le résultat et télécharger le produit. L’interface indique le niveau de prise en charge des opérations. Certaines sont des propositions ou relèvent uniquement du schéma. L’export doit être relu avant une éventuelle utilisation dans un autre moteur.

## Organisation et résultats

| Chemin | Contenu |
|---|---|
| `exemples/tarifs/` | `Tarifs.xlsx`, son témoin `Tarifs.json`, `plan_FEN_1_V.json` et `Tarif_Residence_PVC_2021_V3.pdf` (76 pages). |
| `exemples/produits/` | Fiche historique `OF1.json` commune au calculateur et au solveur, et `POIGNEE_RUSTIQUE.json` pour l’éditeur. |
| `script_extraction_values/` | Extracteur Excel autonome. |
| `pipeline_tarifs/` | CLI de référencement, schémas produit et catalogue, documentation détaillée. |
| `calculator_price/`, `solver/` | Moteur tarifaire, recherche de configurations, interfaces et tests correspondants. |
| `ui/` | Deux pages HTML autonomes. |
| `sorties/` | Résultats des commandes d’extraction et de référencement, ignorés par Git. Les téléchargements des éditeurs vont dans le dossier choisi par le navigateur. |

Le pipeline publie sa propre fiche. Les démos de prix et de réparation utilisent la référence OF1 historique. Une intégration générale des moteurs, des validations et des éditeurs reste une perspective.
