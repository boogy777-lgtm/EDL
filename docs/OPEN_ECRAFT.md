# ADR-001 — EDL is the OpenECraft language frontend

Status: accepted architecture direction, 2026-12-10. Scope: EDL repository.

## Ownership

| EDL owns | OpenECraft owns |
|---|---|
| Compact declarative input; grammar; source locations; MOCK | Project model, symbols, parts and native IDs |
| Explicit engineering intent and typed endpoint references | Device functions, terminal strips, cables and potential propagation |
| Lowering into native commands, binding and provenance | Native geometry, routing, layouts, reports and ERC |
| Systematic test cases, truth tables, readback comparison | Electrical/PLC simulation, device behavior, time, physics |

Do not add a competing solver, device-runtime library, catalog, router or project file writer. Existing Boolean topology analyzer stays a bounded, non-authoritative test oracle. It may not certify physical safety. Native macro/configuration instances are the target for reuse; do not extend the private module runtime before mapping its semantics to upstream macros. ADR 0017 upstream is proposed, not a released contract.

## Upstream contract

Pinned source revision: [57bb9c3](https://github.com/nilres/OpenECraft/tree/57bb9c303bafc174ba63d7be7f22de06f5fae842).

- [drawing.rs](https://github.com/nilres/OpenECraft/blob/57bb9c303bafc174ba63d7be7f22de06f5fae842/crates/openecraft-api/src/builtin/drawing.rs): route, explicit junction policy, symbol-ID pin references.
- [tables.rs](https://github.com/nilres/OpenECraft/blob/57bb9c303bafc174ba63d7be7f22de06f5fae842/crates/openecraft-api/src/builtin/tables.rs): list_connections, list_nets.
- [common.rs](https://github.com/nilres/OpenECraft/blob/57bb9c303bafc174ba63d7be7f22de06f5fae842/crates/openecraft-api/src/builtin/common.rs): symbol JSON and effective pin designations.
- [simulation model](https://github.com/nilres/OpenECraft/blob/57bb9c303bafc174ba63d7be7f22de06f5fae842/crates/openecraft-model/src/model/simulation.rs), [simulation commands](https://github.com/nilres/OpenECraft/blob/57bb9c303bafc174ba63d7be7f22de06f5fae842/crates/openecraft-api/src/builtin/simulation.rs): scenarios and runtime.
- [ADR 0017](https://github.com/nilres/OpenECraft/blob/57bb9c303bafc174ba63d7be7f22de06f5fae842/docs/adr/0017-macros-as-component-classes.md): planned macro classes.

## M03.1 — offline binding, preview and readback

No automatic execution or project modification. Use already placed native symbols. Capture get_page for relevant pages, list_connections for the project, list_nets with bridge_terminals=false, all at the same project revision. Assemble snapshot envelope:

```json
{
  "upstream": "57bb9c303bafc174ba63d7be7f22de06f5fae842",
  "pages": [],
  "bindings": {
    "QF1.1": {
      "page": "1", "symbol": 42, "pin": 0,
      "key": "cb1", "tag": "-QF1", "designation": "1"
    }
  },
  "connections": [],
  "bridge_terminals": false,
  "nets": {"pins": []}
}
```

This envelope is illustrative, incomplete and not a valid preview. Pages, connection rows and nets come from native responses; do not invent IDs or pins. The upstream field is a caller declaration, not binary attestation. Bindings cover exactly all declared EDL endpoints, with zero-based native pin indices. Multiple functions of one EDL device may share the same native tag; two separate devices must not share a tag. Use the symbol ID and effective designation for route calls.

```bash
python -m edl.openecraft preview circuit.edl --library catalog.edl --snapshot before.json
python -m edl.openecraft verify circuit.edl --library catalog.edl --snapshot after.json
```

Exit 0 = preview generated or declared physical wires match; 1 = mismatch; 2 = blocked. No electrical compliance claim. Preview contains planned route arguments, not executable scripts; apply only after review on a separate project copy. EDL wire attributes are retained as intent, not applied. The supported slice is direct same-page wires between explicitly bound native points. No hierarchy, cable, bond, bridge, junction conversion, symbol placement or automatic simulation yet. Existing connected pins, duplicate endpoint bindings, incomplete data, locked pages, ambiguous designations and unsupported routing are rejected. The verification checks a multiset of physical pin pairs plus unbridged net partition equality, including hidden external members. It does not validate native internal models, component properties, unused metadata, source domains or simulation cases. Native snapshot fixtures are synthetic until an actual binary round-trip passes.

## Readback truth table

P = expected pin-pair multiset matches; N = declared endpoint partition matches; X = unexpected external attachment.

| P | N | X | Result |
|---|---|---|---|
| 0 | 0 | 0 | MISMATCH |
| 0 | 0 | 1 | MISMATCH |
| 0 | 1 | 0 | MISMATCH |
| 0 | 1 | 1 | MISMATCH |
| 1 | 0 | 0 | MISMATCH |
| 1 | 0 | 1 | MISMATCH |
| 1 | 1 | 0 | MATCH_DECLARED_WIRES |
| 1 | 1 | 1 | MISMATCH |

Do not equate equal net IDs, equal conductor labels, equal device tags, or successful routing with equivalent physical wiring. All additions to the supported slice require truth/decision tables and executable regression cases.

## Milestones

| ID | Deliverable | State |
|---|---|---|
| M01/M02 | Existing grammar, semantic IR, explicit unknowns | Baseline |
| M03.1 | Native endpoint binding, offline route preview, two independent readbacks | Implemented; synthetic tests only |
| M03.2 | Live read-only adapter, catalog/pin mapping, upstream contract tests | Next |
| M04 | Place symbols/macros; execute native batches on disposable projects; preserve IDs and provenance | Pending |
| M05 | Terminals, cables, bridge modes, multi-page wiring, attributes; verify native readback | Pending |
| M06 | Generate native scenarios from truth tables with explicit reachability/coverage | Pending |
| M07 | Run native checks/simulation; report assumptions and unsupported cases | Pending |
| M08 | Reverse projection and round-trip tests | Pending |
