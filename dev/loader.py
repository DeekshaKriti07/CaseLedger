"""Register stand-ins for teammate modules that are not in the repository yet.

Real modules in app/ always win, so this needs no change after merging.
"""
import importlib
import importlib.util
import sys

import app

TEAMMATE_MODULES = ("db", "audit", "integrity", "contradict")


def load_missing_modules() -> list[str]:
    stubbed = []
    for name in TEAMMATE_MODULES:
        if importlib.util.find_spec(f"app.{name}") is None:
            module = importlib.import_module(f"dev.stubs.{name}")
            sys.modules[f"app.{name}"] = module
            setattr(app, name, module)
            stubbed.append(name)
    return stubbed
