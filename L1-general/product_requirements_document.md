---
id: LSI-GEN-001
name: LibreSoft Index product requirements document
level: L1
document: PRD
status: PENDING
origin: reverse-engineered
---

# LSI-GEN-001 — LibreSoft Index product requirements document (PRD)


## Purpose and objectives

| ID | Statement |
|---|---|
| LSI-GEN-F-001 | Reference existing open-source software, regardless of its origin or field of application. |
| LSI-GEN-F-002 | Organize referenced software in a classification that makes it easy to identify the available solutions and their alternatives. |
| LSI-GEN-F-003 | Limit the multiplication of duplicate-effort projects, often caused by poor visibility of existing solutions, including niche projects. |


## Users and actors

| Actor | Role |
|---|---|
| Contributor / community member | Identifies candidates, completes enrichment sheets, and flags missing or contradictory information. |
| End user / consultant | Searches the index to find open-source solutions and their alternatives. |
| Catalog (Framalibre, Alternativeto, OpenHub, Wikidata, SILL, F-Droid) | External public source of candidate software and metadata harvested by the collector. |
| Collector agent | Runs discovery (step A) and enrichment (step B) for each candidate, per skills/libresoftindex-collector/SKILL.md. |
| Software publisher / organization | Publishes open-source software; may be referenced as an organization, with relations to other software (forks, dependencies, alternatives). |


## Scope and exclusions

In scope: 

- All open-source software, under any license recognized as open source (OSI-approved), in any domain: professional or personal, server, thick client, thin client, operating system, driver, firmware.
- Relationships between software, projects and organizations.
- Open-hardware projects are admitted as an announced extension; hardware itself is not core scope.

Out of scope:

- Proprietary software and software under licenses not recognized as open source.
- Software whose open-source status cannot be verified against its actual repository and license.
- Hosting or distributing software: the index references software, it does not mirror it.
- A fixed delivery form (encyclopedia, catalog, search engine, API, mapping): left open by the README.


## Main capabilities

- Discovery (step A): the agent browses configured catalogs and builds a candidate list in YAML (name, catalog, url, status: discovered).
- Deduplication before enrichment: candidates designating the same software across catalogs are merged, so each software is researched once.
- Enrichment (step B): for each candidate, research the official site, code repository and real license; cross-check with other catalogs; identify organizations and relations; produce a software YAML sheet conforming to schemas/software.schema.yaml; never invent missing information.
- Review pipeline: sheets are stored in data/candidates/ with review status pending, then moved to data/validated/ or data/rejected/ after explicit review.


## Success criteria

| ID | Statement | Origin |
|---|---|---|
| LSI-GEN-F-004 | Candidates are deduplicated across catalogs before enrichment, so each software is researched once. | README (agents, step B) |
| LSI-GEN-F-005 | Every validated sheet cites its sources and states the software's license and its open-source recognition. | README scope; collector skill steps 4-5 |
| LSI-GEN-F-006 | Every software sheet carries `tags.type` with at least one value from the controlled type list (see SRS part 1, "Tag taxonomy"). | User decision |
| LSI-GEN-F-007 | Every software sheet carries `tags.category` with at least one value from the controlled category list (see SRS part 1, "Tag taxonomy"). | User decision |
| LSI-GEN-F-008 | A sheet missing either a type or a category tag is invalid and cannot leave data/candidates/. | User decision |
| LSI-GEN-F-009 | A sheet may carry `tags.subcategory` values from the controlled sub-tag list (see SRS part 1); each sub-tag belongs to a category that is also in `tags.category`. | Source catalogs sub-divisions |
| LSI-GEN-F-010 | A validation step checks every sheet (YAML syntax, schema, semantic coherence, sources, references between sheets) and reports missing information, with a `candidate` profile (tags mandatory) and a stricter `validated` profile (description, website, repository and an OSI-approved license mandatory); missing values can be completed interactively. | User decision |
| LSI-GEN-F-011 | An AI agent can complete the missing fields of a sheet from web search; every value it proposes carries the URL of the page read and an evidence, is checked by the script (controlled tags, reachable URLs, license read on the project's own repository or site) and is written only on explicit request. Existing values are never replaced. | User decision |
| LSI-GEN-F-012 | Every sheet carries a `score` from 0 to 10: 10 for a software found in a catalog that already curates its entries (Framalibre, AlternativeTo, Open Hub, Wikidata, SILL, F-Droid); for a code repository found alone, a score from 2 to 9 based mainly on its stars (adjusted by recent activity and documentation). | User decision |
| LSI-GEN-F-013 | Code repositories (GitHub first, then GitLab, Gitea, Forgejo, Bitbucket) are collected only if not forked, not archived, modified within the last month, with at least 3 stars and a recognized open-source license; repositories that are not software (lists, courses, configuration, datasets...) are distinguished (`repository_kind`) and refused, as are repositories without documentation (`documentation`). What a script cannot judge is delegated to a repository agent. | User decision |
| LSI-GEN-F-014 | The validated sheets are published as wiki pages importable in a MediaWiki: a main page listing the categories and types, one page per category (with its sub-tags and the software outside any sub-tag), per sub-tag and per type, an "Autres" subpage for the software scoring under 9, and one page per software holding a card filled from the YAML and the description. | User decision |


## Global constraints

| ID | Statement | Origin |
|---|---|---|
| LSI-GEN-C-001 | Implementation language: Python. Recorded at L1 only; L2-L4 remain language-independent (method C-001). | README architecture (discover.py, validate.py, deduplicate.py, publish.py) |
| LSI-GEN-C-002 | Neutrality: the index must not favor any publisher, platform or catalog; eligibility is based on the open-source license only. | README "(Independent)" |
| LSI-GEN-C-003 | International scope: no geographic or language restriction on referenced software. | README "(International)" |
| LSI-GEN-C-004 | Indexed software must be distributed under a license recognized as open source; the index imposes no single license on referenced projects. | README scope ("indépendamment de leur licence") |
| LSI-GEN-C-005 | No automatic publication: enrichment sheets remain under review in data/candidates/ and are moved to data/validated/ or data/rejected/ only by an explicit action (validate.py --apply) or after explicit review. | Collector skill, step 10 |


## Implementation environment (C-001: language recorded here only)

- Language: Python (collector scripts source_*.py, lsi_common.py, discover.py, validate.py, deduplicate.py, publish.py named in the README architecture).
- Data format: YAML for candidate lists and software sheets.
- Sheet schema: schemas/software.schema.yaml.
- Storage: data/candidates/, data/validated/, data/rejected/.
- Catalog declarations: sources/*.yaml (Framalibre, Alternativeto, OpenHub, Wikidata, SILL, F-Droid).

The build/test configuration (open-specification-framework.yaml) does not exist yet; paths, commands and targets belong there, not in this specification (method section 4.5).
