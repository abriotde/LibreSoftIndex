#!/usr/bin/env python3
"""Create candidate sheets from the F-Droid repository index (sources/fdroid.yaml).

Data: https://f-droid.org/repo/index-v2.json (about 80 MB, cached in scripts/.cache).
Every F-Droid entry is an Android app: tags.type is "mobile".
"""


from lsi_common import (base_parser, build_sheet, load_cached_json, categories_from_keywords, clean,
                        normalize_license, run, subcategories_from_keywords)

INDEX_URL = "https://f-droid.org/repo/index-v2.json"
PACKAGE_URL = "https://f-droid.org/fr/packages/{package}/"

# F-Droid category -> taxonomy tags: "<category>" or "<category>/<sub>".
# Vague F-Droid categories (System, Internet, Reading...) are left unmapped;
# keyword matching (lsi_common) is tried when nothing maps.
LABEL_MAP = {
    # games
    "Puzzle Game": ["games/puzzle"], "Board Game": ["games/board"], "Casual Game": ["games/casual"],
    "Educational Game": ["games/educational", "education"], "Action Game": ["games/action"],
    "Strategy Game": ["games/strategy"], "Card Game": ["games/card"], "Role-Playing Game": ["games/role-playing"],
    "Word Game": ["games/word"], "Party Game": ["games/party"], "Shooter Game": ["games/shooter"],
    "Sport Game": ["games/sport"], "Platformer Game": ["games/platformer"], "Visual Novel": ["games/visual-novel"],
    "Game Helper": ["games/game-helper"], "Dice": ["games/game-helper"], "Emulator": ["games/emulator"],
    # messaging
    "Messaging": ["messaging/chat"], "Email": ["messaging/email"], "Phone & SMS": ["messaging/phone-sms"],
    "Voice & Video Chat": ["messaging/voice-video"], "Forum": ["messaging/forum"],
    "Social Network": ["messaging/social-network"],
    # office
    "Writing": ["office/writing"], "Note": ["office/notes"], "Calendar & Agenda": ["office/calendar"],
    "Schedule": ["office/calendar"], "Task": ["office/tasks"], "Text Editor": ["office/text-editor"],
    "Contact": ["office/contacts"], "Ebook Reader": ["office/ebook-reader"],
    # mapping
    "Navigation": ["mapping/navigation"], "Public Transport": ["mapping/public-transport"],
    "Location Tracker & Sharer": ["mapping/location-sharing"],
    # multimedia
    "Multimedia": ["multimedia"], "Local Media Player": ["multimedia/media-player"],
    "Online Media Player": ["multimedia/streaming"], "Camera": ["multimedia/camera"],
    "Gallery": ["multimedia/gallery"], "Podcast": ["multimedia/podcast"], "Radio": ["multimedia/radio"],
    "Audiobook": ["multimedia/audiobook"], "Recorder": ["multimedia/recorder"],
    "Music Practice Tool": ["multimedia/music-tools"], "Lyrics": ["multimedia/lyrics"],
    "Ambient Sound": ["multimedia/ambient-sound"],
    # development
    "Development": ["development"], "Code & Forge": ["development/version-control"],
    # security
    "Security": ["security"], "Password & 2FA": ["security/password-manager"], "VPN & Proxy": ["security/vpn-proxy"],
    "Firewall": ["security/firewall"], "File Encryption & Vault": ["security/encryption"],
    "Text Encryption": ["security/encryption"],
    # network
    "Connectivity": ["network/connectivity"], "Network Analyzer": ["network/analyzer"],
    "DNS & Hosts": ["network/dns"], "Remote Access": ["network/remote-access"],
    # system administration
    "App Manager": ["system-administration/app-manager"], "App Store & Updater": ["system-administration/app-manager"],
    # data and science
    "AI Chat": ["data-science/ai-chat"], "Science & Education": ["data-science"], "OCR": ["data-science/ocr"],
    "Speech Recognizer": ["data-science/speech-recognition"], "Text to Speech": ["data-science/text-to-speech"],
    # design
    "Graphics": ["design/graphics"], "Draw": ["design/drawing"], "Wallpaper": ["design/wallpaper"],
    "Icon Pack": ["design/icon-pack"], "Theming": ["design/theming"],
    # health
    "Sports & Health": ["health"], "Health Manager": ["health/health-tracking"], "Medication": ["health/medication"],
    "Mental Health": ["health/mental-health"], "Meditation": ["health/mental-health"],
    "Workout": ["health/fitness"], "Diet": ["health/diet"],
    # business
    "Finance Manager": ["business/finance"], "Wallet": ["business/wallet"], "Market & Price": ["business/market"],
    "Inventory": ["business/inventory"],
    # web
    "Browser": ["web/browser"], "Bookmark": ["web/bookmark"],
    # storage
    "Cloud Storage & File Sync": ["storage/cloud-sync"], "File Manager": ["storage/file-manager"],
    "File Transfer": ["storage/file-transfer"],
    # utilities
    "Calculator": ["utilities"], "Unit Convertor": ["utilities"], "Clock": ["utilities"],
    "Alarm Clock": ["utilities"], "Timer": ["utilities"], "Stopwatch": ["utilities"],
    "Flashlight": ["utilities"], "Battery": ["utilities"], "Volume": ["utilities"], "Clipboard": ["utilities"],
}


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
        tags = [t for label in f_cats for t in LABEL_MAP.get(label, [])]
        categories = [t for t in tags if "/" not in t]
        subcategories = [t for t in tags if "/" in t]
        if not tags:
            categories = categories_from_keywords(f_cats)
            subcategories = subcategories_from_keywords(f_cats)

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
            types=["mobile"], categories=categories, subcategories=subcategories,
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
    data = load_cached_json(INDEX_URL, "fdroid-index-v2.json", args.refresh)
    run(entries(data), args)


if __name__ == "__main__":
    main()
