"""Which modules decide whether kept alert emails are read again, on either site."""

import ast
import importlib
import importlib.util
from pathlib import Path
from types import ModuleType

import rightmove.email_parser
import zoopla.alert_parser
import zoopla.listing_parser
from flathunt.defs import rightmove_email as flathunt_rightmove
from flathunt.defs import zoopla as flathunt_zoopla
from flathunt.storage.parse_guard import source_fingerprint


def _direct_site_imports(module: ModuleType) -> set[ModuleType]:
    """The modules of its own site package (``zoopla``, say) a module imports.

    They may be imported by name, from the package or relatively.
    """
    site = module.__name__.partition(".")[0]
    if module.__file__ is None:
        return set()
    found: set[ModuleType] = set()
    for node in ast.walk(ast.parse(Path(module.__file__).read_text())):
        if isinstance(node, ast.Import):
            found |= {
                importlib.import_module(alias.name)
                for alias in node.names
                if alias.name.partition(".")[0] == site
            }
        elif isinstance(node, ast.ImportFrom):
            name = importlib.util.resolve_name(
                "." * node.level + (node.module or ""), module.__package__
            )
            if name.partition(".")[0] != site:
                continue
            source = importlib.import_module(name)
            for alias in node.names:
                # "from zoopla import models" names a module, whereas
                # "from zoopla.models import AlertType" names something in one.
                member = getattr(source, alias.name, None)
                found.add(member if isinstance(member, ModuleType) else source)
    return found


def _site_modules_used_by(module: ModuleType) -> set[ModuleType]:
    """The module and every module of its site it imports, directly or not."""
    found: set[ModuleType] = set()
    pending = {module}
    while pending:
        current = pending.pop()
        found.add(current)
        pending |= _direct_site_imports(current) - found
    return found


def test_fingerprint_covers_exactly_what_the_alert_parser_uses() -> None:
    used = _site_modules_used_by(zoopla.alert_parser)

    modules = flathunt_zoopla._PARSER_MODULES
    assert set(modules) == used
    assert zoopla.listing_parser not in used
    assert source_fingerprint(*modules) == flathunt_zoopla._SOURCE.fingerprint


def test_rightmove_fingerprint_covers_exactly_what_the_alert_parser_uses() -> None:
    modules = flathunt_rightmove._PARSER_MODULES

    assert set(modules) == _site_modules_used_by(rightmove.email_parser)
    assert source_fingerprint(*modules) == flathunt_rightmove._SOURCE.fingerprint
