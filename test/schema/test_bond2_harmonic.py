"""Pilot tests for the schema-driven component API (Bond2/Harmonic)."""

import copy
import importlib.util
import json
import textwrap
from pathlib import Path

import pytest

import pyUAMMD
from pyUAMMD.Interactors import Bond2

ROOT = Path(__file__).resolve().parents[2]

spec = importlib.util.spec_from_file_location("uammd_schema", ROOT / "devtools/schema/uammd_schema.py")
uammd_schema = importlib.util.module_from_spec(spec)
spec.loader.exec_module(uammd_schema)

IDS = [(0, 1), (1, 2), (2, 3)]


# --------------------------------------------------------------------------- tooling

def test_schema_lint_passes():
    assert uammd_schema.main(["lint"]) == 0


def test_generated_files_up_to_date():
    assert uammd_schema.main(["generate", "--check"]) == 0


def test_schema_json_contains_harmonic_variants():
    schema = json.loads((ROOT / "pyUAMMD/schema.json").read_text())
    types = {tuple(c["type"]) for c in schema["components"]}
    assert {("Bond2", "Harmonic"), ("Bond2", "HarmonicCommon_K"),
            ("Bond2", "HarmonicCommon_K_r0")} <= types


# --------------------------------------------------------------------------- JSON output
# Expected entries are the examples in docs/Interactor/Bonds/Bond2/Harmonic.rst

def test_harmonic_matches_documented_json():
    b = Bond2.Harmonic(ids=IDS, K=100.0, r0=1.0)
    assert b.to_dict() == {
        "type": ["Bond2", "Harmonic"],
        "parameters": {},
        "labels": ["id_i", "id_j", "K", "r0"],
        "data": [[0, 1, 100.0, 1.0], [1, 2, 100.0, 1.0], [2, 3, 100.0, 1.0]],
    }


def test_harmonic_common_K_matches_documented_json():
    b = Bond2.HarmonicCommon_K(ids=IDS, K=100.0, r0=[1.0, 1.1, 1.2])
    assert b.to_dict() == {
        "type": ["Bond2", "HarmonicCommon_K"],
        "parameters": {"K": 100.0},
        "labels": ["id_i", "id_j", "r0"],
        "data": [[0, 1, 1.0], [1, 2, 1.1], [2, 3, 1.2]],
    }


def test_harmonic_common_K_r0_matches_documented_json():
    b = Bond2.HarmonicCommon_K_r0(ids=IDS, K=100.0, r0=1.0)
    assert b.to_dict() == {
        "type": ["Bond2", "HarmonicCommon_K_r0"],
        "parameters": {"K": 100.0, "r0": 1.0},
        "labels": ["id_i", "id_j"],
        "data": [[0, 1], [1, 2], [2, 3]],
    }


def test_group_parameter_is_inherited():
    b = Bond2.HarmonicCommon_K_r0(ids=IDS, K=1, r0=1, group="chainA")
    assert b.to_dict()["parameters"] == {"K": 1.0, "r0": 1.0, "group": "chainA"}


def test_numpy_inputs_produce_plain_json():
    np = pytest.importorskip("numpy")
    b = Bond2.Harmonic(ids=np.array(IDS), K=np.float32(2), r0=np.linspace(1, 2, 3))
    d = b.to_dict()
    json.dumps(d)  # must be serialisable
    assert all(type(x) is int for row in d["data"] for x in row[:2])
    assert all(type(x) is float for row in d["data"] for x in row[2:])


def test_empty_bond_list():
    assert Bond2.HarmonicCommon_K_r0(ids=[], K=1, r0=1).to_dict()["data"] == []


# --------------------------------------------------------------------------- validation

def test_missing_required_argument():
    with pytest.raises(TypeError):
        Bond2.HarmonicCommon_K(ids=IDS, r0=1.0)


def test_unknown_argument():
    with pytest.raises(TypeError):
        Bond2.Harmonic(ids=IDS, K=1, r0=1, R0=1)


def test_wrong_number_of_particles_per_bond():
    with pytest.raises(ValueError, match="2 particle ids"):
        Bond2.Harmonic(ids=[(0, 1, 2)], K=1, r0=1)


def test_per_bond_length_mismatch():
    with pytest.raises(ValueError, match="different lengths"):
        Bond2.Harmonic(ids=IDS, K=[1, 2], r0=1)


def test_wrong_types():
    with pytest.raises(TypeError, match="expected real"):
        Bond2.HarmonicCommon_K(ids=IDS, K="100", r0=1)
    with pytest.raises(TypeError, match="expected int"):
        Bond2.Harmonic(ids=[(0, 1.5)], K=1, r0=1)


# --------------------------------------------------------------------------- simulation integration

def test_add_interactor_to_simulation(tmp_path):
    sim = pyUAMMD.simulation()
    b = Bond2.HarmonicCommon_K(ids=IDS, K=100.0, r0=1.0)
    sim.add(b, name="bonds")

    entry = sim["topology"]["forceField"]["bonds"]
    assert type(entry) is dict  # plain dict: append/merge code relies on this
    assert entry == b.to_dict()
    entry["parameters"]["K"] = 0.0  # stored copy is independent of the component
    assert b.to_dict()["parameters"]["K"] == 100.0

    copy.deepcopy(sim)
    with pytest.raises(KeyError):
        sim.add(b, name="bonds")


# --------------------------------------------------------------------------- linter detects drift

FAKE_BASES = textwrap.dedent("""\
    /*@uammd-base
    name: Interactor
    section: forceField
    parameters:
      group: {type: string, optional: true, doc: Group}
    @*/
    /*@uammd-base
    name: Bond2
    inherits: Interactor
    kind: bond
    particles: [id_i, id_j]
    @*/
    """)

FAKE_CU = textwrap.dedent("""\
    struct Fake_{
        static StorageData getStorageData(DataEntry& data){
            storage.K  = data.getParameter<real>("K");
            storage.c  = data.getParameter<int>("cutoff", 3);
        }
        template<typename T>
        static BondParameters processBondParameters(std::map<std::string,T>& m){
            param.r0 = m.at("r0");
        }
    };
    using Fake = Bond2Hessian_<Fake_>;
    /*@uammd-schema
    type: [Bond2, Fake]
    inherits: Bond2
    description: Fake.
    parameters:
      K:  {type: int, doc: Wrong type}
      eps: {type: real, doc: Not read by the code}
    data:
      r0: {type: real, doc: OK}
    @*/
    REGISTER_BOND_INTERACTOR(
        Bond2,Fake,
        uammd::structured::Interactor::BondsInteractor<uammd::structured::Potentials::Bond2::Fake>
    )
    """)


def test_lint_detects_drift(tmp_path, monkeypatch):
    (tmp_path / "bases.cuh").write_text(FAKE_BASES)
    (tmp_path / "Fake.cu").write_text(FAKE_CU)
    monkeypatch.setattr(uammd_schema, "SRC_DIRS", [tmp_path])

    components, errors = uammd_schema.load()
    assert errors == []
    errors, _ = uammd_schema.lint(components)
    text = "\n".join(errors)
    assert "reads parameter 'cutoff' but it is not documented" in text
    assert "documents parameter 'eps' but the code never reads it" in text
    assert "parameter 'K' is read as real but documented as int" in text
    assert "r0" not in text
