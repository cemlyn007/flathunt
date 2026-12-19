"""Which modules decide whether kept Zoopla alert emails are read again."""

import ast
import importlib
from pathlib import Path
from types import ModuleType

import zoopla.alert_parser
import zoopla.listing_parser
from flathunt.defs.zoopla import alerts
from flathunt.parse_guard import source_fingerprint


def _zoopla_modules_used_by(module: ModuleType) -> set[ModuleType]:
    """The module and every ``zoopla`` module it imports, directly or not."""
    found: set[ModuleType] = set()
    pending = [module]
    while pending:
        current = pending.pop()
        if current in found or current.__file__ is None:
            continue
        found.add(current)
        for node in ast.walk(ast.parse(Path(current.__file__).read_text())):
            if isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            elif isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            else:
                continue
            pending += [
                importlib.import_module(name)
                for name in names
                if name.startswith("zoopla.")
            ]
    return found


def test_fingerprint_covers_exactly_what_the_alert_parser_uses() -> None:
    used = _zoopla_modules_used_by(zoopla.alert_parser)

    assert set(alerts._PARSER_MODULES) == used
    assert zoopla.listing_parser not in used
    assert source_fingerprint(*alerts._PARSER_MODULES) == alerts._PARSER_FINGERPRINT
