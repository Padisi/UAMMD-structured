# Contracts of the Computables (UAMMD-structured)

Shared working notes for Silva, Joan and their assistants. Source of the
decisions: the group meeting of 2026-12-04
(`structured_paper/paper/planning/meetings/2026-12-04/acta_reunion.tex`).

## What a contract is

A property that everything implementing a Computable (or belonging to a
component type) must satisfy, written as a **mathematical predicate** that
returns true or false: a theorem-like statement over the arrays the binary
outputs (positions, forces, energies, Hessians...), with **no code logic**.
It must stay precise enough to be translated later to a proof assistant
(e.g. Lean) or to SymPy.

- Contracts are checked by tests (pytest calling the binary), never in the C++ code.
- The predicate is **exact**: no tolerances in it. Tolerances belong to the test.
- Conditions on the Interactor type go in `applies_to`, not inside the predicate,
  whenever possible.

## Layout and inheritance

`test/contracts/Interactor/` mirrors `structured/src/Interactor/`
(`Interactor -> Bonds -> Bond2 ...`). Contracts are inherited from the general
to the particular: a component must satisfy every contract of its directory and
of all its ancestors.

- One YAML file per Computable and level: `force.yaml`, `energy.yaml`,
  `hessian.yaml`... Only create a file at a level when it has contracts there.
- Provisional rule (to be agreed): a lower level only **adds** contracts, it never
  overrides a parent's. Hence `id` must be unique in the whole tree.

## YAML schema

```yaml
contracts:
  - id: hessian.H4                 # <computable>.<letter><n>, unique and stable; never reuse an id
    description: "Symmetry (force.C8). For NonClosed forces the asymmetry is physical."
    function: "∀ i, j, H_ij = H_jiᵀ"   # the predicate
    applies_to: [Exact, ClosedNonExact]   # list of Interactor specifications
```

`applies_to` values: `All`, `Exact`, `ClosedNonExact`, `NonClosed` (force
classes defined in the meeting), `Internal` (pairs, bonds: internal forces),
`External` (external fields), `Central` (each pair or bond term depends
only on the distance between its two particles, `U_b = U_b(|r_b|)`; every
Central Interactor is Exact), `Angular` (each three-particle bond term
depends only on the angle at its vertex, `U_b = U_b(θ_b)`; every Angular
Interactor is Exact) and `Dihedral` (each four-particle bond term depends
only on its dihedral angle, `U_b = U_b(ψ_b)`; every Dihedral Interactor is
Exact). New values may be added; agree them first.

The root files (`Interactor/*.yaml`) are the translation of the contracts
proposal of 2026-12-04 and keep its numbering (C, E, H, V, S, M, L, T, P, K).
Contracts split from one row of the proposal get a suffix (`hessian.H2b`).

## Symbols

Use only these in `function`. Add new ones here, in the same commit, before using them.

| Symbol | Meaning |
|---|---|
| `N` | number of particles |
| `q`, `q_i` | state of the system / position of particle `i` (`q ∈ ℝ^{N×3}`) |
| `v_i` | velocity of particle `i` |
| `t` | time |
| `p` | parameters of the Interactor (e.g. `K`, `r0`) |
| `λ` | thermodynamic-integration coupling parameter |
| `U(q)` | potential energy of the Interactor |
| `F(q)`, `F_i(q)` | force (total / on particle `i`) |
| `τ_i(q)` | torque on particle `i` |
| `H(q)`, `H_ij(q)` | Hessian (full / 3×3 block `i,j`) |
| `B(q)` | magnetic field |
| `I`, `I_1 ⊕ I_2` | an Interactor / two Interactors combined |
| `π` | a permutation (of particle indices or of Interactor order) |
| `S` | the rest of the particle state (any property the Computable must not modify) |
| `X⁺` | value of `X` after the call (e.g. `S⁺ = S`: the call modifies nothing) |
| `X⁽¹⁾`, `X⁽²⁾` | two evaluations with identical inputs (determinism) |
| `σ`, `X\|_σ` | order in which the particles are stored in memory (a permutation of indices; it changes no id) / output `X` computed with the particles stored in order `σ`, read by id |
| `φ_i` | angular coordinates of particle `i` (infinitesimal rotation in the lab frame) |
| `U_i` | per-particle share of `U` (`Σ_i U_i = U`) |
| `U_ref` | the declared zero of `U` |
| `U_λ` | the `lambdaDerivative` output, `∂U/∂λ` |
| `L`, `e_k` | box length / unit vector along axis `k` |
| `V`, `E_kin`, `P` | volume / kinetic energy / pressure |
| `G_k`, `X⁽ᵏ⁾` | particle group `k` / contribution of the Interactor acting on `G_k` |
| `F_ij` | force on `i` due to `j` (pair term) |
| `F_{s←i}`, `F_s^ext` | force that `i` exerts on `s` (`pairwiseForce`) / external part of `F_s` |
| `W`, `𝒲` | scalar virial / virial tensor (`stress`) |
| `ε` | homogeneous strain of the box |
| `axial(𝒲)` | axial vector of the antisymmetric part of `𝒲` (`ε_abc 𝒲_bc`, Levi-Civita) |
| `wrap(q)` | positions folded into the primary box |
| `q_ref` | reference particle for many-body terms |
| `m`, `μ_i` | magnetization / magnetic moment of particle `i` |
| `s`, `s'`, `States` | internal state of a particle / destination state / set of valid states |
| `k(s → s' \| q)` | transition rate |
| `β`, `ΔU` | `1/k_B T` / energy difference between states |
| `J`, `J(G)` | an Integrator / the Integrator of group `G` |
| `c`, `c[I]` | a Computable / its output for Interactor `I` (e.g. `F[I]`) |
| `A`, `B`, `sum[A]` | sets of requested Computables (flags) / result of requesting `A` |
| `⊥` | undefined: requesting it is an error (never `0`) |
| `setup = ⊥` | the simulation aborts while being set up (validation phase) |
| `𝒪` | properties written by Interactors (`force`, `energy`, `torque`, `magneticField`...) |
| `Frozen` | properties constant during a step (changed only between steps) |
| `Dynamic` | dynamic variables evolved by an Integrator within the step |
| `Disc(F)` | declared discontinuities of `F` (cutoffs) |
| `bonds(I)`, `b` | multiset of particle tuples of a Bond Interactor / one bond (tuple) in it |
| `ℬ`, `I(ℬ)` | a bond list (multiset of tuples) / the same Interactor built with bond list `ℬ` |
| `U_b`, `r_b` | energy of bond `b` / bond vector of a two-particle bond `b = (i, j)`: `q_j - q_i` in minimum image |
| `r`, `r̂` | `\|r_b\|` / `r_b / \|r_b\|` |
| `rev(ℬ)` | `ℬ` with the particle order of every tuple reversed |
| `θ_b` | angle of a three-particle bond `b = (i, j, k)` at the vertex `j`, between `q_i - q_j` and `q_k - q_j` (minimum image) |
| `ψ_b` | signed dihedral angle of a four-particle bond `b = (i, j, k, l)`, between the planes `(i, j, k)` and `(j, k, l)` (minimum image) |
| `α` | a positive scale factor (positions and box scaled together) |
| `R`, `SO(3)` | a rotation / the group of rotations |
| `𝟙` | 3×3 identity |

Predicates on declarations and specifications: `reads(I)`, `reads(I, c)` (properties
read by `I` to compute `c`), `writes(I, c)`, `evolves(J)`, `supports(J)`,
`implements(I, c)`, `class(I)`, `declared(x)`, `timeDependent(I)`,
`temperatureDependent(I)`, `usesEnergy(J)`, `partition(I, c)`, `convention(I, c)`,
`dofs(I, c)`, `central(I)`, `reciprocal(I)`, `equilibrium(I)`, `longRange(I)`,
`frame(m)`, `selfInteraction(I)`, `evaluationPoint(J, x)`, `controlParameter(I)`,
`hasJoint(I, A)`, `id(i)`.

Operators: `∀ ∃ ∧ ∨ ¬ ⇒ ⇔ = ≠ ∈ ∉ ⊆ ∩ ∪ ∅`, `|x|` (norm), `⊎` (multiset union), `∂ ∂² ∇ ∫ lim`, `ᵀ` (transpose),
`tr` (trace), `×` (cross product), `⊗` (outer product), `·` (dot product), `Σ_i` (sum),
`∘` (composition, e.g. `F ∘ π`), `dim(x)` (physical units of `x`, e.g.
`dim(F) = energy/length`).

## Working rules

- **Ownership by file.** Each person edits only their own YAML files:
  - Silva: `hessian`, `lambdaDerivative`, `magneticField`, `transitionProbability`,
    `stress`, `virial`, `joint` (joint Computables, e.g. ForceEnergy).
  - Joan: `force`, `energy`, `torque`, `pairwiseForce`.
  - Any other Computable: agree the owner before creating its file.
  Touching someone else's file: ask first.
- **Shared branch `pytest`.** `git pull` before starting, small commits,
  `git add` only the files you changed (never `git add .`: there are untracked
  local files in the working trees).
- Commits under the human's own account. Do not add `Co-Authored-By` lines for
  assistants.
- Everything in this directory is written in English.
- Start with the bonds (`Interactor/Bonds/...`), as agreed in the meeting.
