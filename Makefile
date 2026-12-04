.DEFAULT_GOAL := help
PY = uv run --locked python -B
PIPE = $(PY) -m pipeline_tarifs --racine sorties/pipeline
DEMO = RESIDENCE_PVC v1
TARIFS = exemples/tarifs
L ?= 950
H ?= 1200
ARGS ?= 350 350 OF --verbose
PORT ?= 8000
SOLVER_PORT ?= 8501

.PHONY: help install demo-extraction demo-pipeline review-pipeline publish-pipeline demo-price calculator demo-solver app-solver supplier-editor rules-editor test clean-demo
help: ## Afficher les commandes
	@awk -F ':.*## ' '/^[a-z-]+:.*## / {printf "  %-20s %s\n", $$1, $$2}' $(firstword $(MAKEFILE_LIST))

install: ## Installer les deux environnements verrouillés
	uv sync --locked
	$(MAKE) -C solver setup

demo-extraction: ## Extraire le classeur sous sorties/extraction
	mkdir -p sorties/extraction
	$(PY) script_extraction_values/script_extractor_values.py $(TARIFS)/Tarifs.xlsx sorties/extraction/Tarifs.json

demo-pipeline: ## Préparer et contrôler le brouillon de démonstration
	@mkdir -p sorties
	@mkdir sorties/pipeline || { echo "Espace pipeline déjà présent ou inaccessible. Reprenez avec review-pipeline ou réinitialisez avec clean-demo." >&2; exit 1; }
	$(PIPE) preparer $(DEMO) --extrait $(TARIFS)/Tarifs.json --pdf $(TARIFS)/Tarif_Residence_PVC_2021_V3.pdf --pages 2,26,60 --nom-fournisseur "Résidence PVC"
	$(PIPE) importer-plan $(DEMO) --fichier $(TARIFS)/plan_FEN_1_V.json --par demo
	$(PIPE) valider $(DEMO)

review-pipeline: ## Relire les éléments et le catalogue dans le terminal
	$(PIPE) relire $(DEMO) --par relecteur

publish-pipeline: ## Publier la démo relue et vérifier son snapshot
	$(PIPE) publier $(DEMO) --par relecteur
	$(PIPE) verifier-snapshot RESIDENCE_PVC "$$($(PY) -c 'import json; print(json.load(open("sorties/pipeline/RESIDENCE_PVC/v1/etat.json"))["snapshot"])')"

demo-price: ## Calculer le tarif pour L et H en millimètres
	$(PY) calculator_price/price_calcul.py exemples/produits/OF1.json L="$(L)" H="$(H)"

calculator: ## Saisir une configuration et calculer son prix
	$(PY) calculator_price/calculator.py

demo-solver: ## Chercher des réparations pour les paramètres ARGS
	$(MAKE) -C solver demo ARGS="$(ARGS)"

app-solver: ## Ouvrir le solveur Streamlit sur SOLVER_PORT
	$(MAKE) -C solver app PORT="$(SOLVER_PORT)"

supplier-editor: ## Servir l’éditeur de catalogue sur PORT
	@echo "http://127.0.0.1:$(PORT)/editeur_fournisseur.html — arrêt par Ctrl+C"
	$(PY) -m http.server "$(PORT)" --bind 127.0.0.1 --directory ui

rules-editor: ## Servir l’éditeur de règles sur PORT
	@echo "http://127.0.0.1:$(PORT)/editeur_regles.html — arrêt par Ctrl+C"
	$(PY) -m http.server "$(PORT)" --bind 127.0.0.1 --directory ui

test: ## Exécuter les tests du calculateur et du solveur
	$(PY) calculator_price/calculator_test.py
	$(MAKE) -C solver test

clean-demo: ## Effacer les résultats d’extraction et de pipeline de démonstration
	@test ! -L sorties && test ! -L sorties/pipeline && test ! -L sorties/extraction
	@if test -d sorties/pipeline; then chmod -R u+w sorties/pipeline; fi
	rm -rf -- sorties/pipeline sorties/extraction
