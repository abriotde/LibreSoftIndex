"""Shared helpers for the source_*.py scripts.

Each source script turns the entries of one catalog into software sheets
(see schemas/software.schema.yaml) written to data/candidates/<login>.yaml.
Rules shared by all scripts:
  - never invent information: an unknown field is left empty and reported
    in review.notes;
  - `sources:` always holds the complete URL of the entry in the catalog;
  - a sheet already on disk for the same software is merged, not replaced.
"""

import argparse
import json
import re
import sys
import time
import unicodedata
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import requests
import yaml

ROOT = Path(__file__).resolve().parent.parent
CANDIDATES_DIR = ROOT / "data" / "candidates"
CACHE_DIR = ROOT / "scripts" / ".cache"
SCHEMA_FILE = ROOT / "schemas" / "software.schema.yaml"
USER_AGENT = "LibreSoftIndex-collector/0.1 (open-source software index)"

# SPDX identifiers of OSI-approved licenses (subset covering the common cases).
# An identifier outside this set gives osi_approved: null (to verify), never false.
OSI_SPDX = {
    "0BSD", "AFL-3.0", "AGPL-3.0-only", "AGPL-3.0-or-later", "Apache-1.1", "Apache-2.0",
    "APSL-2.0", "Artistic-2.0", "BSD-1-Clause", "BSD-2-Clause", "BSD-3-Clause", "BSL-1.0",
    "CAL-1.0", "CDDL-1.0", "CECILL-2.1", "CPAL-1.0", "ECL-2.0", "EPL-1.0", "EPL-2.0",
    "EUPL-1.1", "EUPL-1.2", "GPL-2.0-only", "GPL-2.0-or-later", "GPL-3.0-only",
    "GPL-3.0-or-later", "ISC", "LGPL-2.0-only", "LGPL-2.0-or-later", "LGPL-2.1-only",
    "LGPL-2.1-or-later", "LGPL-3.0-only", "LGPL-3.0-or-later", "MIT", "MIT-0", "MPL-1.1",
    "MPL-2.0", "MS-PL", "MS-RL", "NCSA", "OFL-1.1", "OSL-3.0", "PostgreSQL", "Python-2.0",
    "QPL-1.0", "Unlicense", "UPL-1.0", "Zlib", "ZPL-2.1",
}
# Deprecated SPDX identifiers still found in catalogs.
SPDX_ALIASES = {
    "GPL-2.0": "GPL-2.0-only", "GPL-2.0+": "GPL-2.0-or-later",
    "GPL-3.0": "GPL-3.0-only", "GPL-3.0+": "GPL-3.0-or-later",
    "LGPL-2.0": "LGPL-2.0-only", "LGPL-2.0+": "LGPL-2.0-or-later",
    "LGPL-2.1": "LGPL-2.1-only", "LGPL-2.1+": "LGPL-2.1-or-later",
    "LGPL-3.0": "LGPL-3.0-only", "LGPL-3.0+": "LGPL-3.0-or-later",
    "AGPL-3.0": "AGPL-3.0-only", "AGPL-3.0+": "AGPL-3.0-or-later",
}
NON_FREE_MARKERS = ("NonFree", "Proprietary", "LicenseRef-proprietary")

# Keywords (lower case, matched as substrings of tags/categories given by a catalog)
# -> category identifier of the taxonomy.
CATEGORY_KEYWORDS = {
    "games": ("jeu", "jeux", "game", "gaming", "emulator", "émulateur"),
    "messaging": ("messag", "chat", "email", "e-mail", "courriel", "mail", "sms", "visioconf", "voip", "irc", "xmpp", "matrix"),
    "office": ("bureautique", "office", "traitement de texte", "tableur", "word processor", "spreadsheet",
               "note", "agenda", "calendar", "productivity", "productivité", "tâche", "task", "pdf"),
    "mapping": ("cartograph", "map", "gps", "gis", "geospatial", "géospatial", "navigation", "openstreetmap", "sig"),
    "home-automation": ("domotique", "home automation", "smart home", "iot", "maison connectée"),
    "multimedia": ("multimédia", "multimedia", "audio", "vidéo", "video", "musique", "music", "photo", "image", "podcast", "radio", "streaming"),
    "development": ("développement", "development", "programmation", "programming", "ide", "compilat", "git", "devops", "ci/cd", "api"),
    "security": ("sécurité", "security", "privacy", "vie privée", "chiffrement", "encryption", "password", "mot de passe", "vpn", "2fa", "pare-feu", "firewall"),
    "network": ("réseau", "network", "dns", "proxy", "supervision", "monitoring"),
    "system-administration": ("administration", "sysadmin", "virtualisation", "virtualization", "conteneur", "container", "sauvegarde système", "configuration management"),
    "data-science": ("données", "data", "intelligence artificielle", "machine learning", "science", "statistique", "ia", "ai", "base de données", "database"),
    "design": ("graphisme", "graphic", "dessin", "draw", "cao", "cad", "3d", "design", "publication"),
    "education": ("éducation", "education", "e-learning", "enseignement", "apprentissage", "learning", "école"),
    "health": ("santé", "health", "médic", "medic", "sport", "fitness"),
    "business": ("gestion", "erp", "crm", "comptabilité", "accounting", "finance", "facturation", "invoice", "business"),
    "web": ("navigateur", "browser", "cms", "site web", "web server", "wiki", "blog"),
    "utilities": ("utilitaire", "utility", "utilities", "calculatrice", "calculator", "convertisseur", "converter",
                  "horloge", "clock", "minuteur", "timer", "chronomètre", "stopwatch"),
    "storage": ("stockage", "storage", "sauvegarde", "backup", "synchronisation", "sync", "cloud storage", "partage de fichiers", "file manager"),
}


def today():
    return date.today().isoformat()


def allowed_tags():
    """Controlled lists read from the schema (single source of truth)."""
    schema = yaml.safe_load(SCHEMA_FILE.read_text(encoding="utf-8"))
    props = schema["properties"]["tags"]["properties"]
    return (set(props["type"]["items"]["enum"]), set(props["category"]["items"]["enum"]),
            set(props["subcategory"]["items"]["enum"]))


ALLOWED_TYPES, ALLOWED_CATEGORIES, ALLOWED_SUBCATEGORIES = allowed_tags()

# Keywords -> sub-tag ("<category>/<sub>"), same matching rules as CATEGORY_KEYWORDS.
SUBCATEGORY_KEYWORDS = {
    "messaging/email": ("courriel", "email", "e-mail", "mail", "webmail"),
    "messaging/chat": ("chat", "messagerie instantanée", "instant messaging"),
    "messaging/voice-video": ("visioconférence", "videoconference", "voip", "appel vidéo"),
    "messaging/forum": ("forum",),
    "messaging/social-network": ("réseau social", "social network", "fediverse", "mastodon"),
    "office/notes": ("prise de notes", "notes", "note-taking"),
    "office/calendar": ("agenda", "calendrier", "calendar"),
    "office/tasks": ("tâches", "todo", "to-do", "gestion de tâches", "task"),
    "office/text-editor": ("éditeur de texte", "text editor"),
    "office/ebook-reader": ("liseuse", "ebook", "e-book"),
    "office/project-management": ("gestion de projet", "project management"),
    "mapping/navigation": ("navigation", "gps", "itinéraire", "routing"),
    "mapping/gis": ("sig", "gis", "géospatial", "geospatial"),
    "multimedia/media-player": ("lecteur multimédia", "lecteur audio", "lecteur vidéo", "media player", "lecteur de musique"),
    "multimedia/podcast": ("podcast",),
    "multimedia/radio": ("radio",),
    "development/ide-editor": ("ide", "éditeur de code", "code editor"),
    "development/version-control": ("git", "gestion de versions", "version control", "forge"),
    "development/ci-testing": ("intégration continue", "ci/cd", "test logiciel", "testing"),
    "security/password-manager": ("mot de passe", "gestionnaire de mots de passe", "password manager", "password"),
    "security/vpn-proxy": ("vpn", "proxy"),
    "security/firewall": ("pare-feu", "firewall"),
    "security/encryption": ("chiffrement", "encryption", "cryptage"),
    "network/dns": ("dns",),
    "system-administration/virtualization": ("virtualisation", "virtualization", "conteneur", "container"),
    "system-administration/configuration-management": ("gestion de configuration", "configuration management"),
    "system-administration/monitoring": ("supervision", "monitoring", "journalisation"),
    "data-science/database": ("base de données", "database", "sgbd"),
    "data-science/ocr": ("ocr", "reconnaissance de caractères"),
    "design/drawing": ("dessin", "drawing"),
    "education/e-learning": ("e-learning", "formation en ligne", "lms"),
    "web/browser": ("navigateur", "browser"),
    "web/cms": ("cms", "gestion de contenu", "content management"),
    "web/web-server": ("serveur web", "web server"),
    "storage/cloud-sync": ("synchronisation", "cloud storage", "stockage en ligne"),
    "storage/file-manager": ("gestionnaire de fichiers", "file manager"),
    "storage/backup": ("sauvegarde", "backup"),
}


# --------------------------------------------------------------------------- text

def clean(text):
    """Strip a catalog string; None when empty."""
    if text is None:
        return None
    text = str(text).replace("\r\n", "\n").strip()
    return text or None


def make_login(name):
    """CamelCase-like alphanumeric identifier, as in login: HomeAssistant."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    words = re.findall(r"[A-Za-z0-9]+", ascii_name)
    login = "".join(w if w[0].isupper() or any(c.isupper() for c in w[1:]) else w.capitalize() for w in words)
    return login or "Unnamed"


def slug(text):
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-") or "unnamed"


def normalize_license(raw):
    """Return (spdx or None, osi_approved or None)."""
    raw = clean(raw)
    if not raw:
        return None, None
    if any(m.lower() in raw.lower() for m in NON_FREE_MARKERS):
        return None, False
    spdx = SPDX_ALIASES.get(raw, raw)
    return spdx, (True if spdx in OSI_SPDX else None)


def repo_catalog(url):
    host = urlparse(url).netloc.lower()
    for key, name in (("github.com", "GitHub"), ("gitlab.com", "GitLab"), ("codeberg.org", "Codeberg"),
                      ("framagit.org", "Framagit"), ("sr.ht", "SourceHut"), ("bitbucket.org", "Bitbucket"),
                      ("salsa.debian.org", "Salsa")):
        if key in host:
            return name
    return "Repository"


def _keyword_in(word, text):
    """Match at a word start; short words (4 letters or fewer) must be whole words."""
    pattern = rf"(?<!\w){re.escape(word)}" + (r"(?!\w)" if len(word) <= 4 else "")
    return re.search(pattern, text) is not None


def subcategories_from_keywords(values):
    """Map free catalog tags/categories to sub-tags (keyword match)."""
    found = []
    for value in values or []:
        low = str(value).lower()
        for sub, words in SUBCATEGORY_KEYWORDS.items():
            if sub not in found and any(_keyword_in(w, low) for w in words):
                found.append(sub)
    return found


def categories_from_keywords(values):
    """Map free catalog tags/categories to taxonomy categories (keyword match)."""
    found = []
    for value in values or []:
        low = str(value).lower()
        for cat, words in CATEGORY_KEYWORDS.items():
            if cat not in found and any(_keyword_in(w, low) for w in words):
                found.append(cat)
    return found


# --------------------------------------------------------------------------- sheets

def _unique(items):
    """De-duplicate a list of unhashable items, keeping the order."""
    result = []
    for item in items:
        if item not in result:
            result.append(item)
    return result


def source_entry(catalog, url):
    return {"catalog": catalog, "url": url, "accessed": today()}


# --------------------------------------------------------------------------- score

# Catalogs that already curate their entries: a sheet found there is trusted (score 10).
CURATED_CATALOGS = {"Framalibre", "AlternativeTo", "Open Hub", "Wikidata", "SILL", "F-Droid"}
CURATED_SCORE = 10
# GitHub-only sheets: the score depends mainly on the number of stars (maximum 9, 10 is for curated catalogs).
STAR_POINTS = [(10000, 9), (3000, 8), (1000, 7), (300, 6), (100, 5), (30, 4), (10, 3), (3, 2)]


def stars_score(stars, pushed_days=None, documented=None):
    """Score 0-9 of a repository: stars first, minus 1 if idle for over 30 days, plus 1 if documented."""
    points = next((p for threshold, p in STAR_POINTS if (stars or 0) >= threshold), 0)
    if not points:
        return 0
    if pushed_days is not None and pushed_days > 30:
        points -= 1
    if documented:
        points += 1
    return max(0, min(9, points))


def sheet_score(sheet):
    """Score of a sheet from its sources (curated catalog: 10) or its repository metrics; None if unknown."""
    if any(s.get("catalog") in CURATED_CATALOGS for s in sheet.get("sources") or [] if isinstance(s, dict)):
        return CURATED_SCORE
    metrics = sheet.get("metrics") or {}
    if metrics.get("stars") is None:
        return None
    pushed_days = None
    if metrics.get("pushed_at"):
        try:
            pushed = datetime.fromisoformat(str(metrics["pushed_at"]).replace("Z", "+00:00"))
            pushed_days = (datetime.now(timezone.utc) - pushed).days
        except ValueError:
            pass
    return stars_score(metrics["stars"], pushed_days, sheet.get("documentation"))


def build_sheet(name, source_catalog, source_url, *, description=None, website=None, repository=None,
                spdx=None, osi_approved=None, license_name=None, platforms=(), domains=(),
                types=(), categories=(), subcategories=(), organizations=(), authors=(), alternatives=(),
                version=None, links=None, extra_sources=(), confidence="medium", notes=(),
                score=None, metrics=None, repository_kind=None, documentation=None):
    """Build a software sheet. `source_url` is the complete URL of the catalog entry."""
    types = [t for t in dict.fromkeys(types) if t in ALLOWED_TYPES]
    categories = [c for c in dict.fromkeys(categories) if c in ALLOWED_CATEGORIES]
    subcategories = [s for s in dict.fromkeys(subcategories) if s in ALLOWED_SUBCATEGORIES]
    # a sub-tag implies its category
    categories += [c for c in dict.fromkeys(s.split("/")[0] for s in subcategories) if c not in categories]
    notes = list(notes)
    if not types:
        notes.append("tags.type manquant : à renseigner")
    if not categories:
        notes.append("tags.category manquant : à renseigner")
    if not spdx and not license_name:
        notes.append("licence absente de la source : à vérifier sur le dépôt")
    elif osi_approved is None:
        notes.append("reconnaissance OSI de la licence à vérifier")
    if not repository:
        notes.append("dépôt de code absent de la source")
    notes.append("licence et dépôt à recouper avec le dépôt réel (collector skill, étapes 4-5)")

    license_block = {"spdx": spdx, "osi_approved": osi_approved}
    if license_name:
        license_block["name"] = license_name

    sources = [source_entry(source_catalog, source_url)]
    if repository:
        sources.append(source_entry(repo_catalog(repository), repository))
    sources += list(extra_sources)
    unique = {}
    for s in sources:
        unique.setdefault(_norm_url(s["url"]), s)
    sources = list(unique.values())

    sheet = {
        "login": make_login(name),
        "name": name,
        "type": "software",
        "score": score,
        "description": clean(description),
        "website": clean(website),
        "repository": clean(repository),
        "license": license_block,
        "platforms": list(dict.fromkeys(platforms)),
        "domains": list(dict.fromkeys(domains)),
        "tags": {"type": types, "category": categories, **({"subcategory": subcategories} if subcategories else {})},
        "organizations": _unique([{"name": o} if isinstance(o, str) else o for o in organizations]),
        "authors": list(dict.fromkeys(authors)),
        "relations": {"alternatives": list(dict.fromkeys(alternatives)), "forks": [], "dependencies": []},
        "version": clean(version),
        "links": links or {},
        "metrics": metrics or {},
        "repository_kind": repository_kind,
        "documentation": documentation,
        "sources": sources,
        "review": {"status": "pending", "confidence": confidence, "notes": notes},
    }
    if sheet["score"] is None:
        sheet["score"] = sheet_score(sheet)
    # drop empty optional keys (the tags block and relations are always kept)
    for key in ("score", "description", "website", "repository", "platforms", "domains", "organizations",
                "authors", "version", "links", "metrics", "repository_kind", "documentation"):
        if sheet[key] in (None, "", [], {}):
            del sheet[key]
    return sheet


def _norm_url(url):
    return re.sub(r"^https?://(www\.)?", "", (url or "").lower()).rstrip("/")


def known_repositories(directory):
    """Normalized repository URL -> file name, for the sheets already in `directory`."""
    try:
        loader = yaml.CSafeLoader
    except AttributeError:
        loader = yaml.SafeLoader
    known = {}
    for path in Path(directory).glob("*.yaml"):
        try:
            data = yaml.load(path.read_text(encoding="utf-8"), Loader=loader)
        except (yaml.YAMLError, OSError):
            continue
        if isinstance(data, dict) and data.get("repository"):
            known[_norm_url(data["repository"]).removesuffix(".git")] = path.name
    return known


def same_software(a, b):
    """Two sheets designate the same software: same repository, website or catalog URL."""
    for key in ("repository", "website"):
        if a.get(key) and _norm_url(a.get(key)) == _norm_url(b.get(key)):
            return True
    urls_a = {_norm_url(s["url"]) for s in a.get("sources", [])}
    urls_b = {_norm_url(s["url"]) for s in b.get("sources", [])}
    return bool(urls_a & urls_b)


def merge_sheets(old, new):
    """Fill the gaps of `old` with `new`; never overwrite an existing value."""
    merged = dict(old)
    for key, value in new.items():
        if key == "sources":
            seen = {_norm_url(s["url"]) for s in merged.get("sources", [])}
            merged["sources"] = merged.get("sources", []) + [s for s in value if _norm_url(s["url"]) not in seen]
        elif key == "review":
            continue
        elif key == "score":
            merged["score"] = max(merged.get("score") or 0, value or 0)
        elif isinstance(value, dict):
            sub = dict(merged.get(key) or {})
            for k, v in value.items():
                if isinstance(v, list):
                    current = sub.get(k) or []
                    sub[k] = current + [i for i in v if i not in current]
                elif sub.get(k) in (None, "", []):
                    sub[k] = v
            merged[key] = sub
        elif isinstance(value, list):
            current = merged.get(key) or []
            extra = [i for i in value if i not in current]
            merged[key] = current + extra
        elif merged.get(key) in (None, "", []):
            merged[key] = value
    return merged


# --------------------------------------------------------------------------- output

class _Dumper(yaml.SafeDumper):
    pass


def _str_representer(dumper, data):
    style = "|" if "\n" in data else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", data, style=style)


_Dumper.add_representer(str, _str_representer)


def dump_yaml(sheet):
    return yaml.dump(sheet, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=100)


def write_sheet(sheet, out_dir, disambiguator=None, apply=False):
    """Write the sheet (only when apply is True), merging with an existing one for the same software.

    Returns (action, path) with action "created", "merged" or "unchanged".
    """
    base = slug(sheet["login"])
    candidates = [out_dir / f"{base}.yaml"]
    if disambiguator:
        candidates.append(out_dir / f"{base}-{slug(disambiguator)}.yaml")

    def save(path, content):
        if apply:
            out_dir.mkdir(parents=True, exist_ok=True)
            path.write_text(dump_yaml(content), encoding="utf-8")

    for path in candidates:
        if not path.exists():
            sheet = dict(sheet)
            if path != candidates[0]:
                sheet["login"] = f"{sheet['login']}-{slug(disambiguator)}"
            save(path, sheet)
            return "created", path
        old = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if same_software(old, sheet):
            merged = merge_sheets(old, sheet)
            if merged == old:
                return "unchanged", path
            save(path, merged)
            return "merged", path
    print(f"  ! collision non résolue pour {sheet['name']} : fiche ignorée", file=sys.stderr)
    return "unchanged", candidates[-1]


# --------------------------------------------------------------------------- network

def http_get(url, *, session=None, retries=3, timeout=60, **kwargs):
    session = session or requests
    headers = {"User-Agent": USER_AGENT, **kwargs.pop("headers", {})}
    for attempt in range(retries):
        try:
            response = session.get(url, headers=headers, timeout=timeout, **kwargs)
        except requests.RequestException as error:
            if attempt == retries - 1:
                raise
            time.sleep(2 ** attempt)
            continue
        if response.status_code in (429, 500, 502, 503, 504) and attempt < retries - 1:
            time.sleep(2 ** attempt * 2)
            continue
        return response
    return response


def cached_download(url, name, refresh=False):
    """Download a large file once into scripts/.cache and reuse it."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = CACHE_DIR / name
    if refresh or not path.exists():
        print(f"Téléchargement de {url} ...", file=sys.stderr)
        response = http_get(url, timeout=300, stream=True)
        response.raise_for_status()
        part = path.with_name(path.name + ".part")
        try:
            with open(part, "wb") as f:
                for chunk in response.iter_content(1 << 20):
                    f.write(chunk)
            expected = int(response.headers.get("Content-Length", 0))
            if expected and part.stat().st_size != expected:
                raise OSError(f"téléchargement incomplet ({part.stat().st_size}/{expected} octets)")
            part.replace(path)  # the final name only ever holds a complete file
        finally:
            part.unlink(missing_ok=True)
    return path


def load_cached_json(url, name, refresh=False):
    """JSON of a cached download; a corrupt cache file is downloaded again once."""
    for attempt in (1, 2):
        path = cached_download(url, name, refresh or attempt == 2)
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except json.JSONDecodeError:
            if attempt == 2:
                raise
            print(f"Cache {path.name} corrompu : nouveau téléchargement.", file=sys.stderr)


# --------------------------------------------------------------------------- CLI

class _Parser(argparse.ArgumentParser):
    """Prints the simulation/apply banner as soon as the arguments are read.

    A script whose --apply does something other than writing into --out sets `apply_message`
    (a function of the parsed arguments) to say what really happens."""

    apply_message = None

    def parse_args(self, *args, **kwargs):
        parsed = super().parse_args(*args, **kwargs)
        if parsed.apply:
            text = self.apply_message(parsed) if self.apply_message else f"les fiches seront ÉCRITES dans {parsed.out}"
            print(f"/!\\ ATTENTION : --apply activé, {text}", file=sys.stderr)
        else:
            print("Mode simulation : rien ne sera écrit. Ajouter l'option --apply pour appliquer les changements.")
        return parsed


def base_parser(description):
    parser = _Parser(description=description)
    parser.add_argument("--limit", type=int, default=0, help="nombre maximal de fiches (0 = toutes)")
    parser.add_argument("--out", type=Path, default=CANDIDATES_DIR, help="dossier de sortie (défaut : data/candidates)")
    parser.add_argument("--apply", action="store_true",
                        help="écrit les fiches (sans cette option : simulation, rien n'est écrit)")
    parser.add_argument("--show", action="store_true", help="affiche aussi le YAML de chaque fiche")
    return parser


def run(entries, args):
    """Process every (sheet, disambiguator) pair; write only with --apply, else simulate."""
    counts = {"created": 0, "merged": 0, "unchanged": 0}
    for number, (sheet, disambiguator) in enumerate(entries, 1):
        if args.limit and number > args.limit:
            break
        action, path = write_sheet(sheet, args.out, disambiguator, apply=args.apply)
        counts[action] += 1
        if not args.apply:
            print(f"[simulation] {action:<9} {path}")
            if args.show:
                print(dump_yaml(sheet))
                print("---")
    summary = (f"{counts['created']} créées, {counts['merged']} fusionnées, "
               f"{counts['unchanged']} inchangées -> {args.out}")
    print(summary if args.apply else f"Simulation : {summary}\nRien n'a été écrit ; relancer avec --apply pour écrire.")
