"""Two springs side by side: a core Bond2.Harmonic and the plugin's Bond2.Quartic.

Both start equally stretched. With K4 > 0 the quartic spring is stiffer, so it
oscillates faster. Nothing in the script is plugin specific: the plugin's
classes are used exactly like the core ones.

    python run_quartic.py            # run in-process with pyUAMMD
    python run_quartic.py --write    # only write quartic.json, then:
    UAMMDlauncher quartic.json       # the launcher loads the plugin from the JSON
"""

import sys

import pyUAMMD
from pyUAMMD.System import Simulation
from pyUAMMD.Global import Units, Types, Ensemble
from pyUAMMD.Integrators import Verlet
from pyUAMMD.Interactors import Bond2
from pyUAMMD.SimulationSteps import UtilsStep, WriteStep

from uammd_quartic.Interactors import Bond2 as QuarticBond2   # <- the plugin

L, dt, nSteps = 20.0, 0.001, 10000
K, K4, r0, r_init = 1.0, 10.0, 1.0, 1.5

sim = pyUAMMD.simulation()
sim.add(Simulation.Information(name="QuarticPlugin"))
sim.add(Units.None_())

types = Types.Basic()
A = types.add(name="A", mass=1.0, radius=0.5, charge=0.0)
sim.add(types)
sim.add(Ensemble.NVT(box=(L, L, L), temperature=0.0))

sim.addIntegrator(Verlet.VelocityVerlet(timeStep=dt), steps=nSteps)

p = sim.addParticles(position=[(-r_init/2, -2.0, 0.0), (r_init/2, -2.0, 0.0),    # harmonic pair
                               (-r_init/2,  2.0, 0.0), (r_init/2,  2.0, 0.0)],   # quartic pair
                     type=A)

sim.add(QuarticBond2.Quartic(ids=[(p[2], p[3])], K2=K, K4=K4, r0=r0))

sim.add(UtilsStep.InfoStep(intervalStep=1000))
sim.add(WriteStep.WriteStep(intervalStep=100, outputFilePath="quartic",
                            outputFormat=WriteStep.WriteStep.OutputFormat.sp))

if __name__ == "__main__":
    if "--write" in sys.argv:
        sim.write("quartic.json")
    else:
        sim.run()
