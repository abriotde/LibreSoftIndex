#!/usr/bin/env python3
"""Create candidate sheets from Open Hub (sources/openhub.yaml), through its XML API.

Needs an API key (free, from your Open Hub account settings) in OPENHUB_API_KEY.
Endpoint: https://www.openhub.net/projects.xml?api_key=...&query=...&page=N

NOT TESTED against the live service: openhub.net answers 403 ("Just a moment...",
Cloudflare) to automated requests without a key. The script stops with a clear message
in that case instead of trying to bypass the protection. The XML tags read below
(name, url_name, description, homepage_url, licenses/license/name, tags/tag...)
follow the documented Open Hub API and must be checked on the first real run.
"""

import os
import sys
import xml.etree.ElementTree as ET

from lsi_common import base_parser, build_sheet, categories_from_keywords, clean, subcategories_from_keywords, http_get, normalize_license, run

API_URL = "https://www.openhub.net/projects.xml"
PROJECT_URL = "https://openhub.net/p/{url_name}"


def text(node, tag):
    child = node.find(tag)
    return clean(child.text) if child is not None else None


def fetch_projects(args, api_key):
    page = 1
    while True:
        params = {"api_key": api_key, "page": page, "sort": "rating"}
        if args.query:
            params["query"] = args.query
        response = http_get(API_URL, params=params)
        if response.status_code == 403:
            sys.exit("Open Hub : HTTP 403 (clé API invalide ou accès bloqué par Cloudflare). Arrêt.")
        response.raise_for_status()
        root = ET.fromstring(response.content)
        if text(root, "status") != "success":
            sys.exit(f"Open Hub : réponse en erreur : {text(root, 'error') or response.text[:200]}")
        projects = root.findall("./result/project")
        if not projects:
            return
        yield from projects
        page += 1


def entries(args, api_key):
    for project in fetch_projects(args, api_key):
        name = text(project, "name")
        url_name = text(project, "url_name") or text(project, "vanity_url")
        if not name or not url_name:
            continue
        licenses = [text(l, "name") for l in project.findall("./licenses/license")]
        licenses = [l for l in licenses if l]
        spdx = osi = license_name = None
        notes = []
        if len(licenses) == 1:
            spdx, osi = normalize_license(licenses[0])
        elif licenses:
            license_name = ", ".join(licenses)
        notes.append("licence détectée automatiquement par Open Hub : à vérifier")
        tags = [clean(t.text) for t in project.findall("./tags/tag") if clean(t.text)]
        language = text(project, "main_language_name")
        yield build_sheet(
            name, "Open Hub", PROJECT_URL.format(url_name=url_name),
            description=text(project, "description"),
            website=text(project, "homepage_url"),
            spdx=spdx, osi_approved=osi, license_name=license_name,
            domains=tags,
            categories=categories_from_keywords(tags),
            subcategories=subcategories_from_keywords(tags),
            links={"download": text(project, "download_url"),
                   "main_language": language} if (text(project, "download_url") or language) else None,
            confidence="low", notes=notes,
        ), url_name


def main():
    parser = base_parser(__doc__)
    parser.add_argument("--query", help="mot-clé de recherche Open Hub (défaut : tous les projets)")
    args = parser.parse_args()
    api_key = os.environ.get("OPENHUB_API_KEY")
    if not api_key:
        sys.exit("Variable d'environnement OPENHUB_API_KEY absente : clé API Open Hub requise.")
    run(entries(args, api_key), args)


if __name__ == "__main__":
    main()
