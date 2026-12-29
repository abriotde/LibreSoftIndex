#!/usr/bin/env python3
"""Create candidate sheets from AlternativeTo pages (sources/alternativeto.yaml).

AlternativeTo has no public API and lists proprietary software too, so the script works
from a list of software slugs that you provide (--slug, or --slugs-file with one slug per
line), e.g. "home-assistant" for https://alternativeto.net/software/home-assistant/.

NOT TESTED against the live service: alternativeto.net answers 403 ("Just a moment...",
Cloudflare) to automated requests. The script stops with a clear message in that case
instead of trying to bypass the protection. Parsing reads the schema.org JSON-LD block
and the Open Graph meta tags of the page; adapt it on the first real run.

--browse reads every listing page https://alternativeto.net/browse/all/?p=1 .. 6234 and collects
the software slugs it links to (links "/software/<slug>/"), then fetches each software page.
With about 6 000 listing pages and one page per software, a full run is very long: use --delay,
--first-page/--last-page, and --save-slugs to resume.

--html-dir DIR parses software pages saved from your own browser (File > Save Page As), without
any request to the site. Each saved page must be an https://alternativeto.net/software/<slug>/ page.

Another source of slugs: the sitemap declared by https://alternativeto.net/robots.txt
(https://alternativeto.net/sitemaps-ssl/sitemap-map.xml). The site blocks automated downloads
of it too: save it (and the child sitemaps it lists) from your browser, then pass the files
with --sitemap. Even then, each page fetch may still hit the 403 above.

The open-source status is NOT established by AlternativeTo data read here: the license is
left empty and the sheet notes that it must be checked on the repository.
"""

import json
import re
import sys
import time
from html import unescape
from pathlib import Path

from lsi_common import base_parser, build_sheet, categories_from_keywords, clean, subcategories_from_keywords, http_get, run

PAGE_URL = "https://alternativeto.net/software/{slug}/"
BROWSE_URL = "https://alternativeto.net/browse/all/?p={page}"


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
        subcategories=subcategories_from_keywords([category] if isinstance(category, str) else []),
        confidence="low",
        notes=["statut open source non établi par AlternativeTo : à vérifier sur le dépôt"],
    )


def slugs_from_sitemap(path):
    """Software slugs listed in a sitemap file saved from your own browser.

    A sitemap index (child sitemaps ending in .xml) is not followed: the child
    files are listed so you can save them too and pass them with --sitemap.
    """
    with open(path, encoding="utf-8") as f:
        locs = re.findall(r"<loc>\s*(.*?)\s*</loc>", f.read())
    children = [l for l in locs if l.endswith(".xml")]
    if children:
        print(f"{path} est un index de sitemaps ; enregistrer aussi ces fichiers et les passer avec --sitemap :",
              file=sys.stderr)
        for child in children:
            print(f"  {child}", file=sys.stderr)
    slugs = []
    for loc in locs:
        match = re.match(r"https?://(?:www\.)?alternativeto\.net/software/([^/?#]+)/?$", loc)
        if match:
            slugs.append(match.group(1))
    return slugs


def read_slugs(args):
    slugs = list(args.slug or [])
    for sitemap in args.sitemap or []:
        slugs += slugs_from_sitemap(sitemap)
    if args.slugs_file:
        with open(args.slugs_file, encoding="utf-8") as f:
            slugs += [line.strip() for line in f if line.strip() and not line.startswith("#")]
    return slugs


def check_blocked(response, url):
    if response.status_code == 403 or "Just a moment" in response.text[:500]:
        sys.exit(f"AlternativeTo : accès refusé (HTTP {response.status_code}, protection anti-bot) pour {url}. Arrêt.")


def browse_slugs(args):
    """Slugs found on the listing pages https://alternativeto.net/browse/all/?p=<first>..<last>.

    Stops early when a page brings no new slug. Slugs are also appended to --save-slugs
    (one per line) as they are found, so that a long run can be resumed with --slugs-file.
    """
    seen = set()
    out = open(args.save_slugs, "a", encoding="utf-8") if args.save_slugs else None
    try:
        for page in range(args.first_page, args.last_page + 1):
            url = BROWSE_URL.format(page=page)
            response = http_get(url)
            check_blocked(response, url)
            if response.status_code != 200:
                print(f"  ! {url} : HTTP {response.status_code}", file=sys.stderr)
                continue
            found = [s for s in re.findall(r'href="(?:https://alternativeto\.net)?/software/([^/"?#]+)/?(?:[?#][^"]*)?"',
                                           response.text) if s not in seen]
            found = list(dict.fromkeys(found))
            if not found:
                print(f"Page {page} sans nouveau logiciel : fin du parcours.", file=sys.stderr)
                return
            for slug in found:
                seen.add(slug)
                if out:
                    out.write(slug + "\n")
                    out.flush()
                yield slug
            time.sleep(args.delay)
    finally:
        if out:
            out.close()


def canonical_url(html):
    """Page URL declared by the page itself (canonical link or og:url)."""
    match = re.search(r'<link[^>]+rel="canonical"[^>]+href="([^"]+)"', html) or \
        re.search(r'<link[^>]+href="([^"]+)"[^>]+rel="canonical"', html)
    return match.group(1) if match else meta(html, "og:url")


def local_entries(args):
    """Sheets from HTML pages saved from your own browser (no request to AlternativeTo)."""
    files = sorted(Path(args.html_dir).glob("*.htm*"))
    if not files:
        sys.exit(f"Aucun fichier .html dans {args.html_dir}")
    for path in files:
        html = path.read_text(encoding="utf-8", errors="replace")
        url = canonical_url(html) or ""
        match = re.match(r"https?://(?:www\.)?alternativeto\.net/software/([^/?#]+)/?$", url)
        if not match:
            print(f"  ! {path.name} : pas une page de logiciel AlternativeTo (URL canonique : {url or 'absente'})",
                  file=sys.stderr)
            continue
        sheet = parse_page(html, PAGE_URL.format(slug=match.group(1)))
        if sheet:
            yield sheet, match.group(1)
        else:
            print(f"  ! {path.name} : nom du logiciel introuvable", file=sys.stderr)


def entries(args, slugs):
    for slug in slugs:
        url = PAGE_URL.format(slug=slug)
        response = http_get(url)
        check_blocked(response, url)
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
    parser.add_argument("--sitemap", action="append",
                        help="sitemap XML enregistré depuis votre navigateur (répétable), voir l'en-tête du script")
    parser.add_argument("--slugs-file", help="fichier texte : un slug par ligne")
    parser.add_argument("--html-dir", help="dossier de pages .html enregistrées depuis votre navigateur "
                        "(aucune requête vers AlternativeTo)")
    parser.add_argument("--browse", action="store_true",
                        help="parcourt https://alternativeto.net/browse/all/?p=N pour récupérer tous les logiciels")
    parser.add_argument("--first-page", type=int, default=1, help="première page de --browse (défaut 1)")
    parser.add_argument("--last-page", type=int, default=6234, help="dernière page de --browse (défaut 6234)")
    parser.add_argument("--save-slugs", help="--browse : ajoute chaque slug trouvé à ce fichier (reprise possible)")
    parser.add_argument("--delay", type=float, default=2.0, help="pause entre deux pages, en secondes")
    args = parser.parse_args()
    if args.html_dir:
        run(local_entries(args), args)
        return
    slugs = browse_slugs(args) if args.browse else read_slugs(args)
    if not args.browse and not slugs:
        sys.exit("Aucun logiciel : utiliser --browse (toutes les pages de https://alternativeto.net/browse/all/),\n"
                 "--slug, --slugs-file ou --sitemap.")
    run(entries(args, slugs), args)


if __name__ == "__main__":
    main()
