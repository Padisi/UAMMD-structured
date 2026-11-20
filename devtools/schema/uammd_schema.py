#!/usr/bin/env python3
"""
UAMMD-structured component schema tool.

Each module documents, next to its REGISTER_* macro, the parameters and data it
needs in a YAML block:

    /*@uammd-schema
    type: [Bond2, HarmonicCommon_K]
    inherits: Bond2
    description: ...
    latex: 'U = ...'
    parameters:
      K:  {type: real, units: 'energy/distance^2', doc: Spring constant}
    data:
      r0: {type: real, units: distance, doc: Equilibrium distance}
    @*/

Shared fields and properties are declared once in ``/*@uammd-base ... @*/``
blocks (which need a ``name``) and pulled in through ``inherits``.

Block keys
    type        [Class, SubClass] (schema blocks only)
    inherits    base name
    section     where the entry goes in the simulation JSON:
                system | integrator | forceField | simulationStep |
                global.units | global.types | global.ensemble
    kind        parameters (default) | bond | singleRow | rows
    particles   particle id labels (kind: bond)
    key         label identifying each row (kind: rows)
    registered  false for entries read by the core instead of a REGISTER_* macro
    description, latex, parameters, data, requires

Field keys
    type (int|ullint|real|bool|string|real2..4|int2..4), doc, units,
    optional (bool), default, choices (list), ref (name of what it refers to)

Subcommands
    lint                 check schema blocks against the C++ code
    generate [--check]   write pyUAMMD/schema.json and the typed Python modules
    plugin               same for an external plugin: lint its sources and write
                         a Python package with its typed classes and schema.json
                         (bases are taken from the core pyUAMMD/schema.json)
"""

import argparse
import json
import keyword
import pprint
import re
import sys
import textwrap
from pathlib import Path

import yaml

ROOT       = Path(__file__).resolve().parents[2]
SRC_DIRS   = [ROOT / "structured" / "src", ROOT / "structured" / "include"]
DATA_JSON  = ROOT / "structured" / "Data.json"
PY_PKG     = ROOT / "pyUAMMD"
SCHEMA_OUT = PY_PKG / "schema.json"

BLOCK_RE    = re.compile(r"/\*@uammd-(schema|base)[ \t]*\n(.*?)^[ \t]*@\*/", re.S | re.M)
REGISTER_RE = re.compile(r"\bREGISTER_[A-Z_]+\s*\(\s*(\w+)\s*,\s*(\w+)\s*,([^()]*)\)", re.S)

VALID_TYPES = {"int", "ullint", "real", "bool", "string",
               "real2", "real3", "real4", "int2", "int3", "int4"}

CPP_TYPE_MAP = {"real": "real", "float": "real", "double": "real",
                "int": "int", "uint": "int", "ullint": "ullint", "bool": "bool",
                "std::string": "string", "string": "string",
                "real2": "real2", "real3": "real3", "real4": "real4",
                "int2": "int2", "int3": "int3", "int4": "int4"}

FIELD_KEYS  = {"type", "doc", "units", "optional", "default", "choices", "ref"}
COMMON_KEYS = {"inherits", "section", "kind", "particles", "key",
               "parameters", "data", "requires"}
SCHEMA_KEYS = COMMON_KEYS | {"type", "description", "latex", "registered"}
BASE_KEYS   = COMMON_KEYS | {"name"}
KINDS       = {"parameters", "bond", "singleRow", "rows"}

# section -> Python package holding the generated modules
SECTION_PACKAGE = {"system": "System", "integrator": "Integrators",
                   "forceField": "Interactors", "simulationStep": "SimulationSteps",
                   "global.units": "Global", "global.types": "Global",
                   "global.ensemble": "Global"}


def rel(p):
    try:
        return str(Path(p).relative_to(ROOT))
    except ValueError:
        return str(p)


def source_files(dirs=None):
    for d in (SRC_DIRS if dirs is None else dirs):
        for ext in ("*.cu", "*.cuh"):
            yield from sorted(d.rglob(ext))


def line_of(text, pos):
    return text.count("\n", 0, pos) + 1


def py_name(name):
    return name + "_" if keyword.iskeyword(name) or name in ("None", "True", "False") else name


def is_optional(spec):
    return bool(spec.get("optional")) or "default" in spec


# ---------------------------------------------------------------------------
# Extraction
# ---------------------------------------------------------------------------

def extract_blocks(dirs=None):
    """Return (schemas, bases, errors). Each item carries its source location."""
    schemas, bases, errors = [], {}, []
    for f in source_files(dirs):
        text = f.read_text(errors="replace")
        if "@uammd-" not in text:
            continue
        for m in BLOCK_RE.finditer(text):
            kind, body = m.group(1), textwrap.dedent(m.group(2))
            loc = f"{rel(f)}:{line_of(text, m.start())}"
            try:
                doc = yaml.safe_load(body) or {}
            except yaml.YAMLError as e:
                errors.append(f"{loc}: invalid YAML in @uammd-{kind} block: {e}")
                continue
            doc["_loc"], doc["_file"] = loc, f
            if kind == "base":
                name = doc.get("name")
                if not name:
                    errors.append(f"{loc}: @uammd-base block without 'name'")
                elif name in bases:
                    errors.append(f"{loc}: base '{name}' already defined at {bases[name]['_loc']}")
                else:
                    bases[name] = doc
            else:
                schemas.append(doc)
    return schemas, bases, errors


def _check_fields(fields, where, errors):
    if fields is None:
        return {}
    if not isinstance(fields, dict):
        errors.append(f"{where}: expected a mapping of fields")
        return {}
    for name, spec in fields.items():
        if not isinstance(spec, dict):
            errors.append(f"{where}: field '{name}' must be a mapping")
            continue
        unknown = set(spec) - FIELD_KEYS
        if unknown:
            errors.append(f"{where}: field '{name}' has unknown keys {sorted(unknown)}")
        if spec.get("type") not in VALID_TYPES:
            errors.append(f"{where}: field '{name}' has invalid type {spec.get('type')!r} "
                          f"(valid: {sorted(VALID_TYPES)})")
        if not spec.get("doc"):
            errors.append(f"{where}: field '{name}' has no 'doc'")
        if "choices" in spec and not (isinstance(spec["choices"], list) and spec["choices"]):
            errors.append(f"{where}: field '{name}' has an empty or invalid 'choices'")
    return fields


def resolve(schemas, bases):
    """Merge inheritance and return (components, errors)."""
    errors = []

    for b in bases.values():
        unknown = set(b) - BASE_KEYS - {"_loc", "_file"}
        if unknown:
            errors.append(f"{b['_loc']}: unknown keys {sorted(unknown)}")

    def chain(name, loc, seen=()):
        if name is None:
            return []
        if name in seen:
            errors.append(f"{loc}: inheritance cycle through '{name}'")
            return []
        if name not in bases:
            errors.append(f"{loc}: unknown base '{name}'")
            return []
        b = bases[name]
        return chain(b.get("inherits"), b["_loc"], seen + (name,)) + [b]

    components, seen_types = [], {}
    for s in schemas:
        loc = s["_loc"]
        unknown = set(s) - SCHEMA_KEYS - {"_loc", "_file"}
        if unknown:
            errors.append(f"{loc}: unknown keys {sorted(unknown)}")
        t = s.get("type")
        if not (isinstance(t, list) and len(t) == 2 and all(isinstance(x, str) for x in t)):
            errors.append(f"{loc}: 'type' must be [Class, SubClass]")
            continue
        key = tuple(t)
        if key in seen_types:
            errors.append(f"{loc}: {t} already documented at {seen_types[key]}")
            continue
        seen_types[key] = loc
        if not s.get("description"):
            errors.append(f"{loc}: missing 'description'")

        comp = {"type": list(t), "section": None, "kind": "parameters", "particles": [],
                "key": None, "parameters": {}, "data": {}, "requires": [],
                "description": " ".join(str(s.get("description", "")).split()),
                "latex": s.get("latex"), "registered": s.get("registered", True),
                "source": loc, "_file": s["_file"],
                "_own": set(s.get("parameters") or {}) | set(s.get("data") or {}),
                "_inherited": set()}

        for b in chain(s.get("inherits"), loc) + [s]:
            where = b["_loc"]
            for k in ("section", "kind", "key"):
                if k in b:
                    comp[k] = b[k]
            if "particles" in b:
                comp["particles"] = list(b["particles"])
            if b is not s:
                comp["_inherited"] |= set(b.get("parameters") or {}) | set(b.get("data") or {})
            comp["parameters"].update(_check_fields(b.get("parameters"), where, errors))
            comp["data"].update(_check_fields(b.get("data"), where, errors))
            comp["requires"] += [r for r in b.get("requires", []) if r not in comp["requires"]]

        if comp["section"] not in SECTION_PACKAGE:
            errors.append(f"{loc}: invalid or missing 'section' {comp['section']!r} "
                          f"(valid: {sorted(SECTION_PACKAGE)})")
        if comp["kind"] not in KINDS:
            errors.append(f"{loc}: invalid 'kind' {comp['kind']!r} (valid: {sorted(KINDS)})")
        clash = set(comp["parameters"]) & set(comp["data"]) | set(comp["particles"]) & (
            set(comp["parameters"]) | set(comp["data"]))
        if clash:
            errors.append(f"{loc}: names declared twice (parameters/data/particles): {sorted(clash)}")
        if comp["kind"] == "bond" and not comp["particles"]:
            errors.append(f"{loc}: bond component without 'particles' (missing 'inherits'?)")
        if comp["kind"] == "rows" and comp["key"] not in comp["data"]:
            errors.append(f"{loc}: rows component whose 'key' ({comp['key']!r}) is not a data field")
        components.append(comp)

    components.sort(key=lambda c: (c["section"] or "", tuple(c["type"])))
    return components, errors


def load_state_fields():
    """Per-particle columns accepted in the 'state' section (from Data.json)."""
    data = json.loads(DATA_JSON.read_text())
    fields = {"id": "int", "position": "real3"}
    for name, _, typ in data["State"]:
        fields[name] = typ
    return fields


# ---------------------------------------------------------------------------
# Lint against C++ code
# ---------------------------------------------------------------------------

def struct_body(text, name):
    m = re.search(r"\b(?:struct|class)\s+" + re.escape(name) + r"\b[^;{()]*\{", text)
    if not m:
        return None
    depth, i = 1, m.end()
    while i < len(text) and depth:
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        i += 1
    return text[m.end():i - 1]


GETPARAM_RE = re.compile(r"getParameter\s*<\s*([\w:]+)\s*>\s*\(\s*\"(\w+)\"\s*(,)?")
DATA_RE     = re.compile(r"\.at\s*\(\s*\"(\w+)\"\s*\)|\[\s*\"(\w+)\"\s*\]")
DELEGATE_RE = re.compile(r"\b(\w+)::(getStorageData|processBondParameters)\s*(?:<[^>]*>)?\s*\(")


def reads_in_struct(text, struct, seen=None):
    """Collect what a struct/class reads: {'parameters': {name: (cpp_type, has_default)}, 'data': set}."""
    seen = seen or set()
    out = {"parameters": {}, "data": set()}
    if struct in seen:
        return out
    seen.add(struct)
    body = struct_body(text, struct)
    if body is None:
        return None
    for m in GETPARAM_RE.finditer(body):
        out["parameters"][m.group(2)] = (m.group(1), bool(m.group(3)))
    out["data"].update(a or b for a, b in DATA_RE.findall(body))
    for other, _ in DELEGATE_RE.findall(body):
        sub = reads_in_struct(text, other, seen)
        if sub:
            out["parameters"].update(sub["parameters"])
            out["data"] |= sub["data"]
    return out


def registrations(dirs=None):
    """{(Class, SubClass): (file, text, class_or_alias)} for every REGISTER_* macro use."""
    regs = {}
    for f in source_files(dirs):
        text = f.read_text(errors="replace")
        if "REGISTER_" not in text:
            continue
        for m in REGISTER_RE.finditer(text):
            line_start = text.rfind("\n", 0, m.start()) + 1
            prefix = text[line_start:m.start()].lstrip()
            if prefix.startswith("#define") or prefix.startswith("//"):
                continue
            idents = re.findall(r"\w+", m.group(3))
            regs[(m.group(1), m.group(2))] = (f, text, idents[-1] if idents else None)
    return regs


def lint(components, strict=False, dirs=None):
    errors, warnings = [], []
    regs = registrations(dirs)
    documented = set()

    for c in components:
        key, loc = tuple(c["type"]), c["source"]
        if not c["registered"]:
            continue
        documented.add(key)
        if key not in regs:
            errors.append(f"{loc}: {list(key)} is documented but never registered")
            continue
        f, text, alias = regs[key]
        if Path(f) != Path(c["_file"]):
            warnings.append(f"{loc}: schema for {list(key)} lives in a different file than its "
                            f"REGISTER ({rel(f)})")

        struct = alias
        if alias:
            m = re.search(r"\busing\s+" + re.escape(alias) + r"\s*=\s*([^;]*);", text)
            if m:
                struct = re.findall(r"\w+", m.group(1))[-1]
        reads = reads_in_struct(text, struct) if struct else None
        if reads is None:
            warnings.append(f"{loc}: could not locate the C++ class for {list(key)}; "
                            "code/schema consistency not checked")
            continue

        all_p, all_d = set(c["parameters"]), set(c["data"]) | set(c["particles"])
        own_p = c["_own"] & set(c["parameters"]) - c["_inherited"]
        own_d = c["_own"] & set(c["data"]) - c["_inherited"]
        used_p, used_d = set(reads["parameters"]), reads["data"]

        for n in sorted(used_p - all_p):
            errors.append(f"{loc}: {list(key)} reads parameter '{n}' but it is not documented")
        for n in sorted(own_p - used_p):
            errors.append(f"{loc}: {list(key)} documents parameter '{n}' but the code never reads it")
        for n in sorted(used_d - all_d - all_p):
            errors.append(f"{loc}: {list(key)} reads data '{n}' but it is not documented")
        for n in sorted(own_d - used_d):
            errors.append(f"{loc}: {list(key)} documents data '{n}' but the code never reads it")

        for n, (cpp_t, has_default) in reads["parameters"].items():
            spec = c["parameters"].get(n)
            if not spec:
                continue
            expected = CPP_TYPE_MAP.get(cpp_t if cpp_t == "std::string" else cpp_t.split("::")[-1])
            if expected and expected != spec["type"]:
                errors.append(f"{loc}: parameter '{n}' is read as {cpp_t} but documented as {spec['type']}")
            if has_default and not is_optional(spec):
                errors.append(f"{loc}: parameter '{n}' has a default in C++ but is not marked optional")
            if not has_default and is_optional(spec):
                errors.append(f"{loc}: parameter '{n}' is documented optional but C++ requires it")

    missing = sorted(set(regs) - documented)
    msg = f"{len(missing)} registered component(s) have no @uammd-schema block"
    if missing:
        (errors if strict else warnings).append(
            msg + (":\n    " + "\n    ".join(f"{a}.{b}  ({rel(regs[(a, b)][0])})" for a, b in missing)
                   if strict else " (use --strict to list them as errors)"))
    return errors, warnings


# ---------------------------------------------------------------------------
# Python code generation
# ---------------------------------------------------------------------------

PY_SCALAR = {"int": "int", "ullint": "int", "real": "float", "bool": "bool", "string": "str",
             "real2": "Tuple[float, float]", "real3": "Tuple[float, float, float]",
             "real4": "Tuple[float, float, float, float]",
             "int2": "Tuple[int, int]", "int3": "Tuple[int, int, int]",
             "int4": "Tuple[int, int, int, int]"}

BASE_CLASS = {"parameters": "ParametersComponent", "bond": "BondComponent",
              "singleRow": "SingleRowComponent", "rows": "RowsComponent"}

HEADER = '''\
# ============================================================================
#  AUTO-GENERATED by devtools/schema/uammd_schema.py -- DO NOT EDIT.
#  Source of truth: the /*@uammd-schema*/ blocks in structured/.
# ============================================================================
'''

W = 84


def _units(spec):
    return f" [{spec['units']}]" if spec.get("units") else ""


def _clean(c):
    return {k: v for k, v in c.items() if not k.startswith("_")}


def enum_name(field):
    return field[0].upper() + field[1:]


def _hint(cls_name, name, spec):
    if "choices" in spec:
        return f"{cls_name}.{enum_name(name)}"
    return PY_SCALAR[spec["type"]]


def _field_doc(cls_name, name, spec, extra):
    txt = f"{name}: {spec['doc']}{_units(spec)}."
    if "choices" in spec:
        txt += f" One of {cls_name}.{enum_name(name)}.*"
    if extra:
        txt += " " + extra
    if "default" in spec:
        txt += f" Default: {spec['default']!r}."
    elif spec.get("optional"):
        txt += " Optional."
    return textwrap.wrap(txt, W, initial_indent="    ", subsequent_indent="        ",
                         break_long_words=False)


def gen_class(c, plugin=None):
    cls, sub = c["type"]
    name = py_name(sub)
    kind = c["kind"]
    params, data, parts = c["parameters"], c["data"], c["particles"]

    sig, pdict, ddict, args_doc = [], [], [], []
    req_p = [(k, s) for k, s in params.items() if not is_optional(s)]
    opt_p = [(k, s) for k, s in params.items() if is_optional(s)]

    if kind == "bond":
        sig.append("ids: Sequence[Sequence[int]]")
        args_doc += textwrap.wrap(f"ids: One entry per bond, each with {len(parts)} particle "
                                  f"ids ({', '.join(parts)}).", W, initial_indent="    ",
                                  subsequent_indent="        ")
    for k, s in req_p:
        sig.append(f"{k}: {_hint(name, k, s)}")
        pdict.append(f"{k!r}: {k}")
        args_doc += _field_doc(name, k, s, "Common to all entries." if kind == "bond" else "")
    if kind in ("bond", "singleRow"):
        for k, s in data.items():
            t = _hint(name, k, s)
            sig.append(f"{k}: Union[{t}, Sequence[{t}]]" if kind == "bond" else f"{k}: {t}")
            ddict.append(f"{k!r}: {k}")
            extra = ("Per entry: a scalar is broadcast to all entries, or give one value "
                     "per entry.") if kind == "bond" else ""
            args_doc += _field_doc(name, k, s, extra)
    for k, s in opt_p:
        t = _hint(name, k, s)
        if "default" in s:
            sig.append(f"{k}: {t} = {s['default']!r}")
        else:
            sig.append(f"{k}: Optional[{t}] = None")
        pdict.append(f"{k!r}: {k}")
        args_doc += _field_doc(name, k, s, "")

    doc = textwrap.wrap(c["description"], W)
    if c.get("latex"):
        doc += ["", f"    {c['latex']}"]
    doc += ["", f"UAMMD type: [\"{cls}\", \"{sub}\"]   (section: {c['section']})"]
    if c["requires"]:
        doc.append(f"Requires particle data: {', '.join(c['requires'])}")
    if kind == "rows":
        doc += ["", f"Add rows with .add(...); each call returns a reference usable",
                f"wherever a {c['key']} is expected."]
    if args_doc:
        doc += ["", "Args:"] + args_doc
    docstr = "\n".join(("    " + l) if l else "" for l in doc)

    spec = {k: c[k] for k in ("type", "section", "kind", "particles", "key",
                              "parameters", "data", "requires")}
    if plugin:
        spec["plugin"] = plugin
    spec = pprint.pformat(spec, sort_dicts=False, width=88)
    spec = textwrap.indent(spec, " " * 12).lstrip()

    enums = ""
    for k, s in list(params.items()) + list(data.items()):
        if "choices" in s:
            members = "\n".join(f"        {py_name(ch)} = {ch!r}" for ch in s["choices"])
            enums += (f"\n    class {enum_name(k)}(str, enum.Enum):\n"
                      f"        \"\"\"Valid values of ``{k}``.\"\"\"\n{members}\n")

    init_args = []
    if kind == "bond":
        init_args.append("ids=ids")
    init_args.append(f"parameters={{{', '.join(pdict)}}}")
    if kind in ("bond", "singleRow"):
        init_args.append(f"data={{{', '.join(ddict)}}}")

    sig_txt = ("*,\n" + " " * 17 + (",\n" + " " * 17).join(sig)) if sig else ""
    body = f'''

class {name}({BASE_CLASS[kind]}):
    r"""
{docstr}
    """
{enums}
    _spec = {spec}

    def __init__(self{", " if sig_txt else ""}{sig_txt}) -> None:
        super().__init__({", ".join(init_args)})
'''
    if kind == "rows":
        row_sig = []
        for k, s in data.items():
            row_sig.append(f"{k}: {_hint(name, k, s)}" if not is_optional(s) else
                           f"{k}: Optional[{_hint(name, k, s)}] = None")
        row_doc = "\n".join("        " + l for d in
                            [_field_doc(name, k, s, "") for k, s in data.items()] for l in d)
        body += f'''
    def add(self, *,
            {(",\n" + " " * 12).join(row_sig)}) -> RowRef:
        """Add a row and return a reference to it.

        Args:
{row_doc}
        """
        return self._add_row({{{", ".join(f"{k!r}: {k}" for k in data)}}})
'''
    return body


def generate_modules(components, out_dir, header=HEADER, component_module=".._component",
                     plugin=None):
    """Typed modules, one package per section, as {path: content}."""
    files = {}
    by_pkg = {}
    for c in components:
        pkg = SECTION_PACKAGE[c["section"]]
        by_pkg.setdefault(pkg, {}).setdefault(c["type"][0], []).append(c)

    for pkg, modules in sorted(by_pkg.items()):
        pkg_dir = out_dir / pkg
        for mod, comps in sorted(modules.items()):
            names = [py_name(c["type"][1]) for c in comps]
            body = header + f'"""{mod} ({pkg})."""\n\n'
            body += ("from __future__ import annotations\n\n"
                     "import enum  # noqa: F401\n"
                     "from typing import Optional, Sequence, Tuple, Union  # noqa: F401\n\n"
                     f"from {component_module} import (BondComponent, ParametersComponent,  # noqa: F401\n"
                     f"{' ' * (len(component_module) + 14)}RowRef, RowsComponent, SingleRowComponent)\n\n"
                     f"__all__ = {names!r}\n")
            for c in comps:
                body += gen_class(c, plugin)
            files[pkg_dir / f"{py_name(mod)}.py"] = body

        mods = sorted(py_name(m) for m in modules)
        init = header + f'"""Typed constructors for UAMMD-structured {pkg}."""\n\n'
        init += "".join(f"from . import {m}\n" for m in mods)
        init += f"\n__all__ = {mods!r}\n"
        files[pkg_dir / "__init__.py"] = init
    return files, sorted(by_pkg)


def generate(components, bases):
    files, _ = generate_modules(components, PY_PKG)
    schema = {"generatedBy": "devtools/schema/uammd_schema.py",
              "state": load_state_fields(),
              "bases": {name: _clean(b) for name, b in sorted(bases.items())},
              "components": [_clean(c) for c in components]}
    files[SCHEMA_OUT] = json.dumps(schema, indent=2) + "\n"
    return files


# ---------------------------------------------------------------------------
# Plugins
# ---------------------------------------------------------------------------

PLUGIN_HEADER = '''\
# ============================================================================
#  AUTO-GENERATED by devtools/schema/uammd_schema.py (plugin mode) -- DO NOT EDIT.
#  Source of truth: the /*@uammd-schema*/ blocks in the plugin sources.
# ============================================================================
'''


def core_schema():
    return json.loads(SCHEMA_OUT.read_text())


def load_plugin(src_dirs):
    """Resolve the plugin's schema blocks against its own bases plus the core ones."""
    core = core_schema()
    schemas, bases, errors = extract_blocks(src_dirs)
    for name, b in core.get("bases", {}).items():
        if name in bases:
            errors.append(f"{bases[name]['_loc']}: base '{name}' already defined by the core")
            continue
        bases[name] = dict(b, _loc=f"core base '{name}'", _file=None)
    components, e2 = resolve(schemas, bases)
    errors += e2
    core_types = {tuple(c["type"]) for c in core["components"]}
    for c in components:
        if tuple(c["type"]) in core_types:
            errors.append(f"{c['source']}: {c['type']} already exists in the core; "
                          "choose another name")
    return components, errors


def generate_plugin(components, out_dir, name, version, library):
    files, pkgs = generate_modules(components, out_dir, header=PLUGIN_HEADER,
                                   component_module="pyUAMMD._component", plugin=name)
    schema = {"generatedBy": "devtools/schema/uammd_schema.py plugin",
              "plugin": {"name": name, "version": version, "library": library},
              "components": [_clean(c) for c in components]}
    files[out_dir / "schema.json"] = json.dumps(schema, indent=2) + "\n"
    imports = "".join(f"from . import {p}  # noqa: E402\n" for p in pkgs)
    files[out_dir / "__init__.py"] = (
        PLUGIN_HEADER + f'"""UAMMD-structured plugin \'{name}\' {version}."""\n\n'
        "from pyUAMMD.plugins import register_package as _register\n\n"
        "plugin = _register(__name__, __file__)\n\n"
        + imports + f"\n__all__ = {['plugin'] + pkgs!r}\n")
    return files


# ---------------------------------------------------------------------------

def load_with_bases():
    schemas, bases, errors = extract_blocks()
    components, e2 = resolve(schemas, bases)
    return components, bases, errors + e2


def load():
    components, _, errors = load_with_bases()
    return components, errors


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    pl = sp.add_parser("lint")
    pl.add_argument("--strict", action="store_true", help="undocumented components are errors")
    pg = sp.add_parser("generate")
    pg.add_argument("--check", action="store_true", help="fail if generated files are out of date")
    pp = sp.add_parser("plugin")
    pp.add_argument("--name", required=True, help="plugin name (as in UAMMD_STRUCTURED_PLUGIN)")
    pp.add_argument("--version", required=True)
    pp.add_argument("--library", required=True, help="file name of the plugin .so")
    pp.add_argument("--src", required=True, nargs="+", type=Path, help="plugin source directories")
    pp.add_argument("--out", required=True, type=Path, help="Python package directory to write")
    pp.add_argument("--check", action="store_true", help="fail if generated files are out of date")
    args = ap.parse_args(argv)

    plugin_mode = args.cmd == "plugin"
    if plugin_mode:
        components, errors = load_plugin(args.src)
        bases = None
    else:
        components, bases, errors = load_with_bases()
    warnings = []
    if not errors:
        e, warnings = lint(components, strict=getattr(args, "strict", False),
                           dirs=args.src if plugin_mode else None)
        errors += e

    for w in warnings:
        print(f"warning: {w}", file=sys.stderr)
    for e in errors:
        print(f"error: {e}", file=sys.stderr)
    if errors:
        return 1

    if args.cmd == "lint":
        print(f"OK: {len(components)} documented component(s)")
        return 0

    if plugin_mode:
        files = generate_plugin(components, args.out, args.name, args.version, args.library)
    else:
        files = generate(components, bases)
    stale = [p for p, content in files.items()
             if not p.exists() or p.read_text() != content]
    if args.check:
        for p in stale:
            print(f"out of date: {rel(p)}", file=sys.stderr)
        if stale:
            print("run: python devtools/schema/uammd_schema.py generate", file=sys.stderr)
        return 1 if stale else 0
    for p, content in files.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
    print(f"Generated {len(files)} file(s) ({len(stale)} changed) for {len(components)} component(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
