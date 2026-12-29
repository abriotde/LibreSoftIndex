#!/usr/bin/env python3
"""Check, with an AI agent, that the repositories of the candidate sheets are documented software.

The source_github.py script keeps what a script can judge (recent, starred, open-source license,
not an awesome-list...). What is left, `repository_kind: unknown`, is judged here by the
`repo-checker` agent (agents/repo-checker.md): is it a software or something else (list, course,
dotfiles, dataset...), and does it have documentation?

For a GitHub repository the script first fetches the README and the root file list through the
GitHub API (with GITHUB_TOKEN if set: 60 requests/hour without it, 2 per repository) and gives
them to the agent, so that the judgment rests on real content. A repository without any README is
refused without calling the agent.

Outcome, written only with --apply:
  - software and documented       repository_kind: software, documentation: true, score refreshed;
  - not a software, or undocumented (unless --keep-undocumented)
                                  the sheet is marked rejected and moved to data/rejected/;
  - undecided                     the sheet is left unchanged.
The agent may also propose tags: they only fill empty tag lists.

The agent run costs model quota: by default 5 sheets are processed (--limit 0 = all).
"""

import json
import os
import sys
import time
from urllib.parse import urlparse

from enrich import run_agent
from lsi_common import (ALLOWED_CATEGORIES, ALLOWED_SUBCATEGORIES, ALLOWED_TYPES, base_parser, dump_yaml, http_get,
                        sheet_score, today)
from validate import load_all, ordered
from validators import Context

AGENT = "repo-checker"
KINDS = {"software", "not-software", "unknown"}
README_CHARS = 4000


def github_slug(url):
    parts = [p for p in urlparse(url or "").path.split("/") if p]
    if urlparse(url or "").netloc.lower().removeprefix("www.") == "github.com" and len(parts) >= 2:
        return parts[0], parts[1].removesuffix(".git")
    return None


def fetch_material(repository):
    """README text, root file names and a flag telling whether GitHub could be asked. Not GitHub: (None, None, False)."""
    slug = github_slug(repository)
    if not slug:
        return None, None, False
    headers = {"Accept": "application/vnd.github.raw+json"}
    if os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    base = f"https://api.github.com/repos/{slug[0]}/{slug[1]}"
    readme = http_get(f"{base}/readme", headers=headers, retries=1)
    if readme.status_code == 404:
        text = ""  # no README at all
    elif readme.status_code == 200:
        text = readme.text
    else:
        return None, None, False  # rate limit or error: the agent will search by itself
    listing = http_get(f"{base}/contents/", headers={**headers, "Accept": "application/vnd.github+json"}, retries=1)
    files = [f["name"] + ("/" if f.get("type") == "dir" else "") for f in listing.json()] if listing.status_code == 200 else None
    return text, files, True


def build_prompt(sheet, readme, files):
    metrics = sheet.get("metrics") or {}
    lines = [
        "Juge ce dépôt : est-ce un logiciel (kind) et a-t-il une documentation (documentation) ?",
        "Réponds uniquement par un objet JSON de cette forme exacte, sans texte autour ni bloc de code :",
        '{"kind": "software" ou "not-software" ou "unknown", "reason": "<motif>", "documentation": true ou false ou null,',
        ' "evidence": "<phrase courte justifiant ton jugement>", "tags": {"tags.type": [], "tags.category": [], "tags.subcategory": []},',
        ' "notes": []}',
        "Motifs de not-software : awesome-list, tutorial-or-course, dotfiles-or-config, documentation-only, dataset, website-or-blog,",
        "demo-or-example, template, research-code, other.",
        "",
        f"Nom : {sheet.get('name')}",
        f"Dépôt : {sheet.get('repository')}",
        f"Description : {sheet.get('description') or '-'}",
        f"Site : {sheet.get('website') or '-'}",
        f"Topics : {', '.join(metrics.get('topics') or []) or '-'}",
        f"Langage principal : {metrics.get('language') or '-'}   Étoiles : {metrics.get('stars', '-')}",
        "",
    ]
    if files is not None:
        lines += [f"Fichiers à la racine : {', '.join(files[:60]) or '(vide)'}", ""]
    if readme is not None:
        lines += [f"README ({len(readme)} caractères, tronqué à {README_CHARS}) :", "<<<", readme[:README_CHARS], ">>>", ""]
    else:
        lines += ["Aucun extrait du dépôt n'a pu être récupéré : cherche-le sur le web.", ""]
    lines += [f"tags.type autorisés : {', '.join(sorted(ALLOWED_TYPES))}",
              f"tags.category autorisés : {', '.join(sorted(ALLOWED_CATEGORIES))}",
              f"tags.subcategory autorisés : {', '.join(sorted(ALLOWED_SUBCATEGORIES))}"]
    return "\n".join(lines)


def decide(answer, readme_missing, keep_undocumented):
    """(kind, documentation, outcome) with outcome in accept / reject / undecided, from a checked answer."""
    kind = answer.get("kind")
    documentation = answer.get("documentation")
    if kind not in KINDS:
        raise ValueError(f"nature inconnue : {kind!r}")
    if documentation not in (True, False, None):
        raise ValueError(f"documentation invalide : {documentation!r}")
    if kind != "unknown" and not str(answer.get("evidence") or "").strip():
        raise ValueError("preuve absente")
    if readme_missing:
        documentation = False
    if kind == "not-software":
        return kind, documentation, "reject"
    if kind == "software" and documentation is False:
        return kind, documentation, "accept" if keep_undocumented else "reject"
    if kind == "software" and documentation is True:
        return kind, documentation, "accept"
    return kind, documentation, "undecided"


def proposed_tags(answer):
    """Tags of the answer restricted to the controlled lists."""
    allowed = {"tags.type": ALLOWED_TYPES, "tags.category": ALLOWED_CATEGORIES, "tags.subcategory": ALLOWED_SUBCATEGORIES}
    tags = answer.get("tags") if isinstance(answer.get("tags"), dict) else {}
    return {field.split(".")[1]: [v for v in dict.fromkeys(values) if v in allowed[field]]
            for field, values in tags.items() if field in allowed and isinstance(values, list)}


def apply_outcome(sheet, kind, documentation, outcome, answer):
    review = sheet.setdefault("review", {})
    notes = review.setdefault("notes", [])
    sheet["repository_kind"] = kind
    if documentation is not None:
        sheet["documentation"] = documentation
    evidence = str(answer.get("evidence") or "").strip()[:200]
    if outcome == "accept":
        tags = sheet.setdefault("tags", {})
        for key, values in proposed_tags(answer).items():
            if values and not tags.get(key):
                tags[key] = values
        parents = {s.split("/")[0] for s in tags.get("subcategory") or []}
        tags["category"] = list(dict.fromkeys([*(tags.get("category") or []), *sorted(parents)]))
        notes[:] = [n for n in notes if not n.startswith("documentation et nature du dépôt")]
        notes.append(f"dépôt contrôlé par IA le {today()} : logiciel{'' if documentation else ' (sans documentation)'} — {evidence}")
        score = sheet_score(sheet)
        if score is not None:
            sheet["score"] = score
    else:
        reason = answer.get("reason") or ("sans documentation" if kind == "software" else "hors logiciel")
        review["status"] = "rejected"
        notes.append(f"rejeté par IA le {today()} ({kind}, {reason}) — {evidence}")


def select(args):
    ctx = Context()
    paths, _ = load_all(args.out, ctx, set(args.files))
    chosen = [p for p in paths if (ctx.index.get(p) or {}).get("repository_kind") == "unknown"
              and (ctx.index[p].get("review") or {}).get("status") != "rejected"]
    return ctx, (chosen[:args.limit] if args.limit else chosen)


def main():
    parser = base_parser(__doc__)
    parser.set_defaults(limit=5)
    parser.add_argument("files", nargs="*", help="noms de fichiers à contrôler (défaut : fiches avec repository_kind: unknown)")
    parser.add_argument("--list", action="store_true", help="liste les fiches concernées, sans appeler l'agent")
    parser.add_argument("--model", help="modèle opencode (provider/model)")
    parser.add_argument("--timeout", type=int, default=300, help="délai maximal par fiche, en secondes")
    parser.add_argument("--keep-undocumented", action="store_true",
                        help="garde (avec documentation: false) un logiciel sans documentation au lieu de le rejeter")
    parser.add_argument("--verbose", action="store_true", help="affiche la réponse brute de l'agent")
    args = parser.parse_args()
    if not args.out.is_dir():
        sys.exit(f"Dossier introuvable : {args.out}")
    rejected_dir = args.out.parent / "rejected"

    ctx, chosen = select(args)
    print(f"{len(chosen)} dépôts à contrôler" + (f" (limite {args.limit}, --limit 0 pour tous)" if args.limit else "") + ".")
    if args.list:
        for path in chosen:
            print(f"  {path.name}: {ctx.index[path].get('repository')}")
        return

    counts = {"accept": 0, "reject": 0, "undecided": 0, "error": 0}
    for number, path in enumerate(chosen, 1):
        sheet = ctx.index[path]
        print(f"\n=== {number}/{len(chosen)} {path.name} — {sheet.get('repository')}")
        readme, files, got_material = fetch_material(sheet.get("repository"))
        readme_missing = got_material and not (readme or "").strip()
        started = time.time()
        try:
            if readme_missing:
                answer = {"kind": "unknown", "reason": "aucun README", "documentation": False,
                          "evidence": "aucun README dans le dépôt"}
                print("  aucun README : refusé sans appeler l'agent")
                kind, documentation, outcome = "unknown", False, "reject"
            else:
                raw = run_agent(build_prompt(sheet, readme, files), f"check {sheet.get('name')}", args.model, args.timeout, AGENT)
                if args.verbose:
                    print(f"  réponse brute : {raw}")
                answer = parse_answer_flexible(raw)
                kind, documentation, outcome = decide(answer, False, args.keep_undocumented)
        except (RuntimeError, ValueError, json.JSONDecodeError) as error:
            print(f"  ✗ échec : {error}")
            counts["error"] += 1
            continue
        print(f"  ({time.time() - started:.0f} s) nature : {kind}, documentation : {documentation} → {outcome}")
        print(f"      preuve : {str(answer.get('evidence') or '')[:180]}")
        if answer.get("reason"):
            print(f"      motif  : {str(answer['reason'])[:180]}")
        counts[outcome] += 1
        if outcome == "undecided":
            continue
        if not args.apply:
            print(f"  [simulation] {'déplacée vers ' + str(rejected_dir) if outcome == 'reject' else 'fiche mise à jour'}")
            continue
        apply_outcome(sheet, kind, documentation, outcome, answer)
        if outcome == "accept":
            path.write_text(dump_yaml(ordered(sheet)), encoding="utf-8")
        else:
            rejected_dir.mkdir(parents=True, exist_ok=True)
            target = rejected_dir / path.name
            if target.exists():
                print(f"  ! {target} existe déjà : fiche laissée en place")
                continue
            target.write_text(dump_yaml(ordered(sheet)), encoding="utf-8")
            path.unlink()
            print(f"  → déplacée vers {target}")

    print(f"\n{counts['accept']} acceptées, {counts['reject']} rejetées, {counts['undecided']} indécises, {counts['error']} en échec."
          + ("" if args.apply else " Simulation : rien n'a été écrit ; relancer avec --apply pour écrire."))


def parse_answer_flexible(text):
    """The agent's JSON object (this agent has no 'findings' key, unlike enrich.py's)."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("pas d'objet JSON dans la réponse")
    answer = json.loads(text[start:end + 1])
    if not isinstance(answer, dict) or "kind" not in answer:
        raise ValueError("réponse hors format : pas de « kind »")
    return answer


if __name__ == "__main__":
    main()
