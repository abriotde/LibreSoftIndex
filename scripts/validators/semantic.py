"""Coherence and completeness of a sheet.

Profiles (see LSI-GEN-F-005..008):
  candidate  a sheet under review in data/candidates/: only tags.type, tags.category are
             mandatory; description, website, repository and license are expected (warning).
  validated  a sheet ready for data/validated/: everything above is mandatory and the license
             must be recognized as open source (osi_approved: true).
A missing value carries `field`, so that validate.py --interactive can offer to complete it.
"""

from urllib.parse import urlparse

from lsi_common import ALLOWED_SUBCATEGORIES, OSI_SPDX

from . import ERROR, WARNING, Issue

MIN_DESCRIPTION = 20
# field -> (label, always an error?)
EXPECTED_FIELDS = {
    "description": ("description", False),
    "website": ("site web", False),
    "repository": ("dépôt de code", False),
    "license.spdx": ("licence (identifiant SPDX)", False),
    "tags.type": ("tags.type", True),
    "tags.category": ("tags.category", True),
}


def get(data, dotted):
    value = data
    for key in dotted.split("."):
        value = value.get(key) if isinstance(value, dict) else None
    return value


def is_url(value):
    """Complete URL; `git://` is accepted because some forges publish repositories that way."""
    parsed = urlparse(str(value))
    return parsed.scheme in ("http", "https", "git") and bool(parsed.netloc) and " " not in str(value)


def validate(path, data, ctx):
    issues = []
    strict = ctx.profile == "validated"

    for field, (label, always_error) in EXPECTED_FIELDS.items():
        value = get(data, field)
        if value in (None, "", []):
            severity = ERROR if (always_error or strict) else WARNING
            issues.append(Issue(path, severity, "semantic.missing", f"{label} manquant(e)", field))

    description = data.get("description")
    if isinstance(description, str) and description.strip() and len(description.strip()) < MIN_DESCRIPTION:
        issues.append(Issue(path, WARNING, "semantic.short-description",
                            f"description très courte ({len(description.strip())} caractères)"))

    for field in ("website", "repository"):
        value = data.get(field)
        if value and not is_url(value):
            issues.append(Issue(path, ERROR, "semantic.bad-url", f"{field} : « {value} » n'est pas une URL valide (http, https ou git)"))

    lic = data.get("license") or {}
    spdx, osi = lic.get("spdx"), lic.get("osi_approved")
    if spdx:
        if spdx in OSI_SPDX and osi is not True:
            issues.append(Issue(path, WARNING, "semantic.osi-flag",
                                f"{spdx} est reconnue OSI mais osi_approved vaut {osi!r}"))
        elif spdx not in OSI_SPDX and osi is True:
            issues.append(Issue(path, WARNING, "semantic.osi-unknown",
                                f"osi_approved: true pour {spdx}, absente de la liste OSI locale (à vérifier)"))
        if osi is False:
            issues.append(Issue(path, ERROR, "semantic.not-open-source",
                                f"licence {spdx} non reconnue comme open source : hors périmètre (LSI-GEN-C-004)"))
    if strict and spdx and osi is not True:
        issues.append(Issue(path, ERROR, "semantic.osi-required",
                            "profil validated : osi_approved doit valoir true (LSI-GEN-F-005)"))

    tags = data.get("tags") if isinstance(data.get("tags"), dict) else {}
    categories = tags.get("category") or []
    for sub in tags.get("subcategory") or []:
        if sub in ALLOWED_SUBCATEGORIES and sub.split("/")[0] not in categories:
            issues.append(Issue(path, ERROR, "semantic.subcategory-parent",
                                f"sous-tag {sub} : sa catégorie « {sub.split('/')[0]} » est absente de tags.category"))

    if data.get("score") is None:
        issues.append(Issue(path, WARNING, "semantic.no-score", "note (score) absente : lancer score.py"))
    if data.get("repository_kind") == "not-software":
        issues.append(Issue(path, ERROR, "semantic.not-software",
                            "le dépôt n'est pas un logiciel (repository_kind: not-software) : à déplacer dans data/rejected/"))
    elif data.get("repository_kind") == "unknown":
        issues.append(Issue(path, WARNING, "semantic.kind-unknown",
                            "nature du dépôt non vérifiée (repository_kind: unknown) : lancer check_repos.py"))
    if data.get("documentation") is False:
        issues.append(Issue(path, WARNING, "semantic.no-documentation", "dépôt sans documentation (documentation: false)"))

    review = data.get("review") if isinstance(data.get("review"), dict) else {}
    if strict and review.get("status") == "pending":
        issues.append(Issue(path, WARNING, "semantic.pending", "profil validated : review.status est encore pending"))
    return issues
