#!/usr/bin/env python3
"""Merge duplicate sheets of data/candidates/ (same software found under several file names).

The source_*.py scripts already merge a new sheet into an existing file with the same name;
this script handles the duplicates that ended up in different files.

Two sheets are the same software when they share:
  - the same repository URL, or
  - the same URL in `sources:` (Wikidata item, SILL page, F-Droid package, Framalibre notice...), or
  - the same website AND the same name,
unless they would then hold two different entries of the same catalog (e.g. two F-Droid pages):
a catalog lists each software once, so these are distinct products sharing a repository or a
website (several apps in one repository); they are listed under "à examiner".
Same name alone, or same website alone, is NOT enough (many unrelated apps are called "Notes",
and one organisation can publish several apps): such pairs are only listed under "à examiner".

For each group the primary sheet (file named after its login, then the most sources) absorbs
the others: gaps are filled, lists are united, review notes are united. Other files are deleted.
Simulation by default; nothing is written or deleted without --apply.

--interactive (needs --apply) goes through the "à examiner" cases one by one: it shows the main
data of each sheet and asks whether to merge them, keep them distinct (remembered in
data/dedup-decisions.yaml, so the case never comes back), skip, or quit.
"""

import itertools
import sys
from collections import defaultdict
from pathlib import Path

import yaml

from lsi_common import _norm_url, base_parser, dump_yaml, merge_sheets, slug

try:
    _Loader = yaml.CSafeLoader
except AttributeError:  # PyYAML built without libyaml
    _Loader = yaml.SafeLoader


def norm_repo(url):
    return _norm_url(url).removesuffix(".git").removesuffix(".html")


# Catalogs with exactly one entry per software (repository hosts are not: several repos are possible).
ONE_ENTRY_CATALOGS = {"F-Droid", "SILL", "Framalibre", "Wikidata", "AlternativeTo", "Open Hub"}


class UnionFind:
    def __init__(self, items):
        self.parent = {i: i for i in items}

    def find(self, x):
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a, b):
        self.parent[self.find(a)] = self.find(b)


def load_sheets(directory):
    sheets = {}
    for path in sorted(directory.glob("*.yaml")):
        try:
            data = yaml.load(path.read_text(encoding="utf-8"), Loader=_Loader)
        except yaml.YAMLError as error:
            print(f"  ! {path.name} illisible, ignoré : {error}", file=sys.stderr)
            continue
        if isinstance(data, dict) and data.get("name"):
            sheets[path] = data
    return sheets


def find_groups(sheets):
    """Groups (lists of paths) of sheets that are the same software, and pairs to examine."""
    uf = UnionFind(sheets)
    entries = {}  # root -> {catalog: set of entry URLs}
    for path, sheet in sheets.items():
        per_catalog = defaultdict(set)
        for source in sheet.get("sources") or []:
            if source.get("catalog") in ONE_ENTRY_CATALOGS and source.get("url"):
                per_catalog[source["catalog"]].add(norm_repo(source["url"]))
        entries[path] = per_catalog
    owner = {}  # strong key -> first path having it
    blocked = []  # (key, path, other) unions refused because of two entries of one catalog

    def link(key, path):
        if key not in owner:
            owner[key] = path
            return
        ra, rb = uf.find(path), uf.find(owner[key])
        if ra == rb:
            return
        if any(len(entries[ra][c] | entries[rb][c]) > 1 for c in ONE_ENTRY_CATALOGS if entries[ra][c] and entries[rb][c]):
            blocked.append((key, path, owner[key]))
            return
        uf.union(ra, rb)
        root = uf.find(ra)
        other = rb if root == ra else ra
        for catalog, urls in entries[other].items():
            entries[root][catalog] |= urls

    by_site = defaultdict(list)
    for path, sheet in sheets.items():
        if sheet.get("repository"):
            link(("repo", norm_repo(sheet["repository"])), path)
        for source in sheet.get("sources") or []:
            if source.get("url"):
                link(("url", norm_repo(source["url"])), path)
        if sheet.get("website"):
            link(("site+name", _norm_url(sheet["website"]), slug(sheet["name"])), path)
            by_site[_norm_url(sheet["website"])].append(path)

    groups = defaultdict(list)
    for path in sheets:
        groups[uf.find(path)].append(path)
    merged = [g for g in groups.values() if len(g) > 1]

    # weak links: same website or same name, but in different groups
    weak = []
    seen_pairs = set()
    for key, p, q in blocked:
        if frozenset((p, q)) not in seen_pairs:
            seen_pairs.add(frozenset((p, q)))
            weak.append((f"même identifiant ({key[1]}) mais deux entrées du même catalogue", [p, q]))
    names = defaultdict(set)
    for path, sheet in sheets.items():
        names[slug(sheet["name"])].add(uf.find(path))
    for site, paths in by_site.items():
        roots = {uf.find(p) for p in paths}
        if len(roots) > 1:
            weak.append(("même site " + site, [min(groups[r]) for r in roots]))
    for name, roots in names.items():
        if len(roots) > 1:
            weak.append(("même nom " + name, [min(groups[r]) for r in roots]))
    return merged, weak


def primary_of(group, sheets):
    def rank(path):
        sheet = sheets[path]
        named = path.stem == slug(sheet.get("login") or sheet["name"])
        return (not named, -len(sheet.get("sources") or []), len(path.name), path.name)
    return min(group, key=rank)


def merge_group(group, sheets):
    primary = primary_of(group, sheets)
    result = sheets[primary]
    notes = list((result.get("review") or {}).get("notes") or [])
    for path in sorted(group):
        if path == primary:
            continue
        other = sheets[path]
        result = merge_sheets(result, other)
        notes += [n for n in (other.get("review") or {}).get("notes") or [] if n not in notes]
    if "review" in result:
        result["review"] = {**result["review"], "notes": notes} if notes else result["review"]
    return primary, result


def apply_group(group, sheets, apply):
    """Merge a group into its primary sheet; returns the primary path and the removed paths."""
    primary, result = merge_group(group, sheets)
    others = sorted(p for p in group if p != primary)
    if apply:
        primary.write_text(dump_yaml(result), encoding="utf-8")
        for path in others:
            path.unlink()
        sheets[primary] = result
        for path in others:
            del sheets[path]
    return primary, others


def load_decisions(path):
    if not path.exists():
        return set()
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return {frozenset(pair) for pair in data.get("distinct", [])}


def save_decisions(path, decisions):
    pairs = sorted(sorted(pair) for pair in decisions)
    path.write_text(yaml.safe_dump({"distinct": pairs}, sort_keys=False, allow_unicode=True), encoding="utf-8")


def describe(number, path, sheet):
    """Short multi-line summary of a sheet for the interactive prompt."""
    tags = sheet.get("tags") or {}
    lic = (sheet.get("license") or {}).get("spdx") or (sheet.get("license") or {}).get("name") or "?"
    desc = " ".join((sheet.get("description") or "").split())
    lines = [f"  [{number}] {path.name}  —  {sheet.get('name')}"
             + (f"  (version {sheet['version']})" if sheet.get("version") else ""),
             f"      description : {desc[:150] + '…' if len(desc) > 150 else desc or '-'}",
             f"      site        : {sheet.get('website') or '-'}",
             f"      dépôt       : {sheet.get('repository') or '-'}",
             f"      licence     : {lic}   plateformes : {', '.join(sheet.get('platforms') or []) or '-'}",
             f"      tags        : {', '.join(tags.get('type') or []) or '-'} | "
             f"{', '.join(tags.get('category') or []) or '-'}"
             + (f" | {', '.join(tags['subcategory'])}" if tags.get("subcategory") else "")]
    sources = [f"{s.get('catalog')}: {s.get('url')}" for s in sheet.get("sources") or []]
    lines.append("      sources     : " + (sources[0] if sources else "-"))
    lines += [f"                    {s}" for s in sources[1:6]]
    if len(sources) > 6:
        lines.append(f"                    … {len(sources) - 6} autres")
    return "\n".join(lines)


def interactive(directory, sheets, decisions_file, max_cases):
    """Ask, for each ambiguous case, what to do. Returns the number of removed sheets."""
    decisions = load_decisions(decisions_file)
    _, weak = find_groups(sheets)
    cases, seen = [], set()
    for reason, paths in weak:
        key = frozenset(paths)
        pairs = {frozenset(p) for p in itertools.combinations(sorted(path.name for path in key), 2)}
        if key in seen or pairs <= decisions:
            continue
        seen.add(key)
        cases.append((reason, sorted(key)))
    if max_cases:
        cases = cases[:max_cases]
    print(f"{len(cases)} cas à examiner ({len(decisions)} paires déjà jugées distinctes ignorées).")
    removed = 0
    for number, (reason, paths) in enumerate(cases, 1):
        paths = [p for p in paths if p in sheets]  # some may have been merged meanwhile
        if len(paths) < 2:
            continue
        print(f"\n=== Cas {number}/{len(cases)} : {reason}")
        for index, path in enumerate(paths, 1):
            print(describe(index, path, sheets[path]))
        while True:
            try:
                answer = input("[m] fusionner tout  [1,2..] fusionner ces numéros  [d] distincts (mémorisé)  "
                               "[s] passer  [q] quitter > ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                print()
                answer = "q"
            if answer in ("s", ""):
                break
            if answer == "q":
                save_decisions(decisions_file, decisions)
                return removed
            if answer == "d":
                decisions |= {frozenset(p) for p in itertools.combinations(sorted(path.name for path in paths), 2)}
                save_decisions(decisions_file, decisions)
                break
            chosen = paths if answer == "m" else None
            if chosen is None:
                try:
                    chosen = [paths[int(i) - 1] for i in answer.replace(" ", "").split(",")]
                except (ValueError, IndexError):
                    print("Réponse non comprise.")
                    continue
            if len(set(chosen)) < 2:
                print("Il faut au moins deux fiches à fusionner.")
                continue
            primary, others = apply_group(sorted(set(chosen)), sheets, apply=True)
            print(f"fusion {primary.name} <- {', '.join(p.name for p in others)}")
            removed += len(others)
            break
    return removed


def main():
    parser = base_parser(__doc__)
    parser.add_argument("--max-report", type=int, default=30,
                        help="nombre maximal de lignes « à examiner » affichées (défaut 30)")
    parser.add_argument("--interactive", action="store_true",
                        help="examine un par un les cas ambigus (nécessite --apply)")
    parser.add_argument("--decisions", type=Path, help="fichier des paires jugées distinctes "
                        "(défaut : dedup-decisions.yaml à côté du dossier)")
    args = parser.parse_args()
    directory = args.out
    if args.interactive and not args.apply:
        sys.exit("--interactive modifie les fiches : ajouter --apply.")
    if not directory.is_dir():
        sys.exit(f"Dossier introuvable : {directory}")

    sheets = load_sheets(directory)
    groups, weak = find_groups(sheets)
    if args.limit and not args.interactive:
        groups = groups[:args.limit]

    removed = 0
    for group in sorted(groups, key=lambda g: min(g)):
        primary, others = apply_group(group, sheets, args.apply)
        print(f"{'fusion' if args.apply else '[simulation]'} {primary.name} <- {', '.join(p.name for p in others)}")
        removed += len(others)

    print(f"{len(sheets)} fiches lues, {len(groups)} groupes de doublons, {removed} fiches "
          f"{'supprimées' if args.apply else 'à supprimer'}.")
    if not args.apply and groups:
        print("Rien n'a été écrit ni supprimé ; relancer avec --apply pour fusionner.")
    if args.interactive:
        decisions_file = args.decisions or directory.parent / "dedup-decisions.yaml"
        removed += interactive(directory, sheets, decisions_file, args.limit)
        print(f"\nTerminé : {removed} fiches supprimées au total.")
        return
    if weak:
        print(f"\nÀ examiner (non fusionnés, {len(weak)} cas) :")
        for reason, paths in weak[:args.max_report]:
            print(f"  {reason} : {', '.join(p.name for p in sorted(paths)[:5])}")
        if len(weak) > args.max_report:
            print(f"  ... {len(weak) - args.max_report} autres (--max-report pour en voir plus)")


if __name__ == "__main__":
    main()
