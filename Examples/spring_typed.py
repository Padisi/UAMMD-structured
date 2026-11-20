"""Two particles joined by a harmonic spring, built with the typed pyUAMMD API.

Same simulation as spring.py, but without writing any JSON key or type name
by hand: every component is a Python class with a typed signature.
"""

import pyUAMMD
from pyUAMMD.System import Simulation
from pyUAMMD.Global import Units, Types, Ensemble
from pyUAMMD.Integrators import Verlet
from pyUAMMD.Interactors import Bond2
from pyUAMMD.SimulationSteps import UtilsStep, WriteStep

L, dt, nSteps = 10.0, 0.001, 10000
K, r0, r_init = 1.0, 1.0, 1.5   # stretched spring -> oscillates

sim = pyUAMMD.simulation()

sim.add(Simulation.Information(name="TwoParticleSpring"))

# Global
sim.add(Units.None_())

types = Types.Basic()
A = types.add(name="A", mass=1.0, radius=0.5, charge=0.0)
sim.add(types)

# temperature=0 -> zero initial velocities (VelocityVerlet draws them from kBT)
sim.add(Ensemble.NVT(box=(L, L, L), temperature=0.0))

# Integration
sim.addIntegrator(Verlet.VelocityVerlet(timeStep=dt), steps=nSteps)

# Particles and interactions
p = sim.addParticles(position=[(-r_init/2, 0.0, 0.0),
                               ( r_init/2, 0.0, 0.0)],
                     type=A)

sim.add(Bond2.HarmonicCommon_K_r0(ids=[(p[0], p[1])], K=K, r0=r0))

# Simulation steps
sim.add(UtilsStep.InfoStep(intervalStep=1000))
sim.add(WriteStep.WriteStep(intervalStep=100,
                            outputFilePath="output",
                            outputFormat=WriteStep.WriteStep.OutputFormat.sp))

if __name__ == "__main__":
    sim.run()
