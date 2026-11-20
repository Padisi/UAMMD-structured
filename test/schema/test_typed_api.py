"""Typed construction API: sections, enums, row references and particles."""

import json
import runpy
from pathlib import Path

import pytest

import pyUAMMD
from pyUAMMD.System import Simulation
from pyUAMMD.Global import Units, Types, Ensemble
from pyUAMMD.Integrators import Verlet
from pyUAMMD.Interactors import Bond2
from pyUAMMD.SimulationSteps import UtilsStep, WriteStep

ROOT = Path(__file__).resolve().parents[2]


def test_spring_example_matches_handwritten_json(monkeypatch):
    """The typed example produces the same JSON as the hand-written one (up to entry names)."""
    monkeypatch.setattr(pyUAMMD.simulation, "run", lambda self: None)
    new = runpy.run_path(str(ROOT / "Examples/spring_typed.py"), run_name="__main__")["sim"].sim

    expected = {
        "system": {"Information": {"type": ["Simulation", "Information"],
                                   "parameters": {"name": "TwoParticleSpring"}}},
        "global": {
            "units": {"type": ["Units", "None"]},
            "types": {"type": ["Types", "Basic"],
                      "labels": ["name", "mass", "radius", "charge"],
                      "data": [["A", 1.0, 0.5, 0.0]]},
            "ensemble": {"type": ["Ensemble", "NVT"],
                         "labels": ["box", "temperature"],
                         "data": [[[10.0, 10.0, 10.0], 0.0]]},
        },
        "integrator": {
            "VelocityVerlet": {"type": ["Verlet", "VelocityVerlet"],
                               "parameters": {"timeStep": 0.001}},
            "schedule": {"type": ["Schedule", "Integrator"],
                         "labels": ["order", "integrator", "steps"],
                         "data": [[1, "VelocityVerlet", 10000]]},
        },
        "state": {"labels": ["id", "position"],
                  "data": [[0, [-0.75, 0.0, 0.0]], [1, [0.75, 0.0, 0.0]]]},
        "topology": {
            "structure": {"labels": ["id", "type"], "data": [[0, "A"], [1, "A"]]},
            "forceField": {"HarmonicCommon_K_r0": {
                "type": ["Bond2", "HarmonicCommon_K_r0"],
                "parameters": {"K": 1.0, "r0": 1.0},
                "labels": ["id_i", "id_j"], "data": [[0, 1]]}},
        },
        "simulationStep": {
            "InfoStep": {"type": ["UtilsStep", "InfoStep"], "parameters": {"intervalStep": 1000}},
            "WriteStep": {"type": ["WriteStep", "WriteStep"],
                          "parameters": {"intervalStep": 100, "outputFilePath": "output",
                                         "outputFormat": "sp"}},
        },
    }
    assert new == expected
    json.dumps(new)


def test_enum_and_choices():
    fmt = WriteStep.WriteStep.OutputFormat
    s = WriteStep.WriteStep(intervalStep=1, outputFilePath="o", outputFormat=fmt.xyz)
    assert s.to_dict()["parameters"]["outputFormat"] == "xyz"
    with pytest.raises(ValueError, match="not valid"):
        WriteStep.WriteStep(intervalStep=1, outputFilePath="o", outputFormat="xyzz")


def test_defaults_are_not_written():
    s = WriteStep.WriteStep(intervalStep=1, outputFilePath="o",
                            outputFormat=WriteStep.WriteStep.OutputFormat.sp,
                            pbc=True, append=True, startStep=0)
    assert s.to_dict()["parameters"] == {"intervalStep": 1, "outputFilePath": "o",
                                         "outputFormat": "sp", "append": True}


def test_negative_steps_rejected():
    with pytest.raises(TypeError):
        UtilsStep.InfoStep(intervalStep=-1)


def test_types_rows_and_refs():
    t = Types.Basic()
    A = t.add(name="A", mass=1, radius=0.5, charge=0)
    B = t.add(name="B", mass=2, radius=1.0, charge=-1)
    assert A in t and A.key == "A"
    with pytest.raises(ValueError, match="already added"):
        t.add(name="A", mass=1, radius=1, charge=0)
    assert t.to_dict()["data"] == [["A", 1.0, 0.5, 0.0], ["B", 2.0, 1.0, -1.0]]

    sim = pyUAMMD.simulation()
    sim.add(t)
    ids = sim.addParticles(position=[(0, 0, 0)] * 3, type=[A, B, A], charge=[0, 1, 2])
    assert ids == [0, 1, 2]
    ids2 = sim.addParticles(position=[(1, 1, 1)], type=B, charge=3)
    assert ids2 == [3]
    assert sim["topology"]["structure"]["data"] == [[0, "A"], [1, "B"], [2, "A"], [3, "B"]]
    assert sim["state"]["labels"] == ["id", "position", "charge"]
    assert sim["state"]["data"][3] == [3, [1.0, 1.0, 1.0], 3.0]

    other = Types.Basic().add(name="C", mass=1, radius=1, charge=0)
    with pytest.raises(ValueError, match="not defined"):
        sim.addParticles(position=[(0, 0, 0)], type=other, charge=0)
    with pytest.raises(ValueError, match="same optional fields"):
        sim.addParticles(position=[(0, 0, 0)], type=A)


def test_add_particles_validation():
    sim = pyUAMMD.simulation()
    A = Types.Basic().add(name="A", mass=1, radius=1, charge=0)
    with pytest.raises(ValueError, match="expected 2"):
        sim.addParticles(position=[(0, 0, 0), (1, 0, 0)], type=[A])
    with pytest.raises(TypeError):
        sim.addParticles(position=[(0, 0)], type=A)


def test_schedule_order_and_names():
    sim = pyUAMMD.simulation()
    a = sim.addIntegrator(Verlet.VelocityVerlet(timeStep=0.1), steps=10)
    b = sim.addIntegrator(Verlet.VelocityVerlet(timeStep=0.01), steps=20)
    assert (a, b) == ("VelocityVerlet", "VelocityVerlet_2")
    integ = sim["integrator"]
    assert list(integ)[-1] == "schedule"
    assert integ["schedule"]["data"] == [[1, a, 10], [2, b, 20]]
    with pytest.raises(TypeError, match="addIntegrator"):
        sim.add(Verlet.VelocityVerlet(timeStep=0.1))


def test_global_slots_are_unique():
    sim = pyUAMMD.simulation()
    sim.add(Units.None_())
    with pytest.raises(KeyError):
        sim.add(Units.None_())
    sim.add(Ensemble.NVT(box=(1, 2, 3), temperature=1))
    assert sim["global"]["ensemble"]["data"] == [[[1.0, 2.0, 3.0], 1.0]]


def test_system_information():
    info = Simulation.Information(name="x", seed=7)
    assert info.to_dict() == {"type": ["Simulation", "Information"],
                              "parameters": {"name": "x", "seed": 7}}
    with pytest.raises(TypeError):
        Simulation.Information()
