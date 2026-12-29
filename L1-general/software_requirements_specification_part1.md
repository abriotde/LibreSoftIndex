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

LibreSoft Index is an open, collaborative, independent, international index of open-source software, projects, organizations and their relationships. Collector agents harvest candidate software from public external catalogs (Framalibre, Alternativeto, OpenHub, Wikidata, SILL) listed in sources/*.yaml, then enrich each candidate against official sites and repositories. Outputs are YAML files: candidates in data/candidates/ (status: discovered), accepted sheets in data/validated/, rejected sheets in data/rejected/. The software sheet format is defined by schemas/software.schema.yaml. No user interface or fixed delivery form (encyclopedia, catalog, search engine, API, mapping) is committed yet; the README leaves it open.


## User characteristics

- Contributor / community member: comfortable with YAML; identifies candidates and completes enrichment sheets without inventing information.
- End user / consultant: looks for open-source solutions and alternatives in a domain; needs the classification and the relations between software.
- Catalog maintainer: publishes the public catalogs harvested by the collector; no direct action required in the index.


## Assumptions and dependencies

- External catalogs remain publicly accessible and structured enough to be harvested.
- A given software can be uniquely matched across catalogs to support deduplication before enrichment.
- A software sheet schema will be defined in schemas/software.schema.yaml (currently empty).
- Build/test commands, target paths and exclusions belong to open-specification-framework.yaml, which does not exist yet.


## Definitions

| Term | Definition |
|---|---|
| Candidate | A software entry harvested from a catalog, stored as YAML with status: discovered. |
| Catalog | An external public catalog of open-source software (Framalibre, Alternativeto, OpenHub, Wikidata, SILL). |
| Software sheet | The enriched YAML description of a software: identity, license, platforms, domains, organizations, relations, sources and review status. |
| Open-source software | Software distributed under a license recognized as open source (OSI-approved), verified against its actual repository. |
| Deduplication | Matching candidates that designate the same software across catalogs so it is enriched once. |
| Validated / rejected | Review outcomes for a candidate sheet: accepted into data/validated/ or refused into data/rejected/. |


## References

- README.md — LibreSoft Index presentation, agent steps (discovery, enrichment) and architecture.
- Open Specification Framework — specification method v0.0.2 (OpenSoftwareDefinition): levels L1-L6, standard document structure (section 3.7).
- Open Source Initiative (OSI) — licenses recognized as open source.
- Source catalogs: Framalibre, Alternativeto, OpenHub, Wikidata, SILL (sources/*.yaml).
- skills/libresoftindex-collector/SKILL.md — collector mission: enrichment steps, review, never invent information.
