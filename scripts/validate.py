#!/usr/bin/env python3
"""Check that the sheets of data/candidates/ are valid and complete; complete the missing data.

Validators (scripts/validators/), run in this order on every sheet:
  yaml_syntax  readable YAML, one mapping, no repeated top-level key
  schema       structure, against schemas/software.schema.yaml
  semantic     coherence and completeness (tags, license, URLs, sub-tags)
  sources      complete source URLs, valid dates, repository cited (--check-urls: network check)
  references   unique logins, file names, forks/dependencies, shared repositories

Profiles: `candidate` (default) only requires tags.type and tags.category, and reports a
missing description, website, repository or license as warnings; `validated` requires all of
them and an OSI-approved license (LSI-GEN-F-005).

The full list of problems, sheet by sheet, is written to a log file (--log, default
data/logs/validate.log); the screen only shows a summary per rule (--show prints everything).

Sorting (--apply, without --interactive): each checked sheet is judged with the `validated` rules
(whatever --profile says, all validators) and moved out of data/candidates/:
  - no error                                   -> data/validated/ (review.status becomes validated);
  - not open source, not a software, or already review.status: rejected
                                               -> data/rejected/ (review.status: rejected, reason in review.notes);
  - any other error (something to complete)    -> stays in data/candidates/.
Without --apply the same sorting is only announced. A sheet already present in the target folder
is never overwritten.

The exit status is 1 when errors are found (--fail-on warning to include warnings), so that the
script can be used in a check or a hook.

--interactive --apply walks through the sheets with missing values and asks for each one,
with suggestions: from the sheet itself (platforms, repository forge...) and from the related
sheets of the "à examiner" cases of deduplicate.py (same website or name, but not merged),
unless you judged them distinct there. Sheets are rewritten only with --apply.
"""

import itertools
import sys
from dataclasses import replace
from datetime import datetime
from collections import Counter, defaultdict
from pathlib import Path

from deduplicate import describe, find_groups, load_decisions
from lsi_common import (ALLOWED_CATEGORIES, ALLOWED_TYPES, categories_from_keywords, dump_yaml, normalize_license,
                        repo_catalog, source_entry, today, base_parser, ROOT)
from validators import ERROR, WARNING, Context, Issue
from validators import references, schema, semantic, sources, yaml_syntax
from validators.semantic import EXPECTED_FIELDS, get, is_url

VALIDATORS = {"schema": schema, "semantic": semantic, "sources": sources, "references": references}
KEY_ORDER = ["login", "name", "type", "score", "description", "website", "repository", "license", "platforms", "domains",
             "tags", "organizations", "authors", "relations", "version", "links", "metrics", "repository_kind", "documentation", "sources", "review"]
# review.notes written by the collector scripts for a value that has just been completed
RESOLVED_NOTES = {"tags.type": "tags.type manquant", "tags.category": "tags.category manquant",
                  "license.spdx": "licence absente de la source", "repository": "dépôt de code absent de la source"}
PLATFORM_TYPES = {"android": "mobile", "ios": "mobile", "web": "web-app", "linux": "desktop", "windows": "desktop",
                  "macos": "desktop", "microsoft windows": "desktop"}


# --------------------------------------------------------------------------- validation

def run_validators(paths, ctx, selected):
    issues = []
    for path in paths:
        data = ctx.index.get(path)
        if data is None:
            continue  # unreadable: already reported by yaml_syntax
        for name, module in VALIDATORS.items():
            if name in selected:
                issues += module.validate(path, data, ctx)
    return issues


def load_all(directory, ctx, only_files):
    """Read every sheet (cross-references need them all); return (paths to validate, load issues)."""
    all_paths = sorted(directory.glob("*.yaml"))
    issues = []
    for path in all_paths:
        data, found = yaml_syntax.load(path)
        issues += found
        if data is not None:
            ctx.index[path] = data
    references.build_indexes(ctx)
    wanted = [p for p in all_paths if not only_files or p.name in only_files]
    return wanted, [i for i in issues if i.path in wanted]


def report(issues, checked, args):
    errors = [i for i in issues if i.severity == ERROR]
    warnings = [i for i in issues if i.severity == WARNING]
    if args.show:
        for issue in sorted(issues, key=lambda i: (i.path.name, i.severity)):
            print(f"{issue.path.name}: [{issue.severity}] {issue.code} {issue.message}")
        print()
    by_code = defaultdict(list)
    for issue in issues:
        by_code[(issue.severity, issue.code)].append(issue)
    if by_code:
        print(f"{'niveau':<8} {'règle':<32} {'fiches':>7}  exemples")
        for (severity, code), found in sorted(by_code.items(), key=lambda kv: (kv[0][0] != ERROR, -len(kv[1]), kv[0][1])):
            example = "; ".join(f"{i.path.name}: {i.message}" for i in found[:args.max_report])
            print(f"{severity:<8} {code:<32} {len(found):>7}  {example[:150]}")
    flagged = lambda found: len({i.path for i in found})
    print(f"\n{checked} fiches vérifiées : {len(errors)} erreurs ({flagged(errors)} fiches), "
          f"{len(warnings)} avertissements ({flagged(warnings)} fiches).")
    clean = checked - flagged(issues)
    print(f"{clean} fiches sans aucun problème.")


# --------------------------------------------------------------------------- sorting and log

REJECT_CODES = {"semantic.not-open-source": "licence non open source", "semantic.not-software": "le dépôt n'est pas un logiciel"}


def decide_sorting(paths, ctx, strict_issues):
    """path -> (decision, reasons): "validated", "rejected" or "candidate" (stays), by the `validated` rules."""
    errors = defaultdict(list)
    for issue in strict_issues:
        if issue.severity == ERROR:
            errors[issue.path].append(issue)
    decisions = {}
    for path in paths:
        sheet = ctx.index.get(path)
        if sheet is None:
            decisions[path] = ("candidate", ["fichier illisible"])
            continue
        rejection = [REJECT_CODES[i.code] for i in errors[path] if i.code in REJECT_CODES]
        if (sheet.get("review") or {}).get("status") == "rejected":
            rejection.append("déjà marquée rejected")
        if rejection:
            decisions[path] = ("rejected", rejection)
        elif errors[path]:
            decisions[path] = ("candidate", sorted({i.code for i in errors[path]}))
        else:
            decisions[path] = ("validated", [])
    return decisions


def move_sheet(path, sheet, decision, reasons, directory):
    """Write the sheet with its new review status into `directory` and remove it from candidates/."""
    target = directory / path.name
    if target.exists():
        return f"{target} existe déjà : fiche laissée dans candidates/"
    review = sheet.setdefault("review", {})
    if decision == "validated":
        review["status"] = "validated"
        review.setdefault("notes", []).append(f"validée par validate.py le {today()} (profil validated : aucune erreur)")
    else:
        review["status"] = "rejected"
        review.setdefault("notes", []).append(f"rejetée par validate.py le {today()} : {', '.join(dict.fromkeys(reasons))}")
    directory.mkdir(parents=True, exist_ok=True)
    target.write_text(dump_yaml(ordered(sheet)), encoding="utf-8")
    path.unlink()
    return None


def write_log(log_path, issues, checked, args, decisions):
    """Complete log: every problem of every sheet, then the sorting decisions."""
    by_file = defaultdict(list)
    for issue in issues:
        by_file[issue.path.name].append(issue)
    counts = Counter(i.severity for i in issues)
    lines = [f"validate.py — {datetime.now().isoformat(timespec='seconds')}",
             f"dossier : {args.out}   profil : {args.profile}   fiches vérifiées : {checked}",
             f"{counts[ERROR]} erreurs, {counts[WARNING]} avertissements sur {len(by_file)} fiches", "",
             "== Problèmes par fiche (fichier ; niveau ; règle ; message) =="]
    for name in sorted(by_file):
        for issue in sorted(by_file[name], key=lambda i: (i.severity != ERROR, i.code)):
            lines.append(f"{name}\t{issue.severity}\t{issue.code}\t{issue.message}")
    if decisions:
        lines += ["", "== Tri (fichier ; décision ; raisons) =="]
        lines += [f"{p.name}\t{d}\t{'; '.join(r)}" for p, (d, r) in sorted(decisions.items(), key=lambda kv: kv[0].name)]
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------- interactive completion

def related_sheets(sheets, decisions_file):
    """path -> [(related path, why)] from the 'à examiner' cases of deduplicate.py."""
    distinct = load_decisions(decisions_file)
    related = defaultdict(dict)
    _, weak = find_groups(sheets)
    for reason, paths in weak:
        for a, b in itertools.permutations(paths, 2):
            if frozenset((a.name, b.name)) not in distinct:
                related[a].setdefault(b, reason)
    return related


def suggest(field, sheet, related):
    """[(value, origin)] for a missing field."""
    found = []

    def add(value, origin):
        if value and value not in [v for v, _ in found]:
            found.append((value, origin))

    def from_related(getter):
        for other_path, other, why in related:
            add(getter(other), f"fiche liée {other_path.name} : {why}")

    if field == "description":
        from_related(lambda s: (s.get("description") or "").strip())
    elif field == "website":
        from_related(lambda s: s.get("website"))
        add(sheet.get("repository"), "dépôt de la fiche, à défaut de site")
    elif field == "repository":
        from_related(lambda s: s.get("repository"))
        site = sheet.get("website") or ""
        if repo_catalog(site) != "Repository" and len([p for p in site.split("/")[3:] if p]) >= 2:
            add(site, "le site web est une forge")
        for source in sheet.get("sources") or []:
            if isinstance(source, dict) and source.get("url") and repo_catalog(source["url"]) != "Repository":
                add(source["url"], f"source {source.get('catalog')}")
    elif field == "license.spdx":
        from_related(lambda s: (s.get("license") or {}).get("spdx"))
    elif field == "tags.type":
        for platform in sheet.get("platforms") or []:
            kind = PLATFORM_TYPES.get(str(platform).lower())
            add([kind] if kind else None, f"plateforme {platform}")
        if any(isinstance(s, dict) and s.get("catalog") == "F-Droid" for s in sheet.get("sources") or []):
            add(["mobile"], "source F-Droid")
        from_related(lambda s: (s.get("tags") or {}).get("type"))
    elif field == "tags.category":
        add(categories_from_keywords(sheet.get("domains") or []), "mots-clés de la fiche")
        from_related(lambda s: (s.get("tags") or {}).get("category"))
    return found


def parse_answer(field, answer):
    """Convert what the user typed into a value; raise ValueError with a message when invalid."""
    if field in ("tags.type", "tags.category"):
        allowed = ALLOWED_TYPES if field == "tags.type" else ALLOWED_CATEGORIES
        values = [v.strip() for v in answer.split(",") if v.strip()]
        wrong = [v for v in values if v not in allowed]
        if not values or wrong:
            raise ValueError(f"valeurs inconnues {wrong or answer!r} ; autorisées : {', '.join(sorted(allowed))}")
        return values
    if field in ("website", "repository") and not is_url(answer):
        raise ValueError("URL complète attendue (http, https ou git)")
    return answer


def apply_value(sheet, field, value):
    """Store a completed value in the sheet and tidy its review notes."""
    if field == "license.spdx":
        spdx, osi = normalize_license(value)
        sheet.setdefault("license", {})
        sheet["license"]["spdx"], sheet["license"]["osi_approved"] = spdx, osi
    elif field.startswith("tags."):
        sheet.setdefault("tags", {})[field.split(".")[1]] = value
    else:
        sheet[field] = value
    if field == "repository" and all(s.get("url") != value for s in sheet.get("sources") or []):
        sheet.setdefault("sources", []).append(source_entry(repo_catalog(value), value))
    review = sheet.setdefault("review", {})
    marker = RESOLVED_NOTES.get(field)
    if marker:
        review["notes"] = [n for n in review.get("notes") or [] if not n.startswith(marker)]


def ordered(sheet):
    first = {k: sheet[k] for k in KEY_ORDER if k in sheet}
    return {**first, **{k: v for k, v in sheet.items() if k not in first}}


def interactive(issues, ctx, args):
    fixable = defaultdict(list)
    for issue in issues:
        if issue.field:
            fixable[issue.path].append(issue)
    paths = sorted(fixable)
    if args.limit:
        paths = paths[:args.limit]
    decisions_file = args.decisions or args.out.parent / "dedup-decisions.yaml"
    print(f"{len(paths)} fiches avec des valeurs manquantes. Calcul des fiches liées (« à examiner »)...")
    related = related_sheets(ctx.index, decisions_file)
    completed = 0
    for number, path in enumerate(paths, 1):
        sheet = ctx.index[path]
        print(f"\n=== Fiche {number}/{len(paths)}")
        print(describe(1, path, sheet))
        if (sheet.get("license") or {}).get("name"):
            print(f"      licence indiquée par la source : {sheet['license']['name']}")
        changed = []
        for issue in fixable[path]:
            field = issue.field
            options = suggest(field, sheet, [(p, ctx.index[p], why) for p, why in related.get(path, {}).items()
                                             if p in ctx.index])
            print(f"\n  → {EXPECTED_FIELDS[field][0]} [{issue.severity}]")
            for index, (value, origin) in enumerate(options, 1):
                shown = ", ".join(value) if isinstance(value, list) else " ".join(str(value).split())
                print(f"     {index}) {shown[:120]}   ({origin})")
            if field in ("tags.type", "tags.category"):
                allowed = ALLOWED_TYPES if field == "tags.type" else ALLOWED_CATEGORIES
                print(f"     valeurs possibles : {', '.join(sorted(allowed))}")
            while True:
                try:
                    answer = input("     numéro, valeur, [Entrée] passer, [s] fiche suivante, [q] quitter > ").strip()
                except (EOFError, KeyboardInterrupt):
                    print()
                    answer = "q"
                if answer in ("", "s", "q"):
                    break
                if answer.isdigit() and 1 <= int(answer) <= len(options):
                    value = options[int(answer) - 1][0]
                else:
                    try:
                        value = parse_answer(field, answer)
                    except ValueError as error:
                        print(f"     ! {error}")
                        continue
                apply_value(sheet, field, value)
                changed.append(field)
                break
            if answer == "q":
                break
            if answer == "s":
                break
        if changed:
            review = sheet.setdefault("review", {})
            review.setdefault("notes", []).append(f"complété avec validate.py le {today()} : {', '.join(changed)}")
            path.write_text(dump_yaml(ordered(sheet)), encoding="utf-8")
            completed += 1
            print(f"  ✓ {path.name} enregistrée ({', '.join(changed)})")
        if answer == "q":
            break
    print(f"\nTerminé : {completed} fiches complétées.")


def main():
    parser = base_parser(__doc__)
    parser.add_argument("files", nargs="*", help="noms de fichiers à vérifier (défaut : tout le dossier)")
    parser.add_argument("--profile", choices=("candidate", "validated"), default="candidate")
    parser.add_argument("--only", help=f"validateurs à lancer, séparés par des virgules ({', '.join(VALIDATORS)})")
    parser.add_argument("--fail-on", choices=("error", "warning"), default="error",
                        help="niveau qui donne un code de sortie 1 (défaut : error)")
    parser.add_argument("--max-report", type=int, default=2, help="exemples affichés par règle (défaut 2)")
    parser.add_argument("--check-urls", action="store_true", help="teste aussi chaque URL des sources (lent)")
    parser.add_argument("--delay", type=float, default=1.0, help="pause entre deux tests d'URL, en secondes")
    parser.add_argument("--interactive", action="store_true", help="complète les valeurs manquantes (nécessite --apply)")
    parser.add_argument("--decisions", type=Path, help="fichier des paires jugées distinctes par deduplicate.py")
    parser.add_argument("--log", type=Path, default=ROOT / "data" / "logs" / "validate.log",
                        help="journal complet des problèmes (défaut : data/logs/validate.log)")
    parser.add_argument("--no-log", action="store_true", help="n'écrit pas de journal")
    parser.apply_message = lambda a: (
        f"les fiches de {a.out} seront COMPLÉTÉES sur place (mode interactif)." if a.interactive else
        f"les fiches sans erreur seront DÉPLACÉES vers {a.out.parent / 'validated'}, les fiches rejetables vers "
        f"{a.out.parent / 'rejected'} (retirées de {a.out}).")
    args = parser.parse_args()
    if args.interactive and not args.apply:
        sys.exit("--interactive modifie les fiches : ajouter --apply.")
    if not args.out.is_dir():
        sys.exit(f"Dossier introuvable : {args.out}")
    selected = set(args.only.split(",")) if args.only else set(VALIDATORS)
    unknown = selected - set(VALIDATORS)
    if unknown:
        sys.exit(f"Validateur inconnu : {', '.join(sorted(unknown))}")

    ctx = Context(profile=args.profile, check_urls=args.check_urls, delay=args.delay)
    paths, load_issues = load_all(args.out, ctx, set(args.files))
    if args.files and not paths:
        sys.exit("Aucun des fichiers demandés n'existe dans " + str(args.out))
    if args.limit:
        paths = paths[:args.limit]
    load_issues = [i for i in load_issues if i.path in paths]
    issues = load_issues + run_validators(paths, ctx, selected)

    # sorting is judged with all the validators and the strict profile, whatever the report shows
    decisions = {}
    if selected == set(VALIDATORS) and not args.interactive and args.out.name not in ("validated", "rejected"):
        if args.profile == "validated":
            strict = issues
        else:
            strict = load_issues + run_validators(paths, replace(ctx, profile="validated"), set(VALIDATORS))
        decisions = decide_sorting(paths, ctx, strict)

    report(issues, len(paths), args)
    if not args.no_log:
        write_log(args.log, issues, len(paths), args, decisions)
        print(f"Journal complet : {args.log}")
    if args.interactive:
        interactive(issues, ctx, args)
        return
    if decisions:
        sort_summary(decisions, ctx, args)
    levels = {ERROR} if args.fail_on == "error" else {ERROR, WARNING}
    sys.exit(1 if any(i.severity in levels for i in issues) else 0)


def sort_summary(decisions, ctx, args):
    """Announce (or, with --apply, do) the move of validated and rejected sheets."""
    counts = Counter(d for d, _ in decisions.values())
    print(f"\nTri : {counts['validated']} fiches prêtes pour validated/, {counts['rejected']} à rejeter vers rejected/, "
          f"{counts['candidate']} restent dans candidates/ (erreurs à corriger).")
    for decision in ("validated", "rejected"):
        for path in [p for p, (d, _) in decisions.items() if d == decision][:args.max_report + 1]:
            print(f"  {decision:<9} {path.name} {'; '.join(decisions[path][1])}")
    if not args.apply:
        print("Rien n'a été déplacé ; relancer avec --apply pour déplacer les fiches (le détail est dans le journal).")
        return
    targets = {"validated": args.out.parent / "validated", "rejected": args.out.parent / "rejected"}
    moved, skipped = Counter(), []
    for path, (decision, reasons) in decisions.items():
        if decision in targets:
            problem = move_sheet(path, ctx.index[path], decision, reasons, targets[decision])
            if problem:
                skipped.append(problem)
            else:
                moved[decision] += 1
    print(f"Déplacées : {moved['validated']} vers {targets['validated']}, {moved['rejected']} vers {targets['rejected']}.")
    for problem in skipped[:10]:
        print(f"  ! {problem}")


if __name__ == "__main__":
    main()
