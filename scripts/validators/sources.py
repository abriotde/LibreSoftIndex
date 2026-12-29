"""`sources:` entries: complete URLs, valid dates, coherence with the repository.

--check-urls adds a network check (HEAD request, one per URL, with a pause): slow, off by default.
"""

import time
from datetime import date, datetime
from urllib.parse import urlparse

import requests

from lsi_common import USER_AGENT, _norm_url, repo_catalog

from . import ERROR, WARNING, Issue
from .semantic import is_url


def _as_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


def reachable(url):
    """(ok, detail) for one URL; some servers refuse HEAD, hence the GET fallback."""
    headers = {"User-Agent": USER_AGENT}
    try:
        response = requests.head(url, headers=headers, timeout=15, allow_redirects=True)
        if response.status_code in (403, 405, 501):
            response = requests.get(url, headers=headers, timeout=15, stream=True)
        return response.status_code < 400, f"HTTP {response.status_code}"
    except requests.RequestException as error:
        return False, type(error).__name__


def validate(path, data, ctx):
    issues = []
    sources = data.get("sources")
    if not isinstance(sources, list) or not sources:
        return [Issue(path, ERROR, "sources.none", "aucune source : la fiche doit citer ses sources (LSI-GEN-F-005)")]

    seen = set()
    for number, source in enumerate(sources, 1):
        if not isinstance(source, dict):
            continue  # structure errors belong to the schema validator
        url = source.get("url")
        where = f"source {number} ({source.get('catalog')})"
        if url:
            if not is_url(url):
                issues.append(Issue(path, ERROR, "sources.bad-url", f"{where} : « {url} » n'est pas une URL valide (http, https ou git)"))
            elif urlparse(str(url)).path in ("", "/") and not urlparse(str(url)).query:
                issues.append(Issue(path, WARNING, "sources.incomplete-url",
                                    f"{where} : URL de page d'accueil, pas l'URL complète de l'entrée ({url})"))
            key = _norm_url(url)
            if key in seen:
                issues.append(Issue(path, WARNING, "sources.duplicate", f"{where} : URL en double ({url})"))
            seen.add(key)
        accessed = source.get("accessed")
        if accessed is not None:
            parsed = _as_date(accessed)
            if parsed is None:
                issues.append(Issue(path, ERROR, "sources.bad-date", f"{where} : date « {accessed} » invalide"))
            elif parsed > date.today():
                issues.append(Issue(path, ERROR, "sources.future-date", f"{where} : date d'accès dans le futur ({accessed})"))

    repository = data.get("repository")
    if repository and _norm_url(repository) not in seen:
        issues.append(Issue(path, WARNING, "sources.repository-not-cited",
                            f"le dépôt {repository} n'est pas cité dans sources"))
    if not data.get("metrics") and all(repo_catalog(str(s.get("url"))) != "Repository" for s in sources if isinstance(s, dict) and s.get("url")):
        issues.append(Issue(path, WARNING, "sources.no-catalog-entry",
                            "toutes les sources sont des dépôts de code : aucune entrée de catalogue citée"))

    if ctx.check_urls:
        for source in sources:
            if isinstance(source, dict) and source.get("url") and is_url(source["url"]):
                ok, detail = reachable(source["url"])
                if not ok:
                    issues.append(Issue(path, WARNING, "sources.unreachable", f"{source['url']} : {detail}"))
                time.sleep(ctx.delay)
    return issues
