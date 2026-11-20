"""
UAMMD-structured plugins, Python side.

A plugin is a Python package that ships the compiled ``.so`` together with the
typed classes generated from its ``/*@uammd-schema*/`` blocks (``uammd_schema.py
plugin``). Importing the package registers it here::

    from uammd_quartic.Interactors import Bond2 as QBond2
    sim.add(QBond2.Quartic(ids=..., K2=1, K4=10, r0=1))

``sim.add`` notices the component comes from a plugin and records it in the
``plugins`` section of the simulation::

    "plugins": {"labels": ["name", "version", "path"],
                "data":   [["quartic", "0.1.0", "/abs/path/libquartic.so"]]}

``sim.run()`` loads those libraries before starting UAMMD-structured, and the
command line ``UAMMDlauncher`` does the same when it reads the JSON. If the
path does not exist on the machine that runs the simulation, the plugin is
looked up by name: first among installed packages that declare a
``pyuammd.plugins`` entry point, then as ``lib<name>.so`` in the directories of
``UAMMD_STRUCTURED_PLUGIN_PATH``.
"""

import ctypes
import json
import os
from dataclasses import dataclass
from importlib.metadata import entry_points
from pathlib import Path
from typing import Dict, List, Optional, Union

# Must match UAMMD_STRUCTURED_PLUGIN_ABI_VERSION in structured/include/Utils/Plugins/Plugin.cuh
ABI_VERSION = 1
ENTRY_POINT_GROUP = "pyuammd.plugins"
SECTION_LABELS = ["name", "version", "path"]


@dataclass(frozen=True)
class Plugin:
    name: str
    version: str
    library: Path
    package: Optional[str] = None

    def row(self):
        return [self.name, self.version, str(self.library)]


_registry: Dict[str, Plugin] = {}
_loaded = set()


def register(plugin: Plugin) -> Plugin:
    old = _registry.get(plugin.name)
    if old is not None and old.library != plugin.library:
        raise ImportError(f"plugin '{plugin.name}' is registered twice: "
                          f"{old.library} and {plugin.library}")
    _registry[plugin.name] = plugin
    return plugin


def register_package(package_name: str, init_file: str) -> Plugin:
    """Called from the generated ``__init__.py`` of a plugin package."""
    pkg_dir = Path(init_file).resolve().parent
    meta = json.loads((pkg_dir / "schema.json").read_text())["plugin"]
    library = pkg_dir / meta["library"]
    if not library.exists():
        raise ImportError(f"plugin '{meta['name']}': {library} not found (is the plugin built?)")
    return register(Plugin(meta["name"], meta["version"], library, package_name))


def _from_entry_points(name=None):
    for ep in entry_points(group=ENTRY_POINT_GROUP):
        if name is None or ep.name == name:
            ep.load()  # importing the package registers the plugin


def get(name: str) -> Plugin:
    """Registered plugin by name (imports installed plugin packages if needed)."""
    if name not in _registry:
        _from_entry_points(name)
    if name not in _registry:
        raise KeyError(f"plugin '{name}' is not available: import its package or install it "
                       f"(it must declare a '{ENTRY_POINT_GROUP}' entry point)")
    return _registry[name]


def available() -> List[str]:
    """Names of every plugin that is imported or installed."""
    _from_entry_points()
    return sorted(_registry)


# ---------------------------------------------------------------------------- loading

class _Info(ctypes.Structure):
    _fields_ = [("abiVersion", ctypes.c_int), ("realSize", ctypes.c_int),
                ("name", ctypes.c_char_p), ("version", ctypes.c_char_p)]


def load_library(path: Union[str, Path], name: Optional[str] = None) -> None:
    """dlopen a plugin library into this process; its components register in the core.

    The core library (loaded by pyUAMMDlauncher) must already be in the process,
    so this is called right before running a simulation.
    """
    path = Path(path).resolve()
    if path in _loaded:
        return
    lib = ctypes.CDLL(str(path), mode=os.RTLD_NOW | ctypes.RTLD_GLOBAL)
    try:
        info_fn = lib.uammd_structured_plugin_info
    except AttributeError:
        raise ImportError(f"{path} is not a UAMMD-structured plugin "
                          "(missing UAMMD_STRUCTURED_PLUGIN(...))") from None
    info_fn.restype = ctypes.POINTER(_Info)
    info = info_fn().contents
    if info.abiVersion != ABI_VERSION:
        raise ImportError(f"plugin {info.name.decode()} uses plugin ABI {info.abiVersion}, "
                          f"this pyUAMMD expects {ABI_VERSION}: rebuild the plugin")
    if name is not None and info.name.decode() != name:
        raise ImportError(f"expected plugin '{name}' but {path} is '{info.name.decode()}'")
    _loaded.add(path)


def _search_path(name):
    for d in filter(None, os.environ.get("UAMMD_STRUCTURED_PLUGIN_PATH", "").split(":")):
        for f in (f"lib{name}.so", f"{name}.so"):
            if (Path(d) / f).exists():
                return Path(d) / f
    return None


def resolve(name: str, path: Optional[str] = None) -> Path:
    if path and Path(path).exists():
        return Path(path)
    try:
        return get(name).library
    except KeyError:
        pass
    found = _search_path(name)
    if found is None:
        raise FileNotFoundError(f"plugin '{name}' not found (path {path!r}, no installed package, "
                                "not in UAMMD_STRUCTURED_PLUGIN_PATH)")
    return found


def load_section(section: dict) -> None:
    """Load every plugin listed in a simulation's ``plugins`` section."""
    labels = section["labels"]
    for row in section["data"]:
        entry = dict(zip(labels, row))
        load_library(resolve(entry["name"], entry.get("path")), entry["name"])


def add_to_section(sim_dict: dict, plugin: Plugin) -> None:
    section = sim_dict.setdefault("plugins", {"labels": list(SECTION_LABELS), "data": []})
    i = section["labels"].index("name")
    if all(row[i] != plugin.name for row in section["data"]):
        section["data"].append(plugin.row())


def merge_sections(dst_dict: dict, src_dict: dict) -> None:
    """Union of the ``plugins`` sections of two simulations (used by append)."""
    src = src_dict.get("plugins")
    if not src:
        return
    labels = src["labels"]
    for row in src["data"]:
        e = dict(zip(labels, row))
        add_to_section(dst_dict, Plugin(e["name"], e.get("version", ""), Path(e.get("path", ""))))
