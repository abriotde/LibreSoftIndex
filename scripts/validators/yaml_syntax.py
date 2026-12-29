"""YAML syntax: readable UTF-8, valid YAML, one mapping, no repeated top-level key."""

import re
from collections import Counter

import yaml

from . import ERROR, Issue

try:
    _Loader = yaml.CSafeLoader
except AttributeError:  # PyYAML built without libyaml
    _Loader = yaml.SafeLoader

_TOP_KEY = re.compile(r"^([A-Za-z_][\w-]*):", re.M)


def load(path):
    """Return (data, issues). `data` is None when the file cannot be used by the other validators."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        return None, [Issue(path, ERROR, "yaml.read", f"fichier illisible : {error}")]
    if not text.strip():
        return None, [Issue(path, ERROR, "yaml.empty", "fichier vide")]
    try:
        data = yaml.load(text, Loader=_Loader)
    except yaml.YAMLError as error:
        detail = str(error).replace("\n", " ")[:200]
        return None, [Issue(path, ERROR, "yaml.syntax", f"YAML invalide : {detail}")]
    if not isinstance(data, dict):
        return None, [Issue(path, ERROR, "yaml.not-mapping",
                            f"la racine doit être un dictionnaire, trouvé {type(data).__name__}")]
    issues = [Issue(path, ERROR, "yaml.duplicate-key", f"clé « {key} » répétée à la racine")
              for key, count in Counter(_TOP_KEY.findall(text)).items() if count > 1]
    return data, issues


def validate(path, data, ctx):
    return []  # everything is checked by `load`, which validate.py calls first
