"""
Runtime base classes for the typed component API (pyUAMMD.Interactors,
pyUAMMD.Integrators, pyUAMMD.SimulationSteps, pyUAMMD.Global, pyUAMMD.System).

The concrete classes are generated from the /*@uammd-schema*/ blocks in the
C++ sources by devtools/schema/uammd_schema.py. Each generated class carries a
``_spec`` dict (type, section, kind, parameters, data, ...) and these bases turn
the keyword arguments into the JSON entry UAMMD-structured expects:

    {"type": [...], "parameters": {...}, "labels": [...], "data": [[...], ...]}
"""

import copy
import enum
import numbers


def _tolist(x):
    return x.tolist() if hasattr(x, "tolist") else x


def _is_vector_type(typ):
    return typ[-1].isdigit()


def coerce(value, spec, where):
    """Convert ``value`` to the plain Python value matching a schema field spec."""
    typ = spec["type"] if isinstance(spec, dict) else spec
    choices = spec.get("choices") if isinstance(spec, dict) else None
    if isinstance(value, enum.Enum):
        value = value.value
    if isinstance(value, RowRef):
        value = value.key
    value = _tolist(value)
    try:
        if typ in ("int", "ullint"):
            if isinstance(value, bool) or not isinstance(value, numbers.Real):
                raise TypeError
            if not float(value).is_integer():
                raise TypeError
            value = int(value)
            if typ == "ullint" and value < 0:
                raise TypeError
        elif typ == "real":
            if isinstance(value, bool) or not isinstance(value, numbers.Real):
                raise TypeError
            value = float(value)
        elif typ == "bool":
            if not isinstance(value, (bool, numbers.Integral)):
                raise TypeError
            value = bool(value)
        elif typ == "string":
            if not isinstance(value, str):
                raise TypeError
        else:  # vector types: real3, int2, ...
            base, n = typ[:-1], int(typ[-1])
            if isinstance(value, (str, bytes)) or len(value) != n:
                raise TypeError
            value = [coerce(v, base, where) for v in value]
    except (TypeError, ValueError):
        raise TypeError(f"{where}: expected {typ}, got {value!r}") from None
    if choices is not None and value not in choices:
        raise ValueError(f"{where}: {value!r} is not valid, options are {choices}")
    return value


class RowRef:
    """Reference to a row of a ``rows`` component (e.g. a particle type).

    Pass it wherever that row is referenced (e.g. ``sim.addParticles(type=A)``)
    instead of typing its name.
    """

    def __init__(self, owner, key):
        self.owner = owner
        self.key = key

    def __repr__(self):
        return f"<{self.owner.name} row {self.key!r}>"

    def __eq__(self, other):
        if isinstance(other, RowRef):
            return self.key == other.key
        return NotImplemented

    def __hash__(self):
        return hash(self.key)


class Component:
    """Common behaviour: holds the JSON entry, exposes ``to_dict``."""

    _spec = None

    def __init__(self):
        self._entry = {"type": list(self._spec["type"])}

    @property
    def name(self):
        return "{}.{}".format(*self._spec["type"])

    @property
    def section(self):
        return self._spec["section"]

    def to_dict(self):
        """Plain JSON-serialisable dict, ready to put into a simulation."""
        return copy.deepcopy(self._entry)

    def __eq__(self, other):
        if isinstance(other, Component):
            return self._entry == other._entry
        if isinstance(other, dict):
            return self._entry == other
        return NotImplemented

    def __repr__(self):
        p = ", ".join(f"{k}={v!r}" for k, v in self._entry.get("parameters", {}).items())
        n = len(self._entry.get("data", []))
        return f"<{self.name}({p}) entries={n}>"


class ParametersComponent(Component):
    """Component configured only through ``parameters``."""

    _keep_empty_parameters = False

    def __init__(self, *, parameters):
        super().__init__()
        params = {}
        for name, value in parameters.items():
            fspec = self._spec["parameters"][name]
            if value is None:
                if fspec.get("optional") or "default" in fspec:
                    continue
                raise TypeError(f"{self.name}: parameter '{name}' is required")
            value = coerce(value, fspec, f"{self.name}.{name}")
            if "default" in fspec and value == fspec["default"]:
                continue  # same as the C++ default: keep the JSON minimal
            params[name] = value
        if params or self._keep_empty_parameters:
            self._entry["parameters"] = params


class SingleRowComponent(ParametersComponent):
    """Component whose data is a table with exactly one row (e.g. the ensemble)."""

    def __init__(self, *, parameters, data):
        super().__init__(parameters=parameters)
        row = [coerce(v, self._spec["data"][k], f"{self.name}.{k}") for k, v in data.items()]
        self._entry["labels"] = list(data)
        self._entry["data"] = [row]


class RowsComponent(ParametersComponent):
    """Component whose data is a table filled row by row with ``add`` (e.g. types)."""

    def __init__(self, *, parameters):
        super().__init__(parameters=parameters)
        self._entry["labels"] = list(self._spec["data"])
        self._entry["data"] = []
        self._refs = {}

    def _add_row(self, values):
        key_name = self._spec["key"]
        row = []
        for name, value in values.items():
            fspec = self._spec["data"][name]
            if value is None:
                raise TypeError(f"{self.name}: '{name}' is required")
            row.append(coerce(value, fspec, f"{self.name}.{name}"))
        key = row[list(values).index(key_name)]
        if key in self._refs:
            raise ValueError(f"{self.name}: {key_name} {key!r} already added")
        self._entry["data"].append(row)
        self._refs[key] = RowRef(self, key)
        return self._refs[key]

    def __iter__(self):
        return iter(self._refs.values())

    def __contains__(self, ref):
        key = ref.key if isinstance(ref, RowRef) else ref
        return key in self._refs


class BondComponent(ParametersComponent):
    """Interactor whose entries are bonds between ``len(particles)`` particles."""

    _keep_empty_parameters = True

    def __init__(self, *, ids, parameters, data):
        super().__init__(parameters=parameters)
        spec = self._spec
        nPart = len(spec["particles"])

        ids = _tolist(ids)
        if isinstance(ids, (str, bytes)) or not hasattr(ids, "__len__"):
            raise TypeError(f"{self.name}: 'ids' must be a sequence of {nPart}-tuples")
        bonds = []
        for i, b in enumerate(ids):
            b = _tolist(b)
            if isinstance(b, (str, bytes)) or not hasattr(b, "__len__") or len(b) != nPart:
                raise ValueError(f"{self.name}: ids[{i}] = {b!r} must contain {nPart} particle ids")
            bonds.append([coerce(x, "int", f"{self.name}.ids[{i}]") for x in b])
        n = len(bonds)

        # Per-entry columns: a scalar is broadcast, a sequence gives one value per entry.
        columns = {}
        for name, value in data.items():
            fspec = spec["data"][name]
            value = _tolist(value)
            is_seq = isinstance(value, (list, tuple))
            if _is_vector_type(fspec["type"]):
                is_seq = is_seq and len(value) > 0 and isinstance(_tolist(value[0]), (list, tuple))
            if is_seq and len(value) != n:
                raise ValueError(f"{self.name}: per-entry arguments have different lengths: "
                                 f"ids has {n} entries but {name} has {len(value)}")
            vals = value if is_seq else [value] * n
            columns[name] = [coerce(v, fspec, f"{self.name}.{name}[{i}]")
                             for i, v in enumerate(vals)]

        self._entry["labels"] = list(spec["particles"]) + list(spec["data"])
        self._entry["data"] = [bonds[i] + [columns[k][i] for k in spec["data"]]
                               for i in range(n)]
