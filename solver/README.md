# Démonstrateur OF1

La fenêtre OF1 comprend une ouverture à la française de série. L’oscillo-battant est une option supplémentaire, obligatoire dans certaines plages de dimensions.

| Code dans le JSON et la CLI | Équipement |
|---|---|
| `OF` | Ouverture à la française de série |
| `OB1` | Ouverture à la française avec option oscillo-battant |

Depuis le dossier `solver`, lancez l’interface avec `make app`. Dans la barre latérale, **Scénario de démonstration** présente des exemples prêts à analyser. **Configuration personnalisée** permet de modifier les dimensions et les options. La case **Oscillo-battant** commande l’option. Lorsqu’elle est obligatoire, une suggestion peut proposer **Ajouter l'option oscillo-battant**. Le bouton **Appliquer cette suggestion** ouvre la configuration personnalisée avec les valeurs corrigées et relance la validation.

La CLI produit du JSON par défaut. Utilisez `--verbose` pour afficher un rapport lisible avec les libellés d’ouverture et les modifications proposées.

```sh
make demo ARGS="900 650 OF --verbose"
make test
```
