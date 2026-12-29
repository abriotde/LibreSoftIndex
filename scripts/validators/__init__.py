"""Validators of software sheets, run in this order by scripts/validate.py.

Each module exposes `validate(path, data, ctx) -> list[Issue]`:
  yaml_syntax  the file is readable YAML holding one mapping (also provides `load`)
  schema       the sheet follows schemas/software.schema.yaml
  semantic     coherence and completeness (tags, license, URLs); depends on the profile
  sources      `sources:` are complete, dated and consistent with the sheet
  references   links between sheets (logins, forks, dependencies, duplicates)

An Issue with a `field` is a missing value that validate.py --interactive can complete.
"""

from dataclasses import dataclass, field as dataclass_field
from pathlib import Path

ERROR = "error"
WARNING = "warning"


@dataclass
class Issue:
    path: Path
    severity: str          # ERROR or WARNING
    code: str              # "<validator>.<rule>", e.g. "semantic.missing"
    message: str
    field: str = ""        # dotted name of the missing field (e.g. "tags.type"), if it can be completed


@dataclass
class Context:
    """Shared state of one validation run."""
    profile: str = "candidate"          # "candidate" or "validated" (stricter)
    index: dict = dataclass_field(default_factory=dict)       # path -> parsed sheet (all readable sheets)
    logins: dict = dataclass_field(default_factory=dict)      # lower-case login -> [paths]
    repositories: dict = dataclass_field(default_factory=dict)  # normalized repository URL -> [paths]
    names: set = dataclass_field(default_factory=set)         # lower-case software names
    check_urls: bool = False
    delay: float = 1.0
