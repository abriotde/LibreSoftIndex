#!/usr/bin/env python3
"""Create candidate sheets from Wikidata (sources/wikidata.yaml), through SPARQL.

Selected items: instances of "free software" (Q341) or "open-source software" (Q506883)
that have a license (P275) with an SPDX identifier (P2479). The query is limited to these
classes because a transitive query over all software times out on query.wikidata.org.
Properties read: P856 website, P1324 source code repository, P306 operating system,
P178 developer. Each page of 500 items takes several tens of seconds.
"""

import sys

from lsi_common import base_parser, build_sheet, clean, http_get, normalize_license, run

SPARQL_URL = "https://query.wikidata.org/sparql"
ENTITY_URL = "https://www.wikidata.org/wiki/{qid}"

QUERY = """
SELECT ?item ?itemLabel ?itemDescription
  (GROUP_CONCAT(DISTINCT ?spdx; separator="|") AS ?spdxs)
  (GROUP_CONCAT(DISTINCT ?website; separator="|") AS ?websites)
  (GROUP_CONCAT(DISTINCT ?repo; separator="|") AS ?repos)
  (GROUP_CONCAT(DISTINCT ?osLabel; separator="|") AS ?oss)
  (GROUP_CONCAT(DISTINCT ?devLabel; separator="|") AS ?devs)
WHERE {
  VALUES ?class { wd:Q341 wd:Q506883 }
  ?item wdt:P31 ?class .
  ?item wdt:P275 ?lic . ?lic wdt:P2479 ?spdx .
  OPTIONAL { ?item wdt:P856 ?website }
  OPTIONAL { ?item wdt:P1324 ?repo }
  OPTIONAL { ?item wdt:P306 ?os . ?os rdfs:label ?osLabel FILTER(LANG(?osLabel) = "en") }
  OPTIONAL { ?item wdt:P178 ?dev . ?dev rdfs:label ?devLabel FILTER(LANG(?devLabel) = "en") }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "fr,en" }
}
GROUP BY ?item ?itemLabel ?itemDescription
ORDER BY ?item
LIMIT %(limit)d OFFSET %(offset)d
"""
PAGE_SIZE = 500
# Wikidata operating-system label -> tags.type, only when unambiguous.
OS_TYPES = {"Android": "mobile", "iOS": "mobile", "Windows": "desktop", "macOS": "desktop", "Linux": "desktop",
            "Microsoft Windows": "desktop", "Cross-platform": None}


def split(value):
    return [v for v in (value or "").split("|") if v]


def fetch_rows(limit):
    offset = 0
    while not limit or offset < limit:
        size = min(PAGE_SIZE, limit - offset) if limit else PAGE_SIZE
        query = QUERY % {"limit": size, "offset": offset}
        response = http_get(SPARQL_URL, params={"query": query}, timeout=120,
                            headers={"Accept": "application/sparql-results+json"})
        if response.status_code != 200:
            print(f"Wikidata : HTTP {response.status_code} {response.text[:200]}", file=sys.stderr)
            return
        rows = response.json()["results"]["bindings"]
        yield from ({k: v["value"] for k, v in row.items()} for row in rows)
        if len(rows) < size:
            return
        offset += size


def entries(args):
    for row in fetch_rows(args.limit):
        qid = row["item"].rsplit("/", 1)[-1]
        name = clean(row.get("itemLabel"))
        if not name or name == qid:
            continue  # no label: nothing to identify the software with
        licenses = split(row.get("spdxs"))
        spdx = osi = None
        notes = []
        if len(licenses) == 1:
            spdx, osi = normalize_license(licenses[0])
        else:
            notes.append(f"plusieurs licences dans Wikidata : {', '.join(licenses)} (à départager sur le dépôt)")
        websites, repos = split(row.get("websites")), split(row.get("repos"))
        platforms = split(row.get("oss"))
        types = [OS_TYPES[p] for p in platforms if OS_TYPES.get(p)]
        if types:
            notes.append("tags.type déduit du système d'exploitation (P306) : à vérifier")
        if len(repos) > 1:
            notes.append(f"plusieurs dépôts dans Wikidata : {', '.join(repos[1:])}")
        sheet = build_sheet(
            name, "Wikidata", ENTITY_URL.format(qid=qid),
            description=row.get("itemDescription"),
            website=websites[0] if websites else None,
            repository=repos[0] if repos else None,
            spdx=spdx, osi_approved=osi,
            platforms=platforms,
            types=types,
            authors=split(row.get("devs")),
            confidence="medium", notes=notes,
        )
        yield sheet, qid


def main():
    args = base_parser(__doc__).parse_args()
    run(entries(args), args)


if __name__ == "__main__":
    main()
