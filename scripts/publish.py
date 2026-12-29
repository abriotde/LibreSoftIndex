#!/usr/bin/env python3
"""Convert the YAML sheets into MediaWiki pages (wikitext) that can be imported in the wiki.

Output: XML files in the MediaWiki export format (--format xml, default), imported from the wiki with
Special:Import (or `php maintenance/run.php importDump`), or one `.wiki` text file per page
(--format files). The XML is split in chunks (--chunk pages per file) because wikis limit the size of
an import: import import-001.xml first, it holds the card template.

Generated pages:
  <main page>                       lists of the categories and of the types (with counts)
  Catégorie/<category>              its sub-tags, then the software of the category that belong to no sub-tag
  Catégorie/<category>/<sub-tag>    the software of the sub-tag
  Type/<type>                       the software of the type
  <page>/Autres                     for each page above: the software with a score under 9 (--top-score)
  Logiciels non classés             software with neither a type nor a category (maintenance)
  <software>                        one page per software: the card (Template:Fiche logiciel, filled from the
                                    YAML) then the description and the sources; same-name software get
                                    "Name (login)" titles and a disambiguation page
  Template:Fiche logiciel           the card layout (needs the ParserFunctions extension, standard on Miraheze)

By default the sheets of data/validated/ are published (--source data/candidates to try with the
candidates). Sheets rejected or known not to be software are skipped. Simulation by default: nothing is
written without --apply. Import a first small chunk (--limit 30) and look at it before the full import:
this script could not be tested against a real wiki.
"""

import re
import sys
import unicodedata
from collections import defaultdict
from datetime import datetime, timezone
from html import unescape
from pathlib import Path
from xml.sax.saxutils import escape

import yaml

from lsi_common import ROOT, base_parser, sheet_score, today

LABELS_FILE = ROOT / "schemas" / "tag-labels.yaml"
TEMPLATE = "Template:Fiche logiciel"
NS = "http://www.mediawiki.org/xml/export-0.11/"
OTHERS = "Autres"
UNCLASSIFIED = "Logiciels non classés"

try:
    _Loader = yaml.CSafeLoader
except AttributeError:
    _Loader = yaml.SafeLoader


# --------------------------------------------------------------------------- text escaping

def plain(text):
    """Text of a catalog description: HTML entities decoded, tags removed, spaces tidied."""
    text = unescape(str(text or ""))
    text = re.sub(r"<\s*(br|/p|/li|/div)\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    text = text.replace("\r", "")
    return re.sub(r"[ \t\xa0]+", " ", text).strip()


def wiki(text):
    """Escape what MediaWiki would interpret (links, templates, tables, bold/italic, magic words)."""
    text = text.replace("&", "&amp;")
    for char, entity in (("[", "&#91;"), ("]", "&#93;"), ("{", "&#123;"), ("}", "&#125;"), ("|", "&#124;"),
                         ("<", "&lt;"), (">", "&gt;")):
        text = text.replace(char, entity)
    text = re.sub(r"'{2,}", lambda m: "&#39;" * len(m.group()), text)
    return text.replace("__", "&#95;&#95;").replace("~~~", "&#126;&#126;&#126;")


def paragraphs(text):
    """Description as wikitext paragraphs; a line starting like a list or heading is protected."""
    result = []
    for block in re.split(r"\n\s*\n", plain(text)):
        lines = []
        for line in block.split("\n"):
            line = wiki(line.strip())
            if line.startswith(("*", "#", ":", ";", "=", "-", " ")):
                line = "<nowiki/>" + line
            lines.append(line)
        if any(lines):
            result.append(" ".join(l for l in lines if l))
    return "\n\n".join(result)


def summary(text, size=110):
    """First sentence of a description, short, escaped, for list lines."""
    first = " ".join(plain(text).split())
    cut = re.split(r"(?<=[.!?])\s", first, maxsplit=1)[0]
    if len(cut) > size:
        cut = cut[:size].rsplit(" ", 1)[0] + "…"
    return wiki(cut)


def url(value):
    """A URL safe inside a template parameter and an external link."""
    return re.sub(r"[ |{}\[\]<>\"]", lambda m: f"%{ord(m.group()):02X}", str(value))


def title_safe(text):
    text = unicodedata.normalize("NFC", str(text or ""))
    text = re.sub(r"[#<>\[\]|{}]", "", text).replace("_", " ").replace(":", " -")
    text = re.sub(r"~{3,}", "~", text)
    text = re.sub(r"\s+", " ", text).strip(" /")
    return text[:180] or "Logiciel sans nom"


def title_key(title):
    """MediaWiki treats titles case-insensitively on their first letter."""
    return title[:1].upper() + title[1:]


def letter(name):
    base = unicodedata.normalize("NFD", name).encode("ascii", "ignore").decode().upper()[:1]
    return base if base.isalpha() else ("0-9" if base.isdigit() else "#")


# --------------------------------------------------------------------------- data

def load_labels():
    data = yaml.safe_load(LABELS_FILE.read_text(encoding="utf-8"))
    types = {k: (v["label"], v.get("detail")) for k, v in data["types"].items()}
    categories = {k: (v["label"], v.get("detail")) for k, v in data["categories"].items()}
    subs = dict(data["subcategories"])
    return types, categories, subs


def load_sheets(directory, limit):
    sheets = []
    for path in sorted(directory.glob("*.yaml")):
        try:
            data = yaml.load(path.read_text(encoding="utf-8"), Loader=_Loader)
        except yaml.YAMLError:
            print(f"  ! {path.name} illisible, ignoré", file=sys.stderr)
            continue
        if not isinstance(data, dict) or not data.get("name"):
            continue
        if (data.get("review") or {}).get("status") == "rejected" or data.get("repository_kind") == "not-software":
            continue
        data["_file"] = path.stem
        data["_score"] = data.get("score") if data.get("score") is not None else sheet_score(data)
        data["_score"] = 0 if data["_score"] is None else data["_score"]
        sheets.append(data)
        if limit and len(sheets) >= limit:
            break
    return sheets


def assign_titles(sheets):
    """One unique page title per sheet; same-name software get "Name (login)". Returns (titles, ambiguous)."""
    groups = defaultdict(list)
    for sheet in sheets:
        groups[title_key(title_safe(sheet["name"])).lower()].append(sheet)
    titles, ambiguous = {}, {}
    used = set()
    for key, members in groups.items():
        if len(members) == 1:
            title = title_key(title_safe(members[0]["name"]))
            titles[members[0]["_file"]] = title
            used.add(title.lower())
            continue
        base = title_key(title_safe(members[0]["name"]))
        ambiguous[base] = []
        for sheet in sorted(members, key=lambda s: (-s["_score"], s["_file"])):
            tag = title_safe(sheet.get("login") or sheet["_file"])
            title = f"{base} ({tag})"
            if title.lower() in used or tag.lower() == base.lower():
                title = f"{base} ({title_safe(sheet['_file'])})"
            used.add(title.lower())
            titles[sheet["_file"]] = title
            ambiguous[base].append(sheet)
    return titles, ambiguous


# --------------------------------------------------------------------------- pages

def link(title, label=None):
    return f"[[{title}|{label}]]" if label and label != title else f"[[{title}]]"


def item(sheet, titles, with_score=False):
    line = "* " + link(titles[sheet["_file"]], wiki(sheet["name"]))
    if with_score:
        line += f" (note {sheet['_score']})"
    text = summary(sheet.get("description"))
    return line + (f" — {text}" if text else "")


def lettered(sheets, titles):
    """Alphabetical list, with one heading per letter when the list is long."""
    ordered = sorted(sheets, key=lambda s: unicodedata.normalize("NFD", s["name"]).casefold())
    if len(ordered) <= 30:
        return "\n".join(item(s, titles) for s in ordered)
    out, current = [], None
    for sheet in ordered:
        initial = letter(sheet["name"])
        if initial != current:
            out.append(f"\n=== {initial} ===")
            current = initial
        out.append(item(sheet, titles))
    return "\n".join(out).strip()


def listing_pages(title, heading, intro, members, titles, top_score, home, extra_sections=""):
    """The page of a tag (software scoring `top_score` and above) and its /Autres subpage (the others)."""
    top = [s for s in members if s["_score"] >= top_score]
    others = sorted((s for s in members if s["_score"] < top_score), key=lambda s: (-s["_score"], s["name"].casefold()))
    body = [f"{intro}\n", f"[[{home}|← Accueil]]\n"]
    if extra_sections:
        body.append(extra_sections)
    body.append(f"== Logiciels ({len(top)}) ==")
    body.append(lettered(top, titles) if top else "''Aucun logiciel avec une note de {0} ou plus pour l'instant.''".format(top_score))
    if others:
        body.append(f"\n== Autres logiciels ==\n{link(f'{title}/{OTHERS}', f'{len(others)} autres logiciels (note inférieure à {top_score})')}")
    pages = {title: "\n".join(body) + f"\n\n<small>Page générée automatiquement le {today()} : ne pas modifier à la main.</small>\n"}
    if others:
        pages[f"{title}/{OTHERS}"] = (
            f"Logiciels de « {heading} » dont la note est inférieure à {top_score}, de la mieux notée à la moins bien notée.\n\n"
            f"{link(title, '← ' + heading)}\n\n== Logiciels ({len(others)}) ==\n"
            + "\n".join(item(s, titles, with_score=True) for s in others) + "\n")
    return pages


def card(sheet, titles, types, categories, subs):
    def links(values, prefix, labels, parent=None):
        out = []
        for value in values or []:
            if prefix == "sub":
                cat = value.split("/")[0]
                if value in subs and cat in categories:
                    out.append(link(f"Catégorie/{categories[cat][0]}/{subs[value]}", subs[value]))
            elif value in labels:
                out.append(link(f"{prefix}/{labels[value][0]}", labels[value][0]))
        return ", ".join(out)

    tags = sheet.get("tags") or {}
    lic = sheet.get("license") or {}
    metrics = sheet.get("metrics") or {}
    review = sheet.get("review") or {}
    osi = {True: "oui", False: "non"}.get(lic.get("osi_approved"), "")
    params = {
        "nom": f"<nowiki>{plain(sheet['name']).replace('</nowiki>', '')}</nowiki>",
        "score": sheet["_score"],
        "site": url(sheet["website"]) if sheet.get("website") else "",
        "depot": url(sheet["repository"]) if sheet.get("repository") else "",
        "licence": f"<nowiki>{lic.get('spdx') or plain(lic.get('name'))}</nowiki>" if (lic.get("spdx") or lic.get("name")) else "",
        "osi": osi,
        "types": links(tags.get("type"), "Type", types),
        "categories": links(tags.get("category"), "Catégorie", categories),
        "sous_categories": links(tags.get("subcategory"), "sub", None),
        "plateformes": ", ".join(wiki(plain(p)) for p in sheet.get("platforms") or []),
        "organisations": ", ".join(wiki(plain(o.get("name"))) for o in sheet.get("organizations") or [] if isinstance(o, dict)),
        "auteurs": ", ".join(wiki(plain(a)) for a in (sheet.get("authors") or [])[:8]),
        "version": wiki(plain(sheet.get("version"))) if sheet.get("version") else "",
        "etoiles": metrics.get("stars", ""),
        "dernier_push": str(metrics.get("pushed_at") or "")[:10],
        "statut": {"pending": "en cours de revue", "validated": "validée"}.get(review.get("status"), ""),
        "confiance": {"low": "faible", "medium": "moyenne", "high": "élevée"}.get(review.get("confidence"), ""),
    }
    rows = "\n".join(f"| {k} = {v}" for k, v in params.items() if v != "")
    return "{{Fiche logiciel\n" + rows + "\n}}"


def software_page(sheet, titles, types, categories, subs):
    parts = [card(sheet, titles, types, categories, subs)]
    description = paragraphs(sheet.get("description"))
    parts.append(f"'''{wiki(plain(sheet['name']))}''' " + (description if description else "''Description non renseignée.''"))
    sources = []
    for s in sheet.get("sources") or []:
        if isinstance(s, dict) and s.get("url"):
            sources.append(f"* [{url(s['url'])} {wiki(plain(s.get('catalog')))}]" + (f" (consulté le {s['accessed']})" if s.get("accessed") else ""))
    if sources:
        parts.append("== Sources ==\n" + "\n".join(sources))
    parts.append("<small>Fiche générée automatiquement à partir des données LibreSoft Index : ne pas modifier à la main.</small>")
    return "\n\n".join(parts) + "\n"


TEMPLATE_TEXT = """<includeonly><table class="wikitable" style="float:right; clear:right; margin:0 0 1em 1em; max-width:26em;">
<caption>'''{{{nom}}}'''</caption>
<tr><th>Note</th><td>{{{score|?}}} / 10</td></tr>
{{#if:{{{site|}}}|<tr><th>Site</th><td>[{{{site}}} site officiel]</td></tr>}}
{{#if:{{{depot|}}}|<tr><th>Dépôt</th><td>[{{{depot}}} code source]</td></tr>}}
{{#if:{{{licence|}}}|<tr><th>Licence</th><td>{{{licence}}}{{#if:{{{osi|}}}| (reconnue open source : {{{osi}}})}}</td></tr>}}
{{#if:{{{types|}}}|<tr><th>Types</th><td>{{{types}}}</td></tr>}}
{{#if:{{{categories|}}}|<tr><th>Catégories</th><td>{{{categories}}}</td></tr>}}
{{#if:{{{sous_categories|}}}|<tr><th>Sous-catégories</th><td>{{{sous_categories}}}</td></tr>}}
{{#if:{{{plateformes|}}}|<tr><th>Plateformes</th><td>{{{plateformes}}}</td></tr>}}
{{#if:{{{organisations|}}}|<tr><th>Organisations</th><td>{{{organisations}}}</td></tr>}}
{{#if:{{{auteurs|}}}|<tr><th>Auteurs</th><td>{{{auteurs}}}</td></tr>}}
{{#if:{{{version|}}}|<tr><th>Version</th><td>{{{version}}}</td></tr>}}
{{#if:{{{etoiles|}}}|<tr><th>Étoiles</th><td>{{{etoiles}}}{{#if:{{{dernier_push|}}}| (dernière activité : {{{dernier_push}}})}}</td></tr>}}
{{#if:{{{statut|}}}|<tr><th>Fiche</th><td>{{{statut}}}{{#if:{{{confiance|}}}|, confiance {{{confiance}}}}}</td></tr>}}
</table></includeonly><noinclude>
Carte d'un logiciel, remplie par le script ''publish.py'' à partir des fichiers YAML de LibreSoft Index. Tous les paramètres sauf ''nom'' sont facultatifs : une ligne sans valeur n'est pas affichée. Nécessite l'extension ParserFunctions.

Paramètres : nom, score, site, depot, licence, osi, types, categories, sous_categories, plateformes, organisations, auteurs, version, etoiles, dernier_push, statut, confiance.
</noinclude>
"""


def build_pages(sheets, args):
    types, categories, subs = load_labels()
    titles, ambiguous = assign_titles(sheets)
    home = args.main_title
    by_type, by_cat, by_sub = defaultdict(list), defaultdict(list), defaultdict(list)
    unclassified = []
    for sheet in sheets:
        tags = sheet.get("tags") or {}
        for t in tags.get("type") or []:
            by_type[t].append(sheet)
        for c in tags.get("category") or []:
            by_cat[c].append(sheet)
        for s in tags.get("subcategory") or []:
            by_sub[s].append(sheet)
        if not tags.get("type") and not tags.get("category"):
            unclassified.append(sheet)

    pages = {TEMPLATE: TEMPLATE_TEXT}
    # software pages and disambiguation pages
    for sheet in sheets:
        pages[titles[sheet["_file"]]] = software_page(sheet, titles, types, categories, subs)
    for base, members in ambiguous.items():
        pages.setdefault(base, "'''" + wiki(base) + "''' peut désigner plusieurs logiciels :\n\n"
                         + "\n".join(item(s, titles) for s in members) + "\n")

    # category pages (+ sub-tag pages)
    for cat, (label, detail) in categories.items():
        members = by_cat.get(cat, [])
        if not members:
            continue
        subtags = [s for s in subs if s.startswith(cat + "/") and by_sub.get(s)]
        in_sub = {s["_file"] for sub in subtags for s in by_sub[sub]}
        sub_section = ""
        if subtags:
            lines = [f"* {link(f'Catégorie/{label}/{subs[s]}', subs[s])} ({len(by_sub[s])})" for s in sorted(subtags, key=lambda s: subs[s])]
            sub_section = "== Sous-catégories ==\n" + "\n".join(lines) + "\n"
        pages.update(listing_pages(
            f"Catégorie/{label}", label, f"'''{label}''' : " + (f"{detail}. " if detail else "") + f"{len(members)} logiciels.",
            [s for s in members if s["_file"] not in in_sub], titles, args.top_score, home, sub_section))
        for sub in subtags:
            pages.update(listing_pages(f"Catégorie/{label}/{subs[sub]}", subs[sub],
                                       f"'''{subs[sub]}''' (catégorie {link(f'Catégorie/{label}', label)}) : {len(by_sub[sub])} logiciels.",
                                       by_sub[sub], titles, args.top_score, home))
    # type pages
    for kind, (label, detail) in types.items():
        members = by_type.get(kind, [])
        if members:
            pages.update(listing_pages(f"Type/{label}", label, f"'''{label}''' : " + (f"{detail}. " if detail else "") + f"{len(members)} logiciels.",
                                       members, titles, args.top_score, home))
    if unclassified:
        pages.update(listing_pages(UNCLASSIFIED, UNCLASSIFIED, f"Logiciels sans type ni catégorie ({len(unclassified)}) : fiches à compléter.",
                                   unclassified, titles, args.top_score, home))

    # main page
    cat_lines = [f"* {link(f'Catégorie/{lab}', lab)} ({len(by_cat[c])})" for c, (lab, _) in categories.items() if by_cat.get(c)]
    type_lines = [f"* {link(f'Type/{lab}', lab)} ({len(by_type[t])})" for t, (lab, _) in types.items() if by_type.get(t)]
    main = [
        "'''LibreSoft Index''' référence les logiciels open source existants et les classe pour retrouver facilement les solutions disponibles et leurs alternatives.\n",
        f"{len(sheets)} logiciels référencés.\n",
        "== Par catégorie ==", *cat_lines, "", "== Par type ==", *type_lines, "",
    ]
    if unclassified:
        main += ["== Maintenance ==", f"* {link(UNCLASSIFIED)} ({len(unclassified)})", ""]
    main.append(f"<small>Page générée automatiquement le {today()} : ne pas modifier à la main.</small>")
    pages[home] = "\n".join(main) + "\n"
    return pages


# --------------------------------------------------------------------------- output

_XML_BAD = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def xml_text(text):
    return escape(_XML_BAD.sub("", text))


def xml_file(pages, stamp, comment):
    out = [f'<mediawiki xmlns="{NS}" version="0.11" xml:lang="fr">',
           "  <siteinfo><sitename>LibreSoft Index</sitename><case>first-letter</case></siteinfo>"]
    for title, text in pages:
        out.append(f"  <page>\n    <title>{xml_text(title)}</title>\n    <revision>\n      <timestamp>{stamp}</timestamp>\n"
                   f"      <contributor><username>LibreSoftIndex</username></contributor>\n      <comment>{xml_text(comment)}</comment>\n"
                   f"      <model>wikitext</model>\n      <format>text/x-wiki</format>\n"
                   f'      <text xml:space="preserve">{xml_text(text)}</text>\n    </revision>\n  </page>')
    out.append("</mediawiki>\n")
    return "\n".join(out)


def write_output(pages, args):
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    if args.format == "files":
        for title, text in pages.items():
            (out / (title.replace("/", "∕").replace(":", "꞉") + ".wiki")).write_text(text, encoding="utf-8")
        return len(pages)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    items = list(pages.items())
    # the template and the main page come first, in the first file
    items.sort(key=lambda kv: (kv[0] not in (TEMPLATE, args.main_title), kv[0] != TEMPLATE))
    chunks = [items[i:i + args.chunk] for i in range(0, len(items), args.chunk)]
    for number, chunk in enumerate(chunks, 1):
        (out / f"import-{number:03d}.xml").write_text(xml_file(chunk, stamp, f"Import LibreSoft Index du {today()}"), encoding="utf-8")
    return len(chunks)


def main():
    parser = base_parser(__doc__)
    parser.set_defaults(out=ROOT / "data" / "wiki")
    parser.add_argument("--source", type=Path, default=ROOT / "data" / "validated",
                        help="dossier des fiches à publier (défaut : data/validated ; data/candidates pour essayer)")
    parser.add_argument("--format", choices=("xml", "files"), default="xml",
                        help="xml : fichiers d'import MediaWiki ; files : un fichier .wiki par page")
    parser.add_argument("--main-title", default="Accueil", help="titre de la page principale (défaut Accueil)")
    parser.add_argument("--top-score", type=int, default=9, help="note minimale pour figurer sur la page principale d'une liste (défaut 9)")
    parser.add_argument("--chunk", type=int, default=1000, help="pages par fichier XML (défaut 1000)")
    args = parser.parse_args()
    if not args.source.is_dir():
        sys.exit(f"Dossier introuvable : {args.source}")

    sheets = load_sheets(args.source, args.limit)
    if not sheets:
        sys.exit(f"Aucune fiche publiable dans {args.source} (essayer --source data/candidates).")
    pages = build_pages(sheets, args)

    kinds = defaultdict(int)
    for title in pages:
        kind = ("modèle" if title == TEMPLATE else "page principale" if title == args.main_title else
                "sous-page Autres" if title.endswith("/" + OTHERS) else
                "liste catégorie/sous-tag" if title.startswith("Catégorie/") else
                "liste type" if title.startswith("Type/") else "logiciel ou autre")
        kinds[kind] += 1
    print(f"{len(sheets)} fiches lues dans {args.source} -> {len(pages)} pages wiki :")
    for kind, count in sorted(kinds.items(), key=lambda kv: -kv[1]):
        print(f"  {count:>6}  {kind}")
    if args.show:
        for title in (args.main_title, next(t for t in pages if t.startswith("Catégorie/")), pages and next(
                t for t in pages if t not in (TEMPLATE, args.main_title) and not t.startswith(("Catégorie/", "Type/")))):
            print(f"\n----- {title} -----\n{pages[title][:1800]}")
    if not args.apply:
        print("\nSimulation : rien n'a été écrit ; relancer avec --apply pour écrire dans " + str(args.out))
        return
    count = write_output(pages, args)
    print(f"{count} fichier(s) écrit(s) dans {args.out}")


if __name__ == "__main__":
    main()
