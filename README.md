

# Présentation

[LibreSoft Index](https://libresoftindex.miraheze.org/wiki/Accueil) a pour ambition de référencer les logiciels open source existants, quels que soient leur origine et leur domaine d'application, et de les organiser selon une classification permettant d'identifier facilement les solutions disponibles et leurs alternatives.

L'objectif est notamment de limiter la multiplication de projets faisant double emploi, souvent créée par un manque de visibilité sur les solutions déjà existantes. La promotion et la visibilité des logiciels de niche ont toujours été difficiles à obtenir. L'essor de l'intelligence artificielle, en facilitant considérablement la création de nouveaux logiciels, accentue encore ce phénomène et rend plus difficile la visibilité des projets existants.

Le périmètre de LibreSoft Index couvre l'ensemble des logiciels open source, indépendamment de leur licence (parmi les licences reconnues comme open source) ou de leur domaine d'application (professionnel ou personnel, serveur, client lourd, client léger, système d'exploitation, driver, firmware... ). Une ouverture est laissé au projet open-hardware.


An open, collaborative index of open source software, projects, organizations and their relationships.
(Open Source) (Community-driven) (Independent) (International)

Cela laisse la porte ouverte à une encyclopédie, un catalogue, un moteur de recherche, une API ou une cartographie des logiciels.


# Agents


1. Étape A — Découverte

L'agent parcourt les catalogues et construit une liste de logiciels candidats au format YAML

```YAML
candidates:
  - name: Home Assistant
    catalog: Framalibre
    url: https://example.org/software/home-assistant
    status: discovered

  - name: Zigbee2MQTT
    catalog: Wikidata
    status: discovered
```

2. Étape B — Enrichissement

Pour chaque candidat, l'agent recherche les informations détaillées, vérifie les sources, puis produit une fiche YAML.

Chaque fiche doit comporter des tags sur deux axes obligatoires, avec au moins une valeur chacun :

- `tags.type` : bureau (client lourd avec GUI), application web, CLI, smartphone, serveur, embarqué, système d'exploitation, driver, firmware, hardware, bibliothèque/framework, extension/plugin ;
- `tags.category` : jeux, messagerie, bureautique, cartographie, domotique, multimédia, développement, sécurité, réseau, administration système, données/science/IA, graphisme/CAO, éducation, santé, gestion d'entreprise, web, stockage, utilitaires.

Un sous-tag facultatif `tags.subcategory` (forme `<category>/<sub>`, par exemple `games/puzzle` ou `security/password-manager`) précise la catégorie.

Les identifiants exacts et les libellés sont dans `L1-general/software_requirements_specification_part1.md` (« Tag taxonomy ») ; le contrôle est porté par `schemas/software.schema.yaml`.

Cela évite de refaire une recherche complète pour chaque catalogue et permet de dédupliquer les logiciels avant d'engager du temps de recherche.


# Architecture



# Scripts de collecte par source

Chaque catalogue a son script `scripts/source_<catalogue>.py` qui crée les fiches YAML dans `data/candidates/` (une fiche par logiciel, `sources:` avec l'URL complète de l'entrée du catalogue). Une fiche déjà présente pour le même logiciel (même dépôt, même site ou même URL de catalogue) est complétée, jamais écrasée.

```
python3 scripts/source_fdroid.py --limit 20             # simulation (défaut) : rien n'est écrit
python3 scripts/source_fdroid.py --apply                 # écrit toutes les fiches
```

Options communes : `--limit N`, `--out DOSSIER`, `--apply` (sans lui : simulation, rien n'est écrit), `--show` (affiche le YAML en simulation).

| Script | Accès | État |
|---|---|---|
| `source_fdroid.py` | index F-Droid (`index-v2.json`) | testé |
| `source_sill.py` | `https://code.gouv.fr/sill/api/sill.json` | testé |
| `source_framalibre.py` | sitemap + pages des notices | testé (`--delay` entre pages) |
| `source_wikidata.py` | SPARQL | testé (lent : plusieurs dizaines de secondes par page) |
| `deduplicate.py` | fusionne les fiches en double de `data/candidates/` (même dépôt, même URL de catalogue, ou même site et même nom) ; `--interactive --apply` examine les cas ambigus un par un | testé sur une copie |
| `validate.py` | vérifie les fiches (syntaxe YAML, schéma, cohérence, sources, références) via `scripts/validators/` et écrit un journal complet (`data/logs/validate.log`) ; `--apply` trie : fiches sans erreur (règles `validated`) vers `data/validated/`, fiches non open source ou hors logiciel vers `data/rejected/`, les autres restent dans `candidates/` ; `--interactive --apply` complète sur place les valeurs manquantes avec des suggestions (dont les fiches liées « à examiner » de `deduplicate.py`) | testé |
| `enrich.py` | lance l'agent IA `enricher` (`agents/enricher.md`, skill `skills/libresoftindex-enrich`) via `opencode run` : il cherche sur le web les champs manquants (description, site, dépôt, licence, tags) et chaque valeur doit citer sa source et une preuve ; le script contrôle puis, avec `--apply`, écrit | testé sur 2 fiches (copie) |
| `source_github.py` | API de recherche GitHub (`GITHUB_TOKEN` conseillé) avec filtres : pas un fork ni archivé, modifié depuis moins de 30 jours, 3 étoiles minimum, licence open source détectée, dépôts « awesome/dotfiles/cours » écartés ; choisir avec `--topic`, `--language`, `--query` | testé |
| `check_repos.py` | agent IA `repo-checker` (`agents/repo-checker.md`) : le dépôt est-il un logiciel documenté ? Lit le README via l'API GitHub ; rejette vers `data/rejected/` les listes, cours, configs et dépôts sans documentation | testé sur 3 fiches (copie) |
| `score.py` | pose ou rafraîchit la note `score` (0-10) de chaque fiche : 10 pour les catalogues déjà filtrés, sinon selon les étoiles du dépôt | testé |
| `publish.py` | convertit les fiches YAML en pages wiki (fichiers XML d'import MediaWiki) : page d'accueil, listes par catégorie/sous-tag/type, sous-pages « Autres » (note < 9) et une page par logiciel avec sa carte | testé (XML valide, pas d'import réel) |
| `source_openhub.py` | API XML, clé `OPENHUB_API_KEY` | non testé : accès bloqué sans clé |
| `source_alternativeto.py` | pages enregistrées depuis votre navigateur (`--html-dir`), ou `--slug`/`--browse` | non testé sur le vrai site : accès automatisé bloqué (anti-bot), non contourné |

Les champs inconnus restent vides et sont listés dans `review.notes`. Les scripts ne contournent aucune protection anti-bot.

## Note (score) des fiches

Chaque fiche porte un `score` de 0 à 10 : **10** pour un logiciel présent dans un catalogue qui filtre déjà ses entrées (Framalibre, AlternativeTo, Open Hub, Wikidata, SILL, F-Droid) ; pour un dépôt trouvé seul (GitHub), de **2 à 9** selon les étoiles (3 → 2, 10 → 3, 30 → 4, 100 → 5, 300 → 6, 1000 → 7, 3000 → 8, 10000 → 9), moins 1 sans activité depuis 30 jours, plus 1 si la documentation est confirmée. `scripts/score.py` calcule et rafraîchit la note de toutes les fiches.

Les fiches issues d'un dépôt portent aussi `metrics` (étoiles, dernier push, topics...), `repository_kind` (`software`, `not-software` ou `unknown` tant que `check_repos.py` ne l'a pas jugé) et `documentation`.

## Publication sur le wiki

`scripts/publish.py` (simulation par défaut, `--apply` pour écrire dans `data/wiki/`) transforme les fiches de `data/validated/` (ou `--source data/candidates` pour essayer) en fichiers XML au format d'export de MediaWiki :

1. importer d'abord un petit essai : `./publish.py --source ../data/candidates --limit 30 --apply`, puis `Spécial:Importer` (fichier `import-001.xml`, qui contient aussi le modèle de carte `Template:Fiche logiciel`) ;
2. contrôler le rendu, puis importer le reste (`import-002.xml`...). Le wiki doit avoir l'extension ParserFunctions (activée par défaut sur Miraheze) ;
3. les pages générées sont à réimporter après chaque mise à jour des fiches ; ne pas les modifier à la main. La page principale s'appelle `Accueil` par défaut (`--main-title`) : elle remplacera la page existante du même nom.

Pages produites : `Accueil` (catégories et types), `Catégorie/<catégorie>` (sous-tags puis logiciels hors sous-tag), `Catégorie/<catégorie>/<sous-tag>`, `Type/<type>`, chacune avec une sous-page `/Autres` pour les logiciels de note inférieure à 9 (`--top-score`), `Logiciels non classés`, et une page par logiciel (carte issue du YAML, description, sources). Les libellés français viennent de `schemas/tag-labels.yaml`.
