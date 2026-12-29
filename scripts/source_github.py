#!/usr/bin/env python3
"""Create candidate sheets from GitHub repositories (sources/github.yaml), through the search API.

GitHub holds millions of repositories, most of them are not software: the script filters hard.
Kept: not a fork, not archived, not a mirror or template, pushed in the last --pushed-days (30),
at least --min-stars (3) stars, and a license detected by GitHub and recognized as open source.
Repositories that are obviously not software (awesome-lists, dotfiles, courses, tutorials, profile
READMEs...) are dropped by name, topics and description. What a script cannot judge (is there a
documentation? is it really a software?) is left as `repository_kind: unknown` for the repo-checker
agent (scripts/check_repos.py).

The score is based on the stars (lsi_common.stars_score). Repositories already present in the
output folder (same repository URL) are skipped.

Select what to collect with --topic, --language and --query (GitHub search qualifiers or words).
GitHub answers at most 1000 results per query: without --topic/--query the most starred
repositories come first. Rate limit: 10 search requests per minute, 30 with a GITHUB_TOKEN
environment variable (a token needs no permission for public repositories).
"""

import os
import re
import sys
import time
from datetime import date, timedelta

from lsi_common import (ALLOWED_CATEGORIES, CATEGORY_KEYWORDS, SUBCATEGORY_KEYWORDS, base_parser, build_sheet, clean,
                        http_get, known_repositories, normalize_license, run, _norm_url)

SEARCH_URL = "https://api.github.com/search/repositories"

# Topics of a repository that make it obviously not a software.
NOT_SOFTWARE_TOPICS = {
    "awesome", "awesome-list", "awesome-lists", "curated-list", "dotfiles", "dotfile", "tutorial", "tutorials",
    "course", "courses", "leetcode", "interview", "interview-questions", "cheatsheet", "cheatsheets", "cheat-sheet",
    "roadmap", "books", "book", "resume", "cv", "portfolio", "personal-website", "blog", "dataset", "datasets",
    "papers", "homework", "assignment", "exercises", "learning-resources", "free-programming-books", "workshop",
    "lecture-notes", "boilerplate", "starter-template", "100daysofcode",
}
NOT_SOFTWARE_NAME = re.compile(r"(^|[-_.])(awesome|dotfiles|cheatsheets?|tutorials?|leetcode|interview|roadmap|homework|portfolio)([-_.]|$)", re.I)
NOT_SOFTWARE_DESCRIPTION = re.compile(r"curated list|list of awesome|my dotfiles|personal website|lecture notes|course material|my solutions to", re.I)
# Topics -> tags.type (indicative: noted as to be checked).
TOPIC_TYPES = {
    "cli": "cli", "command-line": "cli", "command-line-tool": "cli", "terminal": "cli", "tui": "cli",
    "android": "mobile", "ios": "mobile", "android-app": "mobile", "mobile-app": "mobile",
    "library": "library", "framework": "library", "sdk": "library", "npm-package": "library", "crate": "library",
    "firmware": "firmware", "driver": "driver", "embedded": "embedded", "arduino": "embedded", "esp32": "embedded",
    "operating-system": "os", "kernel": "os", "linux-distribution": "os",
    "desktop": "desktop", "desktop-app": "desktop", "gui": "desktop", "electron": "desktop", "qt": "desktop", "gtk": "desktop",
    "web-app": "web-app", "webapp": "web-app", "self-hosted": "server", "selfhosted": "server", "server": "server",
    "vscode-extension": "plugin", "browser-extension": "plugin", "chrome-extension": "plugin",
    "firefox-addon": "plugin", "plugin": "plugin", "hardware": "hardware", "open-hardware": "hardware",
}


def not_software_reason(item):
    """Why a repository is obviously not a software, or None."""
    name = item["name"]
    topics = set(item.get("topics") or [])
    if item.get("is_template"):
        return "modèle de dépôt"
    owner = item["owner"]
    # a user's profile README repository is named like the user; an organization's namesake repository is real software
    if (owner.get("type") == "User" and name.lower() == owner["login"].lower()) or name in (".github", ".gitlab") \
            or name.endswith(".github.io"):
        return "dépôt de profil ou de site personnel"
    if topics & NOT_SOFTWARE_TOPICS:
        return f"topic {sorted(topics & NOT_SOFTWARE_TOPICS)[0]}"
    if NOT_SOFTWARE_NAME.search(name):
        return "nom évoquant une liste, un cours ou une configuration"
    if NOT_SOFTWARE_DESCRIPTION.search(item.get("description") or ""):
        return "description évoquant une liste, un cours ou une configuration"
    return None


def exact_tags(topics):
    """(categories, sub-tags) whose keyword IS one of the topics. Substring matching is too noisy on
    free GitHub topics (\"self-learning\" is not \"education\"): a wrong tag is worse than a missing one."""
    topics = {t.lower() for t in topics}
    categories = [c for c, words in CATEGORY_KEYWORDS.items() if c in ALLOWED_CATEGORIES and (c in topics or topics & set(words))]
    subs = [s for s, words in SUBCATEGORY_KEYWORDS.items() if topics & set(words)]
    return categories, subs


class GitHub:
    """Minimal GitHub search client that respects the rate limit."""

    def __init__(self, token):
        self.headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
        if token:
            self.headers["Authorization"] = f"Bearer {token}"

    def search(self, query, page=1, per_page=100):
        while True:
            response = http_get(SEARCH_URL, headers=self.headers, params={
                "q": query, "sort": "stars", "order": "desc", "per_page": per_page, "page": page})
            remaining = int(response.headers.get("X-RateLimit-Remaining", 1))
            reset = int(response.headers.get("X-RateLimit-Reset", 0))
            if response.status_code in (403, 429) and ("rate limit" in response.text.lower() or remaining == 0):
                wait = max(5, min(reset - int(time.time()) + 1, 120)) if reset else 60
                print(f"  limite de débit GitHub atteinte : pause de {wait} s", file=sys.stderr)
                time.sleep(wait)
                continue
            if response.status_code == 422:
                sys.exit(f"GitHub : requête refusée ({response.json().get('message')}) : {query}")
            response.raise_for_status()
            if remaining == 0:  # next call would be refused: wait for the window to reopen
                time.sleep(max(1, min(reset - int(time.time()) + 1, 70)))
            return response.json()


def queries(args, client):
    """Search queries covering the requested star range, each answering at most 1000 results."""
    cutoff = (date.today() - timedelta(days=args.pushed_days)).isoformat()
    base = f"fork:false archived:false mirror:false template:false pushed:>={cutoff}"
    for topic in args.topic or []:
        base += f" topic:{topic}"
    if args.language:
        base += f" language:{args.language}"
    if args.query:
        base += f" {args.query}"
    if args.limit and args.limit <= 1000:
        yield f"{base} stars:>={args.min_stars}"
        return
    # no small limit: cut the star range until each slice holds at most 1000 results
    stack = [(args.min_stars, 10_000_000)]
    while stack:
        low, high = stack.pop(0)
        query = f"{base} stars:{low}..{high}"
        total = client.search(query, per_page=1)["total_count"]
        if total <= 1000 or low >= high:
            if total > 1000:
                print(f"  ! {low} étoiles : {total} résultats, seuls les 1000 premiers sont lus", file=sys.stderr)
            if total:
                yield query
        else:
            middle = (low + high) // 2 if high < 100_000 else int((low * high) ** 0.5)
            stack = [(middle + 1, high), (low, middle)] + stack


def entries(args):
    client = GitHub(os.environ.get("GITHUB_TOKEN"))
    known = known_repositories(args.out) if args.out.is_dir() else {}
    stats = {"seen": 0, "known": 0, "no_license": 0, "not_software": 0}
    produced = 0
    for query in queries(args, client):
        page = 1
        while True:
            result = client.search(query, page=page)
            items = result.get("items", [])
            for item in items:
                stats["seen"] += 1
                if _norm_url(item["html_url"]) in known:
                    stats["known"] += 1
                    continue
                spdx, osi = normalize_license((item.get("license") or {}).get("spdx_id"))
                if (not spdx or spdx == "NOASSERTION" or osi is not True) and not args.any_license:
                    stats["no_license"] += 1
                    continue
                reason = not_software_reason(item)
                if reason:
                    stats["not_software"] += 1
                    if args.show_skipped:
                        print(f"  écarté {item['full_name']} : {reason}", file=sys.stderr)
                    continue
                produced += 1
                yield make_sheet(item, spdx, osi), item["full_name"].replace("/", "-")
                if args.limit and produced >= args.limit:
                    report(stats)
                    return
            if len(items) < 100 or page >= 10:
                break
            page += 1
    report(stats)


def report(stats):
    print(f"GitHub : {stats['seen']} dépôts lus, {stats['known']} déjà connus, {stats['no_license']} sans licence "
          f"open source détectée, {stats['not_software']} manifestement hors logiciel.", file=sys.stderr)


def make_sheet(item, spdx, osi):
    topics = item.get("topics") or []
    owner = item["owner"]
    homepage = clean(item.get("homepage"))
    if homepage and not homepage.startswith("http"):
        homepage = "https://" + homepage
    types = [TOPIC_TYPES[t] for t in topics if t in TOPIC_TYPES]
    notes = ["documentation et nature du dépôt (logiciel ou non) non vérifiées : à confirmer avec check_repos.py"]
    if types:
        notes.append("tags.type déduit des topics GitHub : à vérifier")
    categories, subcategories = exact_tags(topics)
    return build_sheet(
        item["name"], "GitHub", item["html_url"],
        description=item.get("description"),
        website=homepage,
        repository=item["html_url"],
        spdx=spdx, osi_approved=osi,
        domains=topics,
        types=types,
        categories=categories,
        subcategories=subcategories,
        organizations=[owner["login"]] if owner.get("type") == "Organization" else (),
        authors=[owner["login"]] if owner.get("type") != "Organization" else (),
        metrics={"platform": "github", "stars": item["stargazers_count"], "forks": item["forks_count"],
                 "pushed_at": item["pushed_at"], "created_at": item["created_at"], "topics": topics,
                 "language": item.get("language")},
        repository_kind="unknown",
        confidence="low", notes=notes,
    )


def main():
    parser = base_parser(__doc__)
    parser.set_defaults(limit=30)
    parser.add_argument("--topic", action="append", help="topic GitHub (répétable), ex. home-automation")
    parser.add_argument("--language", help="langage principal, ex. Python")
    parser.add_argument("--query", help="mots-clés ou qualificatifs GitHub supplémentaires")
    parser.add_argument("--min-stars", type=int, default=3, help="étoiles minimales (défaut 3)")
    parser.add_argument("--pushed-days", type=int, default=30, help="dernier push il y a au plus N jours (défaut 30)")
    parser.add_argument("--any-license", action="store_true", help="garde aussi les dépôts sans licence open source détectée")
    parser.add_argument("--show-skipped", action="store_true", help="affiche les dépôts écartés comme hors logiciel")
    args = parser.parse_args()
    run(entries(args), args)


if __name__ == "__main__":
    main()
