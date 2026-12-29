#!/usr/bin/env python3
"""Create candidate sheets from the F-Droid repository index (sources/fdroid.yaml).

Data: https://f-droid.org/repo/index-v2.json (about 80 MB, cached in scripts/.cache).
Every F-Droid entry is an Android app: tags.type is "mobile".
"""

import json

from lsi_common import (base_parser, build_sheet, cached_download, categories_from_keywords, clean,
                        normalize_license, run)

INDEX_URL = "https://f-droid.org/repo/index-v2.json"
PACKAGE_URL = "https://f-droid.org/fr/packages/{package}/"

# F-Droid category -> taxonomy category. Vague F-Droid categories are left unmapped;
# keyword matching (lsi_common) is tried on the others.
CATEGORY_MAP = {
    "games": ("Puzzle Game", "Board Game", "Casual Game", "Educational Game", "Action Game", "Strategy Game",
              "Card Game", "Role-Playing Game", "Word Game", "Party Game", "Shooter Game", "Sport Game",
              "Platformer Game", "Visual Novel", "Game Helper", "Emulator", "Dice"),
    "messaging": ("Messaging", "Email", "Phone & SMS", "Voice & Video Chat", "Forum", "Social Network"),
    "office": ("Writing", "Note", "Calendar & Agenda", "Task", "Text Editor", "Schedule", "Contact"),
    "mapping": ("Navigation", "Public Transport", "Location Tracker & Sharer"),
    "multimedia": ("Multimedia", "Online Media Player", "Local Media Player", "Camera", "Gallery", "Podcast",
                   "Radio", "Audiobook", "Recorder", "Music Practice Tool", "Lyrics", "Ambient Sound"),
    "development": ("Development", "Code & Forge"),
    "security": ("Security", "Password & 2FA", "VPN & Proxy", "Firewall", "File Encryption & Vault", "Text Encryption"),
    "network": ("Connectivity", "Network Analyzer", "DNS & Hosts", "Remote Access"),
    "system-administration": ("App Manager", "App Store & Updater"),
    "data-science": ("AI Chat", "Science & Education", "OCR", "Speech Recognizer"),
    "design": ("Graphics", "Draw", "Wallpaper", "Icon Pack", "Theming"),
    "education": ("Educational Game",),
    "health": ("Sports & Health", "Health Manager", "Medication", "Mental Health", "Meditation", "Workout", "Diet"),
    "business": ("Finance Manager", "Wallet", "Market & Price", "Inventory"),
    "web": ("Browser", "Bookmark"),
    "storage": ("Cloud Storage & File Sync", "File Manager", "File Transfer"),
}
REVERSE_MAP = {label: cat for cat, labels in CATEGORY_MAP.items() for label in labels}
# Categories counted twice (e.g. Educational Game is a game and educational).
EXTRA = {"Educational Game": ["games", "education"]}


def localized(value, languages=("fr", "en-US", "en-GB", "en")):
    """Pick a language in an F-Droid localized dict."""
    if not isinstance(value, dict):
        return clean(value)
    for lang in languages:
        if value.get(lang):
            return clean(value[lang])
    return clean(next(iter(value.values()), None))


def latest_version(package):
    versions = (package.get("versions") or {}).values()
    best = max(versions, key=lambda v: v.get("manifest", {}).get("versionCode", 0), default=None)
    return best["manifest"].get("versionName") if best else None


def entries(index):
    for package_id, package in sorted(index["packages"].items()):
        meta = package["metadata"]
        name = localized(meta.get("name")) or package_id
        summary, long_description = localized(meta.get("summary")), localized(meta.get("description"))
        description = "\n\n".join(p for p in (summary, long_description) if p)

        f_cats = meta.get("categories") or []
        categories = [c for label in f_cats for c in (EXTRA.get(label) or [REVERSE_MAP.get(label)]) if c]
        categories += categories_from_keywords(f_cats) if not categories else []

        spdx, osi = normalize_license(meta.get("license"))
        links = {
            "issue_tracker": meta.get("issueTracker"),
            "changelog": meta.get("changelog"),
            "translation": meta.get("translation"),
            "author_website": meta.get("authorWebSite"),
            "donate": meta.get("donate"),
            "liberapay": meta.get("liberapay"),
            "open_collective": meta.get("openCollective"),
        }
        authors = [a for a in (clean(meta.get("authorName")),) if a]
        sheet = build_sheet(
            name, "F-Droid", PACKAGE_URL.format(package=package_id),
            description=description,
            website=meta.get("webSite"),
            repository=meta.get("sourceCode"),
            spdx=spdx, osi_approved=osi,
            platforms=["Android"], domains=f_cats,
            types=["mobile"], categories=categories,
            authors=authors,
            version=latest_version(package),
            links={k: v for k, v in links.items() if v},
            confidence="medium",
            notes=[f"identifiant de paquet Android : {package_id}"],
        )
        yield sheet, package_id


def main():
    parser = base_parser(__doc__)
    parser.add_argument("--refresh", action="store_true", help="retélécharger l'index F-Droid")
    args = parser.parse_args()
    with open(cached_download(INDEX_URL, "fdroid-index-v2.json", args.refresh), encoding="utf-8") as f:
        index = json.load(f)
    run(entries(index), args)


if __name__ == "__main__":
    main()
