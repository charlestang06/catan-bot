"""Resolve the former package name used by archived research and checkpoints."""

import importlib
import importlib.util
import sys


class _LegacyModules:
    def find_spec(self, fullname, path=None, target=None):
        if not fullname.startswith("colonist_rl."):
            return None
        name = "catan_bot" + fullname[len("colonist_rl"):]
        spec = importlib.util.find_spec(name)
        if spec is None:
            return None
        return importlib.util.spec_from_loader(
            fullname, self, origin=spec.origin, is_package=spec.submodule_search_locations is not None
        )

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        name = module.__name__
        sys.modules[name] = importlib.import_module("catan_bot" + name[len("colonist_rl"):])

    def get_code(self, fullname):
        # runpy uses the loader directly for python -m.
        name = "catan_bot" + fullname[len("colonist_rl"):]
        return importlib.util.find_spec(name).loader.get_code(name)


def install():
    sys.meta_path.insert(0, _LegacyModules())
    sys.modules["colonist_rl"] = importlib.import_module("catan_bot")
