"""Structure of the sheet against schemas/software.schema.yaml (built-in mini JSON-Schema checker)."""

import re
from datetime import date, datetime

import yaml

from lsi_common import SCHEMA_FILE

from . import ERROR, Issue

SCHEMA = yaml.safe_load(SCHEMA_FILE.read_text(encoding="utf-8"))

_TYPES = {
    "string": lambda v: isinstance(v, str),
    "null": lambda v: v is None,
    "boolean": lambda v: isinstance(v, bool),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "array": lambda v: isinstance(v, list),
    "object": lambda v: isinstance(v, dict),
    # YAML turns an unquoted 2026-12-21 into a date: accept it as well as an ISO string
    "date": lambda v: isinstance(v, (date, datetime)) or (isinstance(v, str) and _is_iso_date(v)),
}


def _is_iso_date(value):
    try:
        date.fromisoformat(value)
        return True
    except ValueError:
        return False


def check(value, schema, where="racine"):
    """Yield (location, message) for every violation of `schema` by `value`."""
    expected = schema.get("type")
    if expected is not None:
        names = expected if isinstance(expected, list) else [expected]
        if not any(_TYPES[n](value) for n in names):
            yield where, f"type attendu {'/'.join(names)}, trouvé {type(value).__name__}"
            return
    if "const" in schema and value != schema["const"]:
        yield where, f"doit valoir {schema['const']!r}"
    if "enum" in schema and value not in schema["enum"]:
        yield where, f"valeur {value!r} hors de la liste autorisée"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            yield where, f"{value} inférieur au minimum {schema['minimum']}"
        if "maximum" in schema and value > schema["maximum"]:
            yield where, f"{value} supérieur au maximum {schema['maximum']}"
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            yield where, "chaîne vide"
        if "pattern" in schema and not re.search(schema["pattern"], value):
            yield where, f"{value!r} ne respecte pas le motif {schema['pattern']}"
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                yield where, f"champ obligatoire « {key} » absent"
        props = schema.get("properties", {})
        extra = schema.get("additionalProperties", True)
        for key, sub in value.items():
            if key in props:
                yield from check(sub, props[key], f"{where}.{key}")
            elif extra is False:
                yield where, f"champ inconnu « {key} »"
            elif isinstance(extra, dict):
                yield from check(sub, extra, f"{where}.{key}")
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            yield where, f"au moins {schema['minItems']} élément(s) attendu(s)"
        if schema.get("uniqueItems") and len({repr(i) for i in value}) != len(value):
            yield where, "éléments en double"
        if "items" in schema:
            for index, item in enumerate(value):
                yield from check(item, schema["items"], f"{where}[{index}]")


# Empty/missing tags are reported by `semantic` as completable missing fields: not twice.
_REPORTED_BY_SEMANTIC = {("racine.tags.type", "au moins"), ("racine.tags.category", "au moins"),
                         ("racine", "champ obligatoire « tags » absent")}


def validate(path, data, ctx):
    return [Issue(path, ERROR, "schema.invalid", f"{where.removeprefix('racine.')} : {message}")
            for where, message in check(data, SCHEMA)
            if not any(where == w and message.startswith(m) for w, m in _REPORTED_BY_SEMANTIC)]
