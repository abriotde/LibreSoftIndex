

# Présentation

**LibreSoft Index** a pour ambition de référencer les logiciels open source existants, quels que soient leur origine et leur domaine d'application, et de les organiser selon une classification permettant d'identifier facilement les solutions disponibles et leurs alternatives.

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

Cela évite de refaire une recherche complète pour chaque catalogue et permet de dédupliquer les logiciels avant d'engager du temps de recherche.


# Architecture

libresoftindex-collector/
├── AGENTS.md
├── schemas/
│   └── software.schema.yaml
├── sources/
│   ├── framalibre.yaml
│   ├── alternativeto.yaml
│   ├── openhub.yaml
│   ├── wikidata.yaml
│   └── sill.yaml
├── skills/
│   └── collect-software/
│       └── SKILL.md
├── data/
│   ├── candidates/
│   ├── validated/
│   └── rejected/
├── scripts/
│   ├── discover.py
│   ├── validate.py
│   ├── deduplicate.py
│   └── publish.py
└── README.md
