"""Which modules decide whether kept Zoopla alert emails are read again."""

import ast
import importlib
import importlib.util
from pathlib import Path
from types import ModuleType

import zoopla.alert_parser
import zoopla.listing_parser
from flathunt.defs.zoopla import alerts
from flathunt.parse_guard import source_fingerprint


def _is_zoopla(name: str) -> bool:
    return name == "zoopla" or name.startswith("zoopla.")


def _direct_zoopla_imports(module: ModuleType) -> set[ModuleType]:
    """The ``zoopla`` modules imported by name, from the package or relatively."""
    if module.__file__ is None:
        return set()
    found: set[ModuleType] = set()
    for node in ast.walk(ast.parse(Path(module.__file__).read_text())):
        if isinstance(node, ast.Import):
            found |= {
                importlib.import_module(alias.name)
                for alias in node.names
                if _is_zoopla(alias.name)
            }
        elif isinstance(node, ast.ImportFrom):
            name = importlib.util.resolve_name(
                "." * node.level + (node.module or ""), module.__package__
            )
            if not _is_zoopla(name):
                continue
            source = importlib.import_module(name)
            for alias in node.names:
                # "from zoopla import models" names a module, whereas
                # "from zoopla.models import AlertType" names something in one.
                member = getattr(source, alias.name, None)
                found.add(member if isinstance(member, ModuleType) else source)
    return found


def _zoopla_modules_used_by(module: ModuleType) -> set[ModuleType]:
    """The module and every ``zoopla`` module it imports, directly or not."""
    found: set[ModuleType] = set()
    pending = {module}
    while pending:
        current = pending.pop()
        found.add(current)
        pending |= _direct_zoopla_imports(current) - found
    return found


def test_fingerprint_covers_exactly_what_the_alert_parser_uses() -> None:
    used = _zoopla_modules_used_by(zoopla.alert_parser)

    assert set(alerts._PARSER_MODULES) == used
    assert zoopla.listing_parser not in used
    assert source_fingerprint(*alerts._PARSER_MODULES) == alerts._PARSER_FINGERPRINT
