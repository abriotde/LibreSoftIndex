#!/usr/bin/env python3
"""Create candidate sheets from Framalibre notices (sources/framalibre.yaml).

Framalibre has no API: the list of notices comes from https://framalibre.org/sitemap.xml
and each notice page (https://framalibre.org/notices/<name>.html) is parsed.
Pages are fetched one at a time with a delay (--delay) to stay polite.
"""

import re
import sys
import time
from html import unescape

from lsi_common import base_parser, build_sheet, categories_from_keywords, clean, subcategories_from_keywords, http_get, normalize_license, run

SITEMAP_URL = "https://framalibre.org/sitemap.xml"
PLATFORM_NAMES = {"GNU/Linux": "Linux", "Mac OS X": "macOS", "le web": "Web", "Apple iOS": "iOS"}
PLATFORM_TYPES = {"Web": "web-app", "Android": "mobile", "iOS": "mobile", "Windows Mobile": "mobile",
                  "FirefoxOS": "mobile", "Linux": "desktop", "Windows": "desktop", "macOS": "desktop",
                  "BSD": "desktop"}
# Framalibre license label -> SPDX (only unambiguous ones: most labels carry no version).
LICENSE_SPDX = {
    "Licence MIT/X11 (MIT)": "MIT", "Licence MIT/X11": "MIT", "Licence Zlib": "Zlib",
}


def text_of(fragment):
    """Plain text of an HTML fragment; None when empty."""
    text = unescape(re.sub(r"<[^>]+>", " ", fragment)).replace("\xa0", " ")
    return clean(re.sub(r"\s+", " ", text))


def section(html, title):
    """Text of the <section> introduced by <h2>title</h2>."""
    match = re.search(rf"<h2>\s*{re.escape(title)}\s*</h2>(.*?)</section>", html, re.S)
    return text_of(match.group(1)) if match else None


def parse_notice(html, url):
    name = re.search(r'<article class="notice">\s*<h1[^>]*><span>(.*?)</span>', html, re.S)
    if not name:
        return None
    name = text_of(name.group(1))

    site = re.search(r'<a[^>]*href="([^"]+)"[^>]*>\s*Voir le site', html)
    desc = re.search(r'<section class="description">(.*?)</section>', html, re.S)
    description = None
    if desc:
        paragraphs = [text_of(p) for p in re.findall(r"<p>(.*?)</p>", desc.group(1), re.S)]
        description = "\n\n".join(p for p in paragraphs if p)

    platforms = [PLATFORM_NAMES.get(p.strip(), p.strip()) for p in (section(html, "Disponible sur") or "").split(",")]
    platforms = [p for p in platforms if p and p != "Autre"]
    languages = [l.strip() for l in (section(html, "Langues") or "").split(",") if l.strip()]
    alternatives = [a.strip() for a in (section(html, "Alternative à") or "").split(",") if a.strip()]
    authors = [a.strip() for a in re.split(r",| et ", section(html, "Créateur·ices") or "") if a.strip()]
    tags = [text_of(t) for t in re.findall(r'class="fl-tags__link[^>]*>(.*?)</a>', html, re.S)]
    licenses = [l.strip() for l in (section(html, "Licence(s)") or "").split(", ") if l.strip()]

    spdx = osi = license_name = None
    if len(licenses) == 1 and licenses[0] in LICENSE_SPDX:
        spdx, osi = normalize_license(LICENSE_SPDX[licenses[0]])
    elif licenses:
        license_name = ", ".join(licenses)
    notes = []
    types = [PLATFORM_TYPES[p] for p in platforms if p in PLATFORM_TYPES]
    if types:
        notes.append("tags.type déduit de « Disponible sur » (à vérifier : CLI, serveur...)")
    if license_name:
        notes.append("licence Framalibre sans version précise : spdx à déterminer sur le dépôt")

    return build_sheet(
        name, "Framalibre", url,
        description=description,
        website=site.group(1) if site else None,
        spdx=spdx, osi_approved=osi, license_name=license_name,
        platforms=platforms, domains=tags,
        types=types, categories=categories_from_keywords(tags),
            subcategories=subcategories_from_keywords(tags),
        authors=authors, alternatives=alternatives,
        links={"languages": languages} if languages else None,
        confidence="medium", notes=notes,
    )


def entries(args):
    sitemap = http_get(SITEMAP_URL)
    sitemap.raise_for_status()
    urls = [u for u in re.findall(r"<loc>(.*?)</loc>", sitemap.text) if "/notices/" in u]
    for number, url in enumerate(urls, 1):
        if args.limit and number > args.limit:
            return
        response = http_get(url)
        if response.status_code != 200:
            print(f"  ! {url} : HTTP {response.status_code}", file=sys.stderr)
            continue
        sheet = parse_notice(response.text, url)
        if sheet:
            yield sheet, url.rsplit("/", 1)[-1].removesuffix(".html")
        time.sleep(args.delay)


def main():
    parser = base_parser(__doc__)
    parser.add_argument("--delay", type=float, default=0.5, help="pause entre deux pages, en secondes")
    args = parser.parse_args()
    run(entries(args), args)


if __name__ == "__main__":
    main()
