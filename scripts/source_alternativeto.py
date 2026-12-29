#!/usr/bin/env python3
"""Create candidate sheets from AlternativeTo pages (sources/alternativeto.yaml).

AlternativeTo has no public API and lists proprietary software too, so the script works
from a list of software slugs that you provide (--slug, or --slugs-file with one slug per
line), e.g. "home-assistant" for https://alternativeto.net/software/home-assistant/.

NOT TESTED against the live service: alternativeto.net answers 403 ("Just a moment...",
Cloudflare) to automated requests. The script stops with a clear message in that case
instead of trying to bypass the protection. Parsing reads the schema.org JSON-LD block
and the Open Graph meta tags of the page; adapt it on the first real run.

The open-source status is NOT established by AlternativeTo data read here: the license is
left empty and the sheet notes that it must be checked on the repository.
"""

import json
import re
import sys
import time
from html import unescape

from lsi_common import base_parser, build_sheet, categories_from_keywords, clean, http_get, run

PAGE_URL = "https://alternativeto.net/software/{slug}/"


def meta(html, prop):
    match = re.search(rf'<meta[^>]+(?:property|name)="{re.escape(prop)}"[^>]+content="([^"]*)"', html)
    return clean(unescape(match.group(1))) if match else None


def json_ld(html):
    """First schema.org SoftwareApplication object of the page, or {}."""
    for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
        try:
            data = json.loads(block)
        except json.JSONDecodeError:
            continue
        for item in data if isinstance(data, list) else [data]:
            if isinstance(item, dict) and "SoftwareApplication" in str(item.get("@type")):
                return item
    return {}


def parse_page(html, url):
    ld = json_ld(html)
    name = clean(ld.get("name")) or (meta(html, "og:title") or "").split(" | ")[0].split(" - ")[0] or None
    if not name:
        return None
    category = ld.get("applicationCategory")
    systems = ld.get("operatingSystem")
    platforms = [s.strip() for s in (systems.split(",") if isinstance(systems, str) else systems or []) if s.strip()]
    return build_sheet(
        name, "AlternativeTo", url,
        description=clean(ld.get("description")) or meta(html, "og:description"),
        platforms=platforms,
        domains=[category] if isinstance(category, str) else [],
        categories=categories_from_keywords([category] if isinstance(category, str) else []),
        confidence="low",
        notes=["statut open source non établi par AlternativeTo : à vérifier sur le dépôt"],
    )


def read_slugs(args):
    slugs = list(args.slug or [])
    if args.slugs_file:
        with open(args.slugs_file, encoding="utf-8") as f:
            slugs += [line.strip() for line in f if line.strip() and not line.startswith("#")]
    return slugs


def entries(args, slugs):
    for slug in slugs:
        url = PAGE_URL.format(slug=slug)
        response = http_get(url)
        if response.status_code == 403 or "Just a moment" in response.text[:500]:
            sys.exit(f"AlternativeTo : accès refusé (HTTP {response.status_code}, protection anti-bot) pour {url}. Arrêt.")
        if response.status_code != 200:
            print(f"  ! {url} : HTTP {response.status_code}", file=sys.stderr)
            continue
        sheet = parse_page(response.text, url)
        if sheet:
            yield sheet, slug
        time.sleep(args.delay)


def main():
    parser = base_parser(__doc__)
    parser.add_argument("--slug", action="append", help="slug d'un logiciel (répétable)")
    parser.add_argument("--slugs-file", help="fichier texte : un slug par ligne")
    parser.add_argument("--delay", type=float, default=2.0, help="pause entre deux pages, en secondes")
    args = parser.parse_args()
    slugs = read_slugs(args)
    if not slugs:
        sys.exit("Aucun logiciel : utiliser --slug ou --slugs-file.")
    run(entries(args, slugs), args)


if __name__ == "__main__":
    main()
