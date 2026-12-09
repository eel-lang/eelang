---
id: eel-debug-variables
type: module-design
title: Eel — debugger variables and evaluate
status: draft
parent: eel-architecture
---

# Eel — debugger variables and evaluate

How the Debug Cell Variables panel and `evaluate` should look and behave. The bridge
(`eel/debug.py`) forwards edb's `scopes`/`variables`/`evaluate` answers; edb is an Erlang
debugger and reports BEAM facts. This spec is the target: translate those facts back into
eel. Status: **not implemented** — the plan for the follow-up (REVIEW-DEBUGGING.md §4.5).

## Current behaviour (the problem)

- Names are the compiler's, not the source's: `X`, `Y` in the first session, then versioned
  `X@1`, `X@2`, `Y@3`, … Versions accumulate from session to session and never point back
  to `x`/`y`.
- Values are raw Erlang terms without a `type` field: `'20'`, `'<<"eel">>'`,
  `'#{<<"a">> => 1}'`, `'{1,2}'`, `'[1,2,3]'`. Collections expand by index — a binary shows
  char codes (`0=101; 1=101; 2=108`).
- Scopes: `Locals` (the cell's variables) and `Process` (`self()`, `Messages in queue`,
  `Process dictionary`, `Memory usage`) — Erlang process internals leak into the panel.
- `evaluate` understands Erlang only, and only with compiler names: `X + 1` → `21`,
  `length(Xs)` → `3`; eel syntax fails (`x` is the atom `x`, `x + 1` → `badarith`,
  `len(xs)` → `function len/1 undefined`), and the displayed name `Y@1` is unbound in
  evaluate (`@` needs quoting).
- `setVariable` — edb answers "Method not found".

## Target

1. The panel shows source-level names (`x`, `y`), never `X@2`.
2. Values are in eel display form with a `type`; collections expand as eel values (binaries
   as strings, lists/maps/tuples as such).
3. The `Process` scope is hidden or de-emphasised.
4. `evaluate` accepts eel expressions in the cell's scope.
5. `threads` names the cell process meaningfully, not `<0.102.0>`.
6. `setVariable` stays unsupported, but fails with a clear message.

## Design

### Name translation (cheap — do first)

`Session` already tracks the source-name → version map (`session.scope.vars`). Build the
reverse map (`X@2` → `x`) at stop time and rewrite names in the `variables` answer. Versions
that do not map to a current source name are dropped from the panel.

### Value rendering (cheap)

Render each Erlang term into eel display: binary → `"eel"`, list → `[1, 2, 3]`, map →
`{"a": 1}`, tuple → `(1, 2)`, plus a `type` field (`int`, `str`, `list`, …). Terms with no
eel form (pids, funs) are shown as strings with `type: erlang`.

### Scopes

Answer `Locals` only. Keep the `Process` data reachable for node-level debugging but move it
last and mark it as the Erlang process scope.

### evaluate (the hard part)

edb compiles and runs an **Erlang** expression in the frame; there is no eel evaluator in
the node. Options, in order of preference:

1. **Name rewrite only** (cheap): rewrite known source names to their compiler names
   (`x` → `X@2`) and a few eel literals; the rest stays Erlang. Good for "hover a variable",
   not full eel expressions.
2. **Compile a fragment** (expensive): run the expression through the eel compiler to Erlang
   forms and evaluate those — a real eel evaluator, needs the compiler in the kernel. Out of
   scope for now.
3. **Document Erlang-only** (zero cost): honest, poor UX.

Decision: start with (1), document (3) as the current bound; (2) only if hover/watch proves
unusable.

### setVariable / threads

- `setVariable`: edb has no such request — answer a clear "not supported" (the bridge already
  passes edb's error through; make the message explicit).
- `threads`: the cell process is `eel_cell_<N>:run/…`; name it `eel cell <N>`. The bridge
  already locates the cell thread (§3.4) — reuse that to name it.

## edb boundary

edb owns the wire facts: BEAM names, Erlang terms, Erlang evaluation. The bridge translates
what it can map (names, values, scopes) and must not pretend to support what edb cannot
(conditional/logpoint breakpoints, `setVariable`, eel `evaluate`). Anything beyond that is an
edb change, not an eel one.
