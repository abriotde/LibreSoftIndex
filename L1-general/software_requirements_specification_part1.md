---
id: LSI-GEN-002
name: LibreSoft Index software requirements specification, part 1
level: L1
document: SRS
status: PENDING
origin: reverse-engineered
---

# LSI-GEN-002 — SRS part 1 (introduction and overall description)

This document refines LSI-GEN-001 (PRD) and covers the SRS introduction and overall-description chapters not already in the PRD (method section 3.7).


## Product perspective and operating context

LibreSoft Index is an open, collaborative, independent, international index of open-source software, projects, organizations and their relationships. Collector agents harvest candidate software from public external catalogs (Framalibre, Alternativeto, OpenHub, Wikidata, SILL, F-Droid) listed in sources/*.yaml, then enrich each candidate against official sites and repositories. Outputs are YAML files: candidates in data/candidates/ (status: discovered), accepted sheets in data/validated/, rejected sheets in data/rejected/. The software sheet format is defined by schemas/software.schema.yaml. No user interface or fixed delivery form (encyclopedia, catalog, search engine, API, mapping) is committed yet; the README leaves it open.


## User characteristics

- Contributor / community member: comfortable with YAML; identifies candidates and completes enrichment sheets without inventing information.
- End user / consultant: looks for open-source solutions and alternatives in a domain; needs the classification and the relations between software.
- Catalog maintainer: publishes the public catalogs harvested by the collector; no direct action required in the index.


## Assumptions and dependencies

- External catalogs remain publicly accessible and structured enough to be harvested.
- A given software can be uniquely matched across catalogs to support deduplication before enrichment.
- The software sheet schema is defined in schemas/software.schema.yaml and checked by scripts/validate.py.
- Build/test commands, target paths and exclusions belong to open-specification-framework.yaml, which does not exist yet.


## Definitions

| Term | Definition |
|---|---|
| Candidate | A software entry harvested from a catalog, stored as YAML with status: discovered. |
| Catalog | An external public catalog of open-source software (Framalibre, Alternativeto, OpenHub, Wikidata, SILL, F-Droid). |
| Software sheet | The enriched YAML description of a software: identity, license, platforms, score, domains, tags, organizations, authors, relations, links, repository metrics (`metrics`), `repository_kind`, `documentation`, sources and review status (including review.notes listing missing or uncertain fields). |
| Open-source software | Software distributed under a license recognized as open source (OSI-approved), verified against its actual repository. |
| Deduplication | Matching candidates that designate the same software across catalogs so it is enriched once. |
| Validated / rejected | Review outcomes for a candidate sheet: accepted into data/validated/ or refused into data/rejected/. |


## Tag taxonomy

Each software sheet has a `tags` block with two mandatory axes (LSI-GEN-F-006, F-007, F-008). Each axis takes one or more values; the value stored in the sheet is the identifier, not the label. The lists are controlled: a new value is added here and in schemas/software.schema.yaml first, never invented in a sheet.

```yaml
tags:
  type: [desktop]        # at least one
  category: [games]      # at least one
```

### Type (what form the software takes)

| Identifier | Label |
|---|---|
| desktop | Bureau : client lourd graphique (avec GUI) |
| web-app | Application web |
| cli | Outil dans un terminal (CLI) |
| mobile | Smartphone |
| server | Serveur |
| embedded | Embarqué |
| os | Système d'exploitation |
| driver | Driver |
| firmware | Firmware |
| hardware | Hardware (open-hardware, announced extension) |
| library | Bibliothèque / framework (added) |
| plugin | Extension / plugin (added) |

### Category (what the software is used for)

| Identifier | Label |
|---|---|
| games | Jeux |
| messaging | Messagerie |
| office | Bureautique |
| mapping | Cartographie |
| home-automation | Domotique |
| multimedia | Multimédia (audio, vidéo, image) (added) |
| development | Développement (added) |
| security | Sécurité et vie privée (added) |
| network | Réseau et télécommunications (added) |
| system-administration | Administration système et DevOps (added) |
| data-science | Données, science et IA (added) |
| design | Graphisme, CAO et 3D (added) |
| education | Éducation (added) |
| health | Santé (added) |
| business | Gestion d'entreprise (ERP, CRM, comptabilité) (added) |
| web | Web et navigateurs (added) |
| storage | Stockage, sauvegarde et synchronisation (added) |
| utilities | Utilitaires (calculatrice, horloge, convertisseur, petits outils du quotidien) (added) |

A software may combine several values (for example Home Assistant: type `server` and `web-app`, category `home-automation`).

### Sub-tags (optional refinement of a category)

`tags.subcategory` is optional. Each value is written `<category>/<sub>` and its category must also appear in `tags.category` (the collector scripts add it automatically). Sub-tags come from the sub-division of the catalogs: F-Droid categories (Puzzle Game, Password & 2FA...), SILL categories (Version Control, GeoSpatial...) and Framalibre keywords. The list is controlled like the others (schemas/software.schema.yaml).

```yaml
tags:
  type: [mobile]
  category: [security]
  subcategory: [security/password-manager]
```

| Category | Sub-tags |
|---|---|
| games (Jeux) | puzzle, board, card, casual, strategy, action, role-playing, shooter, sport, platformer, word, party, educational, visual-novel, emulator, game-helper |
| messaging (Messagerie) | email, chat, voice-video, phone-sms, forum, social-network |
| office (Bureautique) | notes, calendar, tasks, text-editor, writing, ebook-reader, contacts, project-management |
| mapping (Cartographie) | navigation, public-transport, location-sharing, gis |
| multimedia (Multimédia) | media-player, streaming, camera, gallery, podcast, radio, audiobook, recorder, music-tools, lyrics, ambient-sound |
| development (Développement) | ide-editor, version-control, ci-testing, programming-language, web-framework |
| security (Sécurité et vie privée) | password-manager, vpn-proxy, firewall, encryption |
| network (Réseau et télécommunications) | connectivity, analyzer, dns, remote-access, api-networking |
| system-administration (Administration système et DevOps) | app-manager, virtualization, configuration-management, monitoring |
| data-science (Données, science et IA) | ai-chat, ocr, speech-recognition, text-to-speech, database, science |
| design (Graphisme, CAO et 3D) | drawing, graphics, wallpaper, icon-pack, theming |
| education (Éducation) | e-learning |
| health (Santé) | fitness, health-tracking, medication, mental-health, diet |
| business (Gestion d'entreprise) | finance, wallet, market, inventory |
| web (Web et navigateurs) | browser, bookmark, cms, web-server |
| storage (Stockage, sauvegarde et synchronisation) | cloud-sync, file-manager, file-transfer, backup |
| utilities (Utilitaires) | none yet: kept as a single category |
| home-automation (Domotique) | none yet: no source gives a reliable sub-division |

## References

- README.md — LibreSoft Index presentation, agent steps (discovery, enrichment) and architecture.
- Open Specification Framework — specification method v0.0.2 (OpenSoftwareDefinition): levels L1-L6, standard document structure (section 3.7).
- Open Source Initiative (OSI) — licenses recognized as open source.
- Source catalogs: Framalibre, Alternativeto, OpenHub, Wikidata, SILL, F-Droid (sources/*.yaml).
- skills/libresoftindex-collector/SKILL.md — collector mission: enrichment steps, review, never invent information.
