# Truth-table driven development

Independent expected outcomes are encoded in `tests/test_truth_tables.py`, then compared against every concrete row emitted by the analyzer. The tables below describe the implemented model, not field validation or IEC compliance.

## 1. Two independent source domains, one bus

S1, S2 = conducting state of respective ideal contactor. 1 = closed; 0 = open; ? = unknown. All state completions are checked. Expected conflict = S1 AND S2. Source-to-bus connection = corresponding switch state. Even a de-energized source is not assumed to be safe to backfeed; state concerns contacts, not source voltage.

| S1 | S2 | Bus from S1 | Bus from S2 | Conflict |
|---|---|---|---|---|
| 0 | 0 | 0 | 0 | NONE |
| 0 | 1 | 0 | 1 | NONE |
| 1 | 0 | 1 | 0 | NONE |
| 1 | 1 | 1 | 1 | DEFINITE |
| ? | 0 | ? | 0 | NONE |
| 0 | ? | 0 | ? | NONE |
| ? | 1 | ? | 1 | POSSIBLE |
| 1 | ? | 1 | ? | POSSIBLE |
| ? | ? | ? | ? | POSSIBLE |

A named safe case cannot mask a dangerous unlisted state. Default `__all__` tests every combination separately.

## 2. Three independent sources, one synthetic bus

The example is an abstract verification fixture, not a claim that the drawing has this topology. Conflict = count(closed) ≥ 2. Number of conflicting source pairs = n(n−1)/2.

| S1 | S2 | S3 | Connected sources | Conflicting pairs |
|---|---|---|---|---|
| 0 | 0 | 0 | 0 | 0 |
| 0 | 0 | 1 | 1 | 0 |
| 0 | 1 | 0 | 1 | 0 |
| 0 | 1 | 1 | 2 | 1 |
| 1 | 0 | 0 | 1 | 0 |
| 1 | 0 | 1 | 2 | 1 |
| 1 | 1 | 0 | 2 | 1 |
| 1 | 1 | 1 | 3 | 3 |

All 27 ternary input combinations (0/1/?) tested with independent Boolean-completion oracle; not just the 8 pure Boolean rows.

## 3. Role compatibility (36 ordered combinations)

✓: no role conflict from this pair alone. ×: conflict for an ideal conductive connection. `ANY` inherits constraints of the entire connected component; it cannot shield conflicting known roles. N–PE bond exception handled in section 4. Distinct L source domains are checked separately; no inference of phase identity or voltage equivalence from `L` alone.

| | L | N | PE | DC_POS | DC_NEG | ANY |
|---|---|---|---|---|---|---|
| L | ✓ | × | × | × | × | ✓ |
| N | × | ✓ | × | × | × | ✓ |
| PE | × | × | ✓ | × | × | ✓ |
| DC_POS | × | × | × | ✓ | × | ✓ |
| DC_NEG | × | × | × | × | ✓ | ✓ |
| ANY | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |

The 36 tests put a dry-contact `ANY` path between the roles, to catch transitive conflicts rather than just adjacent endpoint mismatch.

## 4. Explicit N–PE bond and bypass

| Declared bond | Unauthorized conductive bypass | Result |
|---|---|---|
| 0 | 0 | NONE |
| 0 | 1 | DEFINITE |
| 1 | 0 | NONE under the declared policy |
| 1 | 1 | DEFINITE |

Removing the explicit bond edges before role-conflict analysis prevents the legitimate declaration from hiding an alternate unintended N–PE connection. The full graph still contains the bond. No assertion is made about permissible bond location or count.

## 5. SPDT: common state correlation

| K.on | 11–12 (NC) | 11–14 (NO) | 12–14 via common pin |
|---|---|---|---|
| 0 | 1 | 0 | 0 |
| 1 | 0 | 1 | 0 |
| ? | ? | ? | 0 in both realizations |

A naïve "may graph" containing both uncertain edges at once incorrectly creates a path between throws. Exact enumeration retains correlation. The model covers ideal steady states; overlap, bounce or welded contacts require explicit additional variables.

## 6. Structural edge cases and decisions

| Edge case | Decision / test |
|---|---|
| Equal wire label, disconnected endpoints | Do not merge; topology by endpoint |
| Parallel wires between same endpoints | MultiGraph preserves both IDs |
| Different markings through terminals | One computed component; all physical labels kept |
| N–PE via ANY/relay | Role conflict through transitive path |
| PE through controlled link | Conservative structural `PE_SWITCH` even in open state |
| Unknown candidate wire | Not physical; both absent/present evaluated |
| Unknown destination or sheet | Explicit incomplete scope; model PASS cannot certify actual isolation |
| Different conflicts in every possible state | Aggregate DEFINITE even if individual conflict witnesses vary |
| One known safe case, others unlisted | Default global enumeration detects conflict |
| Excessive unknown count | STATE_LIMIT, not PASS |
| Duplicate object/edge/pin/state IDs | Compile error |
| Duplicate label | Allowed, no merge |
| Reversed duplicate internal link | Compile error |
| Bridge on ordinary contact | Compile error |
| Unknown endpoint/type/guard | Compile error |
| Cable core maps to path | Compile error; core must map to single segment |
| Wire reused in two cores | Compile error |
| Unused but wired pin | Compile error |
| Unused pin internally connected | Allowed; unused concerns external wiring |
| Missing pin wiring without unused/mock | Incomplete |
| State assignments duplicated | Compile error |
| Missing catalog article marked ? | Incomplete |
| Leading digit / plus in ID | Accepted |
| Missing semicolon / unsupported version | Diagnostic |

## Future decision tables

- Multiple voltage domains and DC returns; voltage class and polarity checks.
- PE continuity to declared reference, multiple N–PE bonds and earthing-system policy.
- Coil logic, mechanical interlocks, asynchronous transitions, stuck contacts, auxiliary/main mismatch.
- Multi-pole switching, multi-phase domain semantics, PEN, differential protection.
- Terminal capacity, core count, cable shield, cable/terminal sides, actual IEC tags.
- Hierarchical modules, cross-file port resolution, automatic schematic placement and bidirectional ECAD import.

Do not extend syntax until the corresponding truth table and executable test exist.
