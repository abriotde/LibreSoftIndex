"""Links between sheets: unique logins, file names, forks/dependencies, shared repositories.

`relations.alternatives` may name software that has no sheet (proprietary software, for
example): it is not checked, except against pointing at the sheet itself.
"""

from lsi_common import _norm_url, slug

from . import ERROR, WARNING, Issue


def build_indexes(ctx):
    """Fill ctx.logins and ctx.repositories from ctx.index (all readable sheets)."""
    ctx.logins, ctx.repositories = {}, {}
    ctx.names = {str(s.get("name") or "").lower() for s in ctx.index.values()}
    for path, sheet in ctx.index.items():
        login = str(sheet.get("login") or "").lower()
        if login:
            ctx.logins.setdefault(login, []).append(path)
        if sheet.get("repository"):
            ctx.repositories.setdefault(_norm_url(sheet["repository"]).removesuffix(".git"), []).append(path)


def validate(path, data, ctx):
    issues = []
    login = str(data.get("login") or "")

    twins = [p for p in ctx.logins.get(login.lower(), []) if p != path]
    if twins:
        issues.append(Issue(path, ERROR, "references.duplicate-login",
                            f"login « {login} » déjà utilisé par {', '.join(p.name for p in twins[:3])}"))
    if login and path.stem != slug(login):
        issues.append(Issue(path, WARNING, "references.filename",
                            f"le nom du fichier ({path.name}) ne correspond pas au login ({slug(login)}.yaml)"))

    if data.get("repository"):
        key = _norm_url(data["repository"]).removesuffix(".git")
        others = [p for p in ctx.repositories.get(key, []) if p != path]
        if others:
            issues.append(Issue(path, WARNING, "references.same-repository",
                                f"même dépôt que {', '.join(p.name for p in others[:3])} "
                                "(doublon ? voir deduplicate.py)"))

    relations = data.get("relations") if isinstance(data.get("relations"), dict) else {}
    names = {str(data.get("name") or "").lower(), login.lower()}
    for kind in ("forks", "dependencies"):
        for target in relations.get(kind) or []:
            if str(target).lower() in names:
                issues.append(Issue(path, ERROR, "references.self", f"relations.{kind} : la fiche se référence elle-même"))
            elif str(target).lower() not in ctx.logins and str(target).lower() not in ctx.names:
                issues.append(Issue(path, WARNING, "references.unknown",
                                    f"relations.{kind} : « {target} » n'a pas de fiche dans l'index"))
    if any(str(a).lower() in names for a in relations.get("alternatives") or []):
        issues.append(Issue(path, WARNING, "references.self", "relations.alternatives : la fiche se cite elle-même"))
    return issues
