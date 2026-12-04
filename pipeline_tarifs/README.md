# Du tarif au catalogue relu

Après `make install`, exécuter depuis la racine du dépôt :

1. `make demo-pipeline` lit l’extrait Excel de 166 cases et le tarif Résidence PVC. Il prépare le texte des sources, un prompt et un extrait PDF, puis importe le plan enregistré. Le brouillon contient OF1. Le scénario comporte 19 éléments, dont sept à relire en détail, et deux ambiguïtés signalées. Le contrôle automatique avertit qu’une table de vitrage est inutilisée.
2. `make review-pipeline` propose une validation groupée des éléments de confiance élevée. Pour les autres, consulter la page source avec **t**, valider avec **v** ou interrompre avec **q**. La commande peut reprendre la relecture. Valider aussi le catalogue.
3. `make publish-pipeline` publie sur disque et vérifie le snapshot 1. Une relecture incomplète bloque la publication.

Sous `sorties/pipeline/RESIDENCE_PVC/`, le dossier `v1/` contient les sources, le brouillon et les traces de relecture. Le catalogue publié se trouve dans `snapshots/1/catalogue.json` et référence une fiche sous `produits/OF1/<empreinte>.json`. Une version publiée est figée.

Le PDF de 76 pages est fourni sous réserve d’autorisation. Le plan cite la page 26 pour le produit. Les pages 15 et 16 n’ont pas de texte exploitable lors de l’extraction. Le plan fourni permet de rejouer le scénario sans service externe. Le mode API facultatif transmet le prompt au fournisseur du modèle et requiert une clé et un modèle accessible. Réserver ce mode aux documents dont cet usage est autorisé.

[Guide technique](GUIDE.md) · [Accueil et nettoyage des démos](../README.md)
