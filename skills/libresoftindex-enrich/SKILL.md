---
name: libresoftindex-enrich
description: Complete the missing fields of a LibreSoft Index software sheet (description, website, repository, license, tags) by searching the web, with a source and evidence for each value. Use it when asked to enrich or complete a sheet of data/candidates/.
---

# Enrichir une fiche LibreSoft Index

Ce skill complète l'étape B du collecteur (`libresoftindex-collector`) pour une fiche qui existe déjà et dont certains champs manquent. Il est utilisé par l'agent `enricher`, lancé par `scripts/enrich.py`.

## Méthode

1. **Identifier le logiciel.** Partir du nom, du site, du dépôt et des sources déjà dans la fiche. Les URL des sources (F-Droid, SILL, Wikidata, Framalibre…) donnent souvent un site ou un dépôt fiable : les lire en premier.
2. **Chercher le site officiel et le dépôt.** Recherche web `"<nom>" open source`, puis `"<nom>" github` ou `gitlab`. Préférer le site du projet à une page d'annuaire. Le dépôt est celui du projet lui-même, pas d'un fork ni d'un miroir.
3. **Lire la licence dans le dépôt.** Ouvrir la page du dépôt ou le fichier `LICENSE` / `COPYING` : la `source` de la licence doit être sur l'hôte du dépôt ou du site de la fiche (le script rejette sinon). Convertir en identifiant SPDX (`GPL-3.0-or-later`, `MIT`…). Licence double : retenir l'expression SPDX telle que le dépôt la déclare. Licence propriétaire, « source available » ou non précisée : ne pas renseigner `license.spdx` et le dire dans `notes`.
4. **Décrire.** 1 à 3 phrases factuelles tirées de la page du projet : ce que fait le logiciel, pour qui, sur quoi il tourne. Aucune formule publicitaire.
5. **Classer.** `tags.type` (forme du logiciel) et `tags.category` (usage) parmi les listes données dans la demande ; `tags.subcategory` si une valeur correspond clairement. Aucune valeur ne convient : laisser le champ non résolu.
6. **Recouper.** Si deux sources se contredisent (licence, dépôt), ne pas trancher : le signaler dans `notes`.

## Ce qu'une preuve doit être

- `source` : l'URL exacte de la page lue (pas la page d'accueil d'un moteur de recherche).
- `evidence` : une phrase courte qui justifie la valeur (« LICENSE : GNU GPL version 3 », « le site se présente comme… »).

## Interdits

- Compléter de mémoire, deviner une URL, construire un lien sans l'avoir ouvert.
- Écrire dans un fichier ou lancer une commande : la réponse JSON est seule vérifiée et appliquée par le script.
- Remplacer une valeur déjà présente dans la fiche.
