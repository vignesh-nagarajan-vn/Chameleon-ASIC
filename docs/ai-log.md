# AI usage log

Chameleon is built with Claude Code. The owner makes the design decisions; Claude Code writes RTL, tools, tests and documents. This log records how AI was used, spec disputes between the RTL agent and the verification agent (differentiator D6), and provisional decisions taken while the owner was away. It feeds the "How it was built" section of the write-up.

## Sessions

| Date | Agent role | Work | Notes |
|---|---|---|---|
| 2026-12-04 | Planner | Competition analysis, `docs/PLAN.md`, `CLAUDE.md`, README | Owner reviewed and set priorities |
| 2026-12-14 | Planner and RTL (day 1, started a day early) | User-space toolchain script, Tiny Tapeout template merge, ISA v1 and architecture v1 drafts, Hardcaml UART transmitter for gate G1, cocotb tests | Owner away. Provisional decisions D-15, D-16 logged in PLAN section 14 |

## Spec disputes (RTL agent against verification agent)

None yet. Each entry will record: the spec text, what each side built, which side was wrong, and the spec fix.

| # | Date | Spec section | Disagreement | Resolution |
|---|---|---|---|---|

## Notes on independence

- The gate G1 UART transmitter and its tests were written by the same session. That is acceptable for G1, whose purpose is proving the flow, not the design. From day 2, the verification agent works only from `docs/isa.md` and `docs/architecture.md`.
