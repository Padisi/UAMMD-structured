"""Two particles joined by a harmonic spring, built with the classic pyUAMMD API.

Same simulation as spring_typed.py, but filling the simulation dictionary by
hand: every JSON key, type name, label and column order is written explicitly.
"""

import pyUAMMD

L, dt, nSteps = 10.0, 0.001, 10000
K, r0, r_init = 1.0, 1.0, 1.5   # stretched spring -> oscillates

sim = pyUAMMD.simulation()

sim["system"] = {
    "Information": {"type": ["Simulation", "Information"],
                    "parameters": {"name": "TwoParticleSpring"}}
}

# Global
sim["global"] = {
    "units": {"type": ["Units", "None"]},
    "types": {"type": ["Types", "Basic"],
              "labels": ["name", "mass", "radius", "charge"],
              "data": [["A", 1.0, 0.5, 0.0]]},
    # temperature=0 -> zero initial velocities (VelocityVerlet draws them from kBT)
    "ensemble": {"type": ["Ensemble", "NVT"],
                 "labels": ["box", "temperature"],
                 "data": [[[L, L, L], 0.0]]},
}

# Integration
sim["integrator"] = {
    "VelocityVerlet": {"type": ["Verlet", "VelocityVerlet"],
                       "parameters": {"timeStep": dt}},
    "schedule": {"type": ["Schedule", "Integrator"],
                 "labels": ["order", "integrator", "steps"],
                 "data": [[1, "VelocityVerlet", nSteps]]},
}

# Particles and interactions
sim["state"] = {
    "labels": ["id", "position"],
    "data": [[0, [-r_init/2, 0.0, 0.0]],
             [1, [ r_init/2, 0.0, 0.0]]]
}

sim["topology"] = {
    "structure": {"labels": ["id", "type"],
                  "data": [[0, "A"],
                           [1, "A"]]},
    "forceField": {
        "HarmonicCommon_K_r0": {"type": ["Bond2", "HarmonicCommon_K_r0"],
                                "parameters": {"K": K, "r0": r0},
                                "labels": ["id_i", "id_j"],
                                "data": [[0, 1]]}
    }
}

# Simulation steps
sim["simulationStep"] = {
    "InfoStep": {"type": ["UtilsStep", "InfoStep"],
                 "parameters": {"intervalStep": 1000}},
    "WriteStep": {"type": ["WriteStep", "WriteStep"],
                  "parameters": {"intervalStep": 100,
                                 "outputFilePath": "output",
                                 "outputFormat": "sp"}},
}

if __name__ == "__main__":
    sim.run()
