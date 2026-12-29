#!/usr/bin/env python3
"""Create candidate sheets from the SILL (sources/sill.yaml).

Data: https://code.gouv.fr/sill/api/sill.json (cached in scripts/.cache).
Besides the SILL page, the identifiers listed by the SILL (Wikidata, GitHub,
Comptoir du Libre, Framalibre...) are recorded as additional sources.
"""

from urllib.parse import quote

from lsi_common import (base_parser, build_sheet, load_cached_json, categories_from_keywords, clean,
                        normalize_license, run, source_entry, subcategories_from_keywords)

SILL_URL = "https://code.gouv.fr/sill/api/sill.json"
DETAIL_URL = "https://code.gouv.fr/sill/detail?name={name}"

# SILL category -> (tag types, tags "<category>" or "<category>/<sub>")
CATEGORY_MAP = {
    "Web Applications": (["web-app"], []),
    "Desktop Applications": (["desktop"], []),
    "Operating Systems": (["os"], []),
    "Web Frameworks": (["library"], ["development/web-framework"]),
    "Web Servers": (["server"], ["web/web-server"]),
    "Testing & CI/CD": ([], ["development/ci-testing"]),
    "Other Development Tools": ([], ["development"]),
    "IDEs & Text Editors": ([], ["development/ide-editor"]),
    "Programming Languages": ([], ["development/programming-language"]),
    "Version Control": ([], ["development/version-control"]),
    "Project Management & Collaboration": ([], ["office/project-management"]),
    "Office & Productivity": ([], ["office"]),
    "Security & Privacy": ([], ["security"]),
    "Databases": ([], ["data-science/database"]),
    "Virtualization & Containers": ([], ["system-administration/virtualization"]),
    "Configuration Management": ([], ["system-administration/configuration-management"]),
    "Monitoring & Logging": ([], ["system-administration/monitoring"]),
    "API Management & Networking": ([], ["network/api-networking"]),
    "Content Management Systems": ([], ["web/cms"]),
    "Web Browsers & Extensions": ([], ["web/browser"]),
    "GeoSpatial": ([], ["mapping/gis"]),
    "Email Clients & Servers": ([], ["messaging/email"]),
    "E-Learning & Education": ([], ["education/e-learning"]),
}
PLATFORM_TYPES = {"desktop": "desktop", "cloud": "server", "mobile": "mobile"}
OS_NAMES = {"linux": "Linux", "windows": "Windows", "mac": "macOS", "android": "Android", "ios": "iOS"}
IDENTIFIER_CATALOGS = {"wikidata": "Wikidata", "GitHub": "GitHub", "GitLab": "GitLab",
                       "ComptoirDuLibre": "Comptoir du Libre", "FramaLibre": "Framalibre", "cnll": "CNLL"}


def pick(value):
    """Some SILL names are localized dicts ({"fr": ...})."""
    if isinstance(value, dict):
        return clean(value.get("fr") or value.get("en") or next(iter(value.values()), None))
    return clean(value)


def entries(data):
    for item in data:
        name = clean(item.get("name"))
        if not name:
            continue
        ext = item.get("softwareExternalData") or {}
        spdx, osi = normalize_license(item.get("license"))

        types, tags = [], []
        for label in item.get("categories") or []:
            t, c = CATEGORY_MAP.get(label, ([], []))
            types += t
            tags += c
        categories = [c for c in tags if "/" not in c]
        subcategories = [c for c in tags if "/" in c]
        types += [PLATFORM_TYPES[p] for p in item.get("runtimePlatforms") or [] if p in PLATFORM_TYPES]
        keywords = [k for k in item.get("keywords") or [] if isinstance(k, str)]
        if not tags:
            categories = categories_from_keywords(keywords)
            subcategories = subcategories_from_keywords(keywords)

        platforms = [label for key, label in OS_NAMES.items() if (item.get("operatingSystems") or {}).get(key)]
        organizations = [{"name": p["name"], "role": "service-provider", "url": p.get("url")}
                         for p in item.get("serviceProviders") or [] if p.get("name")]
        organizations = [{k: v for k, v in o.items() if v} for o in organizations]
        authors = [a["name"] for a in ext.get("authors") or [] if a.get("name")]
        alternatives = [pick(s["name"]) for s in item.get("similarExternalSoftwares") or [] if s.get("name")]

        extra = []
        for ident in ext.get("identifiers") or []:
            catalog = IDENTIFIER_CATALOGS.get((ident.get("subjectOf") or {}).get("additionalType"))
            if catalog and ident.get("url") and ident.get("additionalType") != "User":
                extra.append(source_entry(catalog, ident["url"]))

        notes = []
        if item.get("isStillInObservation"):
            notes.append("logiciel en observation au SILL (pas encore recommandé)")
        links = {"programming_languages": ext.get("programmingLanguages")}
        version = (item.get("latestVersion") or {}).get("semVer") or (ext.get("latestVersion") or {}).get("version")
        sheet = build_sheet(
            name, "SILL", DETAIL_URL.format(name=quote(name)),
            description=item.get("description"),
            website=ext.get("url"),
            repository=ext.get("codeRepositoryUrl"),
            spdx=spdx, osi_approved=osi,
            platforms=platforms,
            domains=[*(item.get("categories") or []), *keywords],
            types=types, categories=categories, subcategories=subcategories,
            organizations=organizations, authors=authors, alternatives=alternatives,
            version=version,
            links={k: v for k, v in links.items() if v},
            extra_sources=extra,
            confidence="high" if ext.get("codeRepositoryUrl") and spdx else "medium",
            notes=notes,
        )
        yield sheet, f"sill-{item.get('id')}"


def main():
    parser = base_parser(__doc__)
    parser.add_argument("--refresh", action="store_true", help="retélécharger le SILL")
    args = parser.parse_args()
    data = load_cached_json(SILL_URL, "sill.json", args.refresh)
    run(entries(data), args)


if __name__ == "__main__":
    main()
