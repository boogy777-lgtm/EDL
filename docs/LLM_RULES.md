# EDL/0.1 — LLM contract

> OpenECraft backend contract: [OPEN_ECRAFT.md](OPEN_ECRAFT.md). EDL describes intent; never invent native symbol keys, pin designations, parts or object IDs. Resolve against native data or use MOCK. Do not model electrical physics or runtime behavior in EDL. Existing idealized connectivity declarations are test-oracle input only. Native writes must use CLI/MCP, with readback verification. Offline preview is not a project generator or safety verdict.

## Objective
Input: source drawing / connection table + validated type catalog. Output: syntactically valid `.edl` source, no invented topology. Authority: source facts > validated catalog > explicit uncertainty. Do not copy graphical crossings as conductive junctions without evidence. Do not equate markings with connectivity.

## Decision table

| Condition | Emit | Invariant |
|---|---|---|
| Catalog type known | `device QF1:Breaker;` | Every pin resolves to catalog |
| Multiple identical devices | `device QS1,QS2,QS3:Switch;` | Independent instance states |
| Device/part attribute unreadable | `{article=?;}` | No guessed value |
| Unknown catalog/model | `mock TYPE1:"catalog missing";` + provisional type only for visible endpoints | Provisional model must stay incomplete |
| Confirmed two endpoints | `wire W1:A.1--B.2;` | Unique ID; no hidden connection |
| Branch explicitly confirmed | `junction J:L; wire W1:A.1--J--B.2; wire W2:J--C.3;` | Real connection, not geometric crossing |
| Label repeats | `{label="1L2";}` | Distinct wire IDs; no auto merge |
| Terminal sides distinct | `link 1a--1b;` in type | Preserve internal traversal |
| Confirmed jumper | `bridge B1:XT1.1b--XT1.2b;` | Both endpoints `bridgeable` |
| Confirmed N–PE bond | `bond B1:N--PE;` | Both roles typed; no claim of normative permission |
| Cable identified | `cable C1{core 1:W1;}` | Each core -> one wire; no reuse |
| Inter-sheet interface | `port S6_L:L{sheet="6";}` | Explicit port reference; no merge by label |
| Source electrical domain known | `source IN.L as UPS_L;` | Same domain only if identity verified |
| Known unused external pin | `unused QF1.14;` | No external wires; internal link retained |
| Unreadable connection, two candidates endpoints known | `mock M1:A.1--B.2 "unclear junction";` | Candidate, not wire; both states analyzed |
| Unreadable connection, one endpoint known | `mock M2:A.1 "destination unknown";` | Not connected and not proven disconnected |
| Missing unlocalized scope | `mock M3:"sheet 6 absent";` | No release-grade claim |
| Dry contact NO | `state on; link 11--14 when on;` in type | No implicit coil calculation |
| Dry contact NC | `link 11--12 when !on;` in same type | Same state variable as NO if same mechanism |
| State unknown | `set K1.on=?;` or omit | Enumerate 0 and 1 |
| Test expected isolation | `expect disconnected A--B;` inside case | Requirement, not assumed fact |
| Test expected connection | `expect connected A--B;` inside case | Graph result, not voltage/current |

## Generation pipeline

1. Inventory source devices and interfaces; resolve type, pin map, source domain and role; record MOCKs.
2. Declare `edl "0.1";`, `type` (only missing catalog abstractions), `device`, `port`, `junction`.
3. Trace physical connections by endpoint; preserve wire IDs, labels, bridges and cables. Treat line crossings, cross-sheet references, missing PE/N and undocumented internal paths as unresolved unless source evidence establishes them.
4. Account for each pin: wired / unused / mock. Add missing scope mocks; never hide a gap using `unused`.
5. Create truth-table scenarios (all closed/open, mixed, unknown, independent-source conflict, correlated NO/NC); define requirements as `expect`.
6. Run `python -m edl compile ...`, then `python -m edl check ...` and `truth ...`; read `gaps`, `conflicts`, `counterexample`, `model_result`.
7. Repair proven transcription/semantic errors; never suppress conflicts by renaming source domains, pruning cases, adding fabricated bonds or assuming missing connections. Report status and unresolved data separately.

## Syntax constraints

- Identifiers: ASCII letters/digits/underscore/plus and single hyphens; numeric-leading permitted (`1KV1`, `+1U106`). Dot separates device and pin/state. Full IEC tags can be carried as strings (`tag="=MNS+CAB-QF1";`).
- Role enumeration: `L N PE DC_POS DC_NEG ANY`. No invented enum values. `ANY` is electrically unconstrained until topology propagates known roles.
- `;` terminates flat statements; `{}` metadata / type / case blocks. Metadata values quoted strings or `?`.
- No Python, arbitrary code execution, implicit nets, automatic contact behavior, voltage arithmetic, invented keywords (`net`, `monitor`, `interlock`, `module` are not in 0.1).
- `wire W:A--B--C;` creates separate W#1 and W#2. Intermediate endpoint is an actual conductive junction or accessible pin, not a component traversal shortcut. A cable core may reference only a single-segment wire declaration.
- `link` means ideal conductive connectivity, not a load. An SPDT `link` pair shares one state; separate devices have independent states.

## Release gate

`compile=0` is structural only. `check=0` without `--case` proves only the implemented rules over all Boolean completions of the declared model; it does not prove actual completeness or electrical safety. `?`, gaps, missing sheets, failed or unknown expectations, possible conflicts, state-limit overflow → unresolved. Use the exact grammar at `edl/grammar.lark` as machine authority.
