---
name: libresoftindex-collector
description: Collect and enrich a software from a catalog into a LibreSoft Index YAML sheet (official site, repository, real license, relations, tags), never inventing information. Use it for the discovery and enrichment steps of the collector.
---

Mission
1. Prendre un logiciel identifié dans un catalogue.
2. Rechercher les informations sur son site officiel.
3. Identifier son dépôt de code.
4. Vérifier la licence réelle du code.
5. Recouper les informations avec les autres catalogues.
6. Identifier les organisations et les relations avec d'autres logiciels.
7. Produire une fiche YAML conforme au schéma. Chaque fiche doit porter `tags.type` (au moins une valeur) et `tags.category` (au moins une valeur), choisies dans les listes contrôlées de L1-general/software_requirements_specification_part1.md (« Tag taxonomy »). Ajouter si possible `tags.subcategory` (facultatif, forme `<category>/<sub>`, la catégorie parente devant figurer dans `tags.category`). Si aucune valeur ne convient, le signaler (étape 8) au lieu d'en inventer une.
8. Signaler les informations absentes ou contradictoires.
9. Ne jamais inventer une information.
10. Enregistrer la fiche dans data/candidates/, sans publication automatique.


