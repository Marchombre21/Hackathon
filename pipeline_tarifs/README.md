# pipeline_tarifs — démo

Documents fabricant → LLM (claude.ai) → relecture humaine → `catalogue.json` + une fiche par produit.

```bash
# Toutes les commandes se lancent depuis la racine du dépôt (Elcia/).

# 0a. dossier où le pipeline écrit ses données (défaut : donnees/). Le code n'est jamais dedans.
export PIPELINE_RACINE=donnees_demo

# 0b. (facultatif) repartir de zéro : supprime UNIQUEMENT ce dossier de données.
#     chmod d'abord, car une version publiée est en lecture seule.
chmod -R u+w donnees_demo 2>/dev/null; rm -rf donnees_demo

# 1. préparer : extrait Excel + PDF -> donnees_demo/RESIDENCE_PVC/v1/prompt.md
uv run python -m pipeline_tarifs preparer RESIDENCE_PVC v1 \
    --extrait script_extraction_values/Tarifs.json \
    --pdf Tarif_Residence_PVC_2021_V3.pdf --pages 2,26,60 --nom-fournisseur "Résidence PVC" \
    --consignes "Ne traiter que le produit de la feuille Excel (ouvrant à la française 1 vantail, p.26)."

#    Avec --pages, preparer écrit aussi v1/a_joindre_<pdf>_p2-26-60.pdf (ces 3 pages seulement)
#    et prévient Claude, dans le prompt, de citer les numéros de page d'origine.

# 2. claude.ai : nouvelle conversation, joindre a_joindre_….pdf, coller prompt.md.
#    Enregistrer la réponse dans reponse.md, puis :
uv run python -m pipeline_tarifs importer-plan RESIDENCE_PVC v1 --fichier reponse.md --par claude_ai
#    Si refus : coller donnees_demo/RESIDENCE_PVC/v1/retour_plan.txt dans la même conversation, recommencer.
#    (secours : --fichier pipeline_tarifs/exemples/plan_FEN_1_V.json)

# 3. relecture : validation en bloc de ce qui est sûr, puis un par un ce qui est douteux
#    ([t] affiche le texte de la page source, [e] édite, [s] supprime une règle)
uv run python -m pipeline_tarifs relire RESIDENCE_PVC v1 --par bruno

# 4. publication : fiches à empreinte sha256 + snapshot du catalogue, version figée
uv run python -m pipeline_tarifs publier RESIDENCE_PVC v1 --par bruno
uv run python -m pipeline_tarifs verifier-snapshot RESIDENCE_PVC 1
```

Points à montrer :
- le plan ne contient aucune grille : `"serie": "cases.prix"` → le programme recopie 166 cases et les vérifie (rejeu) ;
- montant inventé ou mal recopié (`94` → `95`) → alerte « absent du texte de la p.26 », confiance 0,3 ;
- modifier un prix en relecture → refusé par le rejeu ;
- règle déduite (zone grise OB) : confiance 0,4, lecture en clair, page source à côté ;
- `nouvelle-version` + même plan → validations reportées, même fichier `produits/OF1/<sha>.json` réutilisé.

Le premier `preparer` prend environ 40 s : il lit le texte des 76 pages du PDF.
