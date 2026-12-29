#!/usr/bin/env python3
"""Complete the missing fields of the sheets of data/candidates/ with an AI agent that searches the web.

For each sheet with missing values (same rules as validate.py), the script launches the
`enricher` agent (agents/enricher.md, skill skills/libresoftindex-enrich) with
`opencode run`. The agent only returns a JSON answer: for every field a value, the URL of the
page it read and a short piece of evidence. The script then checks the answer itself:

  - tags from the controlled lists, complete http(s) URLs, SPDX license, description of a sane size;
  - website and repository must answer (HEAD request), unless --no-check-urls;
  - every value needs a source URL and an evidence, else it is dropped.

Accepted values are written to the sheet (only with --apply): the source pages are added to
`sources:` and the evidence to `review.notes`. Existing values are never replaced.

The agent run costs model and search quota. Without --apply the agent still runs (to show its
proposals) but nothing is written; --list only lists the sheets, without any agent call. By
default only 5 sheets are processed: raise --limit (0 = all) on purpose.

Needs the `opencode` command, a configured model and a web search provider (see opencode.json).
"""

import json
import subprocess
import sys
import time
from collections import defaultdict
from urllib.parse import urlparse

import yaml

from lsi_common import (ALLOWED_CATEGORIES, ALLOWED_SUBCATEGORIES, ALLOWED_TYPES, OSI_SPDX, ROOT, base_parser,
                        dump_yaml, repo_catalog, source_entry, today)
from validate import apply_value, load_all, ordered, run_validators
from validators import Context
from validators.semantic import EXPECTED_FIELDS, is_url
from validators.sources import reachable

AGENT = "enricher"
FIELDS = list(EXPECTED_FIELDS)  # description, website, repository, license.spdx, tags.type, tags.category
REJECTED_LICENSES = {"noassertion", "none", "proprietary", "unknown", "other", "unlicensed"}


# --------------------------------------------------------------------------- the agent

def build_prompt(sheet, missing):
    """The request sent to the agent: the sheet, the fields to find and the controlled lists."""
    shown = {k: sheet[k] for k in ("name", "description", "website", "repository", "license", "platforms", "domains",
                                   "tags", "sources") if sheet.get(k)}
    return "\n".join([
        "Complète cette fiche de logiciel.",
        "Avant de répondre, tu DOIS faire au moins une recherche web (websearch) et lire la page utile (webfetch, s'il est disponible) :",
        "une réponse donnée de mémoire est rejetée. Réponds ensuite uniquement par un objet JSON de cette forme exacte,",
        "sans texte autour ni bloc de code :",
        '{"findings": {"<champ>": {"value": ..., "source": "<URL lue>", "evidence": "<phrase courte>"}},',
        ' "unresolved": {"<champ>": "<raison>"}, "notes": ["<avertissement>"]}',
        "Un champ trouvé va dans « findings », un champ introuvable dans « unresolved ».",
        "",
        "Fiche actuelle :",
        yaml.safe_dump(shown, allow_unicode=True, sort_keys=False, width=120).rstrip(),
        "",
        f"Champs manquants à chercher : {', '.join(missing)}",
        "",
        f"tags.type autorisés : {', '.join(sorted(ALLOWED_TYPES))}",
        f"tags.category autorisés : {', '.join(sorted(ALLOWED_CATEGORIES))}",
        f"tags.subcategory autorisés : {', '.join(sorted(ALLOWED_SUBCATEGORIES))}",
    ])


def run_agent(prompt, title, model, timeout, agent=AGENT):
    """Run `opencode run` and return the agent's answer text; raise RuntimeError on failure."""
    command = ["opencode", "run", "--agent", agent, "--format", "json", "--auto", "--archived", "--title", title]
    if model:
        command += ["--model", model]
    command.append(prompt)
    try:
        process = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"délai de {timeout} s dépassé")
    except FileNotFoundError:
        sys.exit("Commande `opencode` introuvable.")
    texts, errors = [], []
    for line in process.stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("type") == "text":
            texts.append(event["part"].get("text", ""))
        elif event.get("type") == "error":
            errors.append(json.dumps(event)[:300])
    if process.returncode != 0 and not texts:
        raise RuntimeError(f"opencode a échoué (code {process.returncode}) : {(process.stderr or ''.join(errors))[:300]}")
    if not texts:
        raise RuntimeError("aucune réponse de l'agent" + (f" : {errors[0]}" if errors else ""))
    return "".join(texts)


def parse_answer(text):
    """The JSON object of the agent's answer (it may be surrounded by stray text)."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("pas d'objet JSON dans la réponse")
    answer = json.loads(text[start:end + 1])
    if not isinstance(answer, dict) or not isinstance(answer.get("findings"), dict):
        keys = list(answer) if isinstance(answer, dict) else type(answer).__name__
        raise ValueError(f"réponse hors format : pas de « findings » (clés reçues : {keys})")
    return answer


# --------------------------------------------------------------------------- checking the answer

def host(url):
    return urlparse(str(url or "")).netloc.lower().removeprefix("www.")


def registrable(hostname):
    """Naive registrable domain: last two labels (three for co.uk-like suffixes)."""
    labels = hostname.split(".")
    if len(labels) >= 3 and len(labels[-1]) == 2 and labels[-2] in {"co", "com", "org", "net", "gov", "ac", "edu"}:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def is_official_source(url, sheet):
    """The page belongs to the sheet's repository (forges: same owner/repo) or to its site's domain."""
    for key in ("repository", "website"):
        known = sheet.get(key)
        if not known:
            continue
        if repo_catalog(known) != "Repository":  # shared forge: the page must be under the same project
            parts = [p for p in urlparse(known).path.split("/") if p][:2]
            prefix = f"{host(known)}/{'/'.join(parts)}".rstrip("/").lower()
            page = f"{host(url).replace('raw.githubusercontent.com', 'github.com')}{urlparse(url).path}"
            if page.lower().rstrip("/").startswith(prefix):
                return True
        elif registrable(host(url)) == registrable(host(known)):
            return True
    return False


def check_finding(field, finding, args, sheet=None):
    """Return the accepted value of a finding, or raise ValueError with the reason."""
    if not isinstance(finding, dict):
        raise ValueError("forme invalide")
    value, source, evidence = finding.get("value"), finding.get("source"), str(finding.get("evidence") or "").strip()
    if not source or not is_url(source) or not source.startswith("http"):
        raise ValueError("source absente ou invalide")
    if not evidence:
        raise ValueError("preuve absente")
    if field == "description":
        value = " ".join(str(value or "").split())
        if not 20 <= len(value) <= 800:
            raise ValueError(f"description de {len(value)} caractères (20 à 800 attendus)")
    elif field in ("website", "repository"):
        if not isinstance(value, str) or not is_url(value) or value.startswith("git:"):
            raise ValueError("URL http(s) complète attendue")
        if not args.no_check_urls:
            ok, detail = reachable(value)
            if not ok:
                raise ValueError(f"URL injoignable ({detail})")
    elif field == "license.spdx":
        value = str(value or "").strip()
        if not value or value.lower() in REJECTED_LICENSES or " " in value and " OR " not in value and " AND " not in value:
            raise ValueError(f"identifiant SPDX invalide : {value!r}")
        if sheet and (sheet.get("repository") or sheet.get("website")) and not is_official_source(source, sheet):
            raise ValueError(f"la licence doit être lue sur le dépôt ou le site de la fiche, pas sur {source}")
    elif field in ("tags.type", "tags.category", "tags.subcategory"):
        allowed = {"tags.type": ALLOWED_TYPES, "tags.category": ALLOWED_CATEGORIES,
                   "tags.subcategory": ALLOWED_SUBCATEGORIES}[field]
        if isinstance(value, str):
            value = [value]
        wrong = [v for v in value or [] if v not in allowed]
        if not value or wrong:
            raise ValueError(f"valeurs hors liste : {wrong or value}")
    return value, source, evidence


def accept_findings(sheet, missing, answer, args):
    """(accepted {field: (value, source, evidence)}, rejected {field: reason})."""
    accepted, rejected = {}, {}
    findings = answer.get("findings", {})
    for field, finding in findings.items():
        if field not in missing and field != "tags.subcategory":
            rejected[field] = "champ non demandé"
            continue
        try:
            accepted[field] = check_finding(field, finding, args, sheet)
        except ValueError as error:
            rejected[field] = str(error)
    # a sub-tag needs its category, in the answer or already in the sheet
    if "tags.subcategory" in accepted:
        categories = set(accepted["tags.category"][0] if "tags.category" in accepted
                         else (sheet.get("tags") or {}).get("category") or [])
        value = [s for s in accepted["tags.subcategory"][0] if s.split("/")[0] in categories]
        if value:
            accepted["tags.subcategory"] = (value, *accepted["tags.subcategory"][1:])
        else:
            del accepted["tags.subcategory"]
            rejected["tags.subcategory"] = "catégorie parente absente de tags.category"
    return accepted, rejected


# --------------------------------------------------------------------------- writing

def source_catalog(url, sheet):
    host = urlparse(url).netloc.lower().removeprefix("www.")
    if sheet.get("website") and urlparse(sheet["website"]).netloc.lower().removeprefix("www.") == host:
        return "Site officiel"
    forge = repo_catalog(url)
    return "Web" if forge == "Repository" else forge


def apply_findings(sheet, accepted, answer, keep_notes=False):
    """Write the accepted values into the sheet: values, sources and evidence notes."""
    review = sheet.setdefault("review", {})
    for field, (value, source, evidence) in accepted.items():
        if field == "tags.subcategory":
            tags = sheet.setdefault("tags", {})
            tags["subcategory"] = list(dict.fromkeys([*(tags.get("subcategory") or []), *value]))
        else:
            apply_value(sheet, field, value)
        known = {s.get("url") for s in sheet.get("sources") or []}
        if source not in known:
            sheet.setdefault("sources", []).append(source_entry(source_catalog(source, sheet), source))
        shown = ", ".join(value) if isinstance(value, list) else " ".join(str(value).split())[:80]
        review.setdefault("notes", []).append(f"enrichi par IA le {today()} — {field} = {shown} : {evidence[:200]} [{source}]")
    if keep_notes:
        for note in answer.get("notes") or []:
            review.setdefault("notes", []).append(f"agent enricher : {str(note)[:300]}")


# --------------------------------------------------------------------------- main

def select_sheets(args):
    ctx = Context(profile=args.profile)
    paths, load_issues = load_all(args.out, ctx, set(args.files))
    issues = load_issues + run_validators(paths, ctx, {"semantic"})
    wanted = set(args.fields.split(",")) if args.fields else set(FIELDS)
    unknown = wanted - set(FIELDS)
    if unknown:
        sys.exit(f"Champ inconnu : {', '.join(sorted(unknown))} (possibles : {', '.join(FIELDS)})")
    missing = defaultdict(list)
    for issue in issues:
        if issue.field in wanted and issue.field not in missing[issue.path]:
            missing[issue.path].append(issue.field)
    chosen = sorted(missing)
    if args.limit:
        chosen = chosen[:args.limit]
    return ctx, chosen, missing


def main():
    parser = base_parser(__doc__)
    parser.set_defaults(limit=5)
    parser.add_argument("files", nargs="*", help="noms de fichiers à enrichir (défaut : fiches avec des valeurs manquantes)")
    parser.add_argument("--fields", help=f"champs à chercher, séparés par des virgules (défaut : tous : {', '.join(FIELDS)})")
    parser.add_argument("--profile", choices=("candidate", "validated"), default="candidate")
    parser.add_argument("--list", action="store_true", help="liste les fiches et champs concernés, sans lancer l'agent")
    parser.add_argument("--model", help="modèle opencode (provider/model), défaut : celui de la configuration")
    parser.add_argument("--timeout", type=int, default=300, help="délai maximal par fiche, en secondes (défaut 300)")
    parser.add_argument("--keep-notes", action="store_true",
                        help="écrit aussi les remarques libres de l'agent dans review.notes (affichées dans tous les cas)")
    parser.add_argument("--verbose", action="store_true", help="affiche la réponse brute de l'agent")
    parser.add_argument("--no-check-urls", action="store_true", help="ne teste pas que le site et le dépôt répondent")
    parser.add_argument("--confirm", action="store_true", help="avec --apply : demande confirmation avant d'écrire chaque fiche")
    args = parser.parse_args()
    if not args.out.is_dir():
        sys.exit(f"Dossier introuvable : {args.out}")

    ctx, chosen, missing = select_sheets(args)
    print(f"{len(chosen)} fiches à enrichir" + (f" (limite {args.limit}, --limit 0 pour toutes)" if args.limit else "") + ".")
    if args.list:
        for path in chosen:
            print(f"  {path.name}: {', '.join(missing[path])}")
        return

    written = 0
    for number, path in enumerate(chosen, 1):
        sheet = ctx.index[path]
        wanted = missing[path]
        print(f"\n=== {number}/{len(chosen)} {path.name} — {sheet.get('name')} : cherche {', '.join(wanted)}")
        started = time.time()
        try:
            raw = run_agent(build_prompt(sheet, wanted), f"enrich {sheet.get('name')}", args.model, args.timeout)
            if args.verbose:
                print(f"  réponse brute : {raw}")
            answer = parse_answer(raw)
        except (RuntimeError, ValueError, json.JSONDecodeError) as error:
            print(f"  ✗ échec : {error}")
            continue
        accepted, rejected = accept_findings(sheet, wanted, answer, args)
        print(f"  ({time.time() - started:.0f} s)")
        for field, (value, source, evidence) in accepted.items():
            shown = ", ".join(value) if isinstance(value, list) else " ".join(str(value).split())[:100]
            print(f"  ✓ {field} = {shown}\n      source : {source}\n      preuve : {evidence[:160]}")
        for field, reason in {**rejected, **{f: r for f, r in (answer.get("unresolved") or {}).items() if f not in rejected}}.items():
            print(f"  ✗ {field} : {reason if isinstance(reason, str) else json.dumps(reason, ensure_ascii=False)[:160]}")
        for note in answer.get("notes") or []:
            print(f"  ! {str(note)[:200]}")
        if not accepted:
            continue
        if not args.apply:
            print("  [simulation] fiche non modifiée")
            continue
        if args.confirm and input("  Écrire ces valeurs dans la fiche ? [o/N] > ").strip().lower() not in ("o", "oui", "y"):
            continue
        apply_findings(sheet, accepted, answer, args.keep_notes)
        path.write_text(dump_yaml(ordered(sheet)), encoding="utf-8")
        written += 1
        print(f"  → {path.name} enregistrée")

    print(f"\nTerminé : {written} fiches écrites." if args.apply else "\nSimulation terminée : rien n'a été écrit ; relancer avec --apply pour écrire.")


if __name__ == "__main__":
    main()
