#!/usr/bin/env python3
"""Give every sheet of data/candidates/ its `score` (0-10), or refresh it.

Rules (lsi_common.sheet_score):
  - a sheet found in a curated catalog (Framalibre, AlternativeTo, Open Hub, Wikidata, SILL, F-Droid): 10;
  - otherwise a sheet with repository `metrics`: from the stars (3 -> 2, 10 -> 3, 30 -> 4, 100 -> 5, 300 -> 6,
    1000 -> 7, 3000 -> 8, 10000 -> 9), minus 1 if the last push is older than 30 days, plus 1 if the
    documentation is confirmed (`documentation: true`), at most 9;
  - otherwise no score (nothing to base it on).

Only the `score:` line is added or changed in the file, the rest is left untouched.
Simulation by default; nothing is written without --apply.
"""

import re
from collections import Counter

import yaml

from lsi_common import base_parser, sheet_score

try:
    _Loader = yaml.CSafeLoader
except AttributeError:
    _Loader = yaml.SafeLoader

SCORE_LINE = re.compile(r"^score:.*$", re.M)
TYPE_LINE = re.compile(r"^(type:.*)$", re.M)


def write_score(path, text, score):
    """Replace the score line, or insert it after the `type:` line."""
    if SCORE_LINE.search(text):
        new = SCORE_LINE.sub(f"score: {score}", text, count=1)
    elif TYPE_LINE.search(text):
        new = TYPE_LINE.sub(lambda m: f"{m.group(1)}\nscore: {score}", text, count=1)
    else:
        new = f"score: {score}\n" + text
    path.write_text(new, encoding="utf-8")


def main():
    args = base_parser(__doc__).parse_args()
    if not args.out.is_dir():
        raise SystemExit(f"Dossier introuvable : {args.out}")
    changes, kept, unknown = [], 0, 0
    distribution = Counter()
    for path in sorted(args.out.glob("*.yaml")):
        text = path.read_text(encoding="utf-8")
        try:
            sheet = yaml.load(text, Loader=_Loader)
        except yaml.YAMLError:
            print(f"  ! {path.name} illisible, ignoré")
            continue
        if not isinstance(sheet, dict):
            continue
        score = sheet_score(sheet)
        if score is None:
            unknown += 1
            continue
        distribution[score] += 1
        if sheet.get("score") == score:
            kept += 1
        else:
            changes.append((path, text, sheet.get("score"), score))

    for path, text, old, new in changes[:args.limit or None]:
        if args.apply:
            write_score(path, text, new)
        elif args.show or len(changes) <= 20:
            print(f"[simulation] {path.name}: {old if old is not None else '-'} -> {new}")

    done = len(changes[:args.limit or None])
    print(f"{done} notes {'écrites' if args.apply else 'à écrire'}, {kept} déjà à jour, {unknown} fiches sans base de calcul.")
    print("Répartition des notes : " + ", ".join(f"{s}: {n}" for s, n in sorted(distribution.items(), reverse=True)))
    if not args.apply and changes:
        print("Rien n'a été écrit ; relancer avec --apply pour écrire.")


if __name__ == "__main__":
    main()
