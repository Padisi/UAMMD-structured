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
  - id: hessian.C2                 # <computable>.C<n>, unique and stable; never reuse an id
    description: "For an exact force the Hessian is symmetric and equals the second derivative of the energy"
    function: "∀ q, H(q) = H(q)ᵀ ∧ H(q) = ∂²U/∂q²(q)"   # the predicate
    applies_to: [Exact]            # list of Interactor specifications
```

`applies_to` values: `All`, `Exact`, `ClosedNonExact`, `NonClosed` (force
classes defined in the meeting). New values may be added; agree them first.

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

Operators: `∀ ∃ ∧ ∨ ¬ ⇒ ⇔ = ≠ ∈`, `∂ ∂² ∇`, `ᵀ` (transpose), `Σ_i` (sum),
`∘` (composition, e.g. `F ∘ π`), `dim(x)` (physical units of `x`, e.g.
`dim(F) = energy/length`).

## Working rules

- **Ownership by file.** Each person edits only their own YAML files:
  - Silva: `hessian`, `lambdaDerivative`, `magneticField`, `transitionProbability`,
    `stress`, `virial`.
  - Joan: `force`, `energy`, `torque`.
  - Any other Computable: agree the owner before creating its file.
  Touching someone else's file: ask first.
- **Shared branch `pytest`.** `git pull` before starting, small commits,
  `git add` only the files you changed (never `git add .`: there are untracked
  local files in the working trees).
- Commits under the human's own account. Do not add `Co-Authored-By` lines for
  assistants.
- Everything in this directory is written in English.
- Start with the bonds (`Interactor/Bonds/...`), as agreed in the meeting.
