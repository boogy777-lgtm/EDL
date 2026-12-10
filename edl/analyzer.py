"""Enumerate Boolean completions; preserve correlation of NO/NC and shared states.

Fixed conductive edges are distinct from candidate and state-dependent edges.
No device physics, current, voltage, timing, protection coordination or certification.
"""
from collections import defaultdict
from itertools import product
import networkx as nx
from .model import IR, Kind, Role, Case
from .parser import EDLError


def physical_graph(ir: IR) -> nx.MultiGraph:
    g = nx.MultiGraph()
    g.add_nodes_from((p, {'role': n.role.value, 'kind': n.kind}) for p,n in ir.nodes.items())
    for e in ir.edges:
        if e.kind in (Kind.WIRE, Kind.BRIDGE, Kind.BOND):
            g.add_edge(e.a,e.b,key=e.id,kind=e.kind.value,**{'metadata':e.attrs})
    return g


def active_graph(ir: IR, assignment: dict[str, bool], *, omit_bonds=False) -> nx.MultiGraph:
    g = nx.MultiGraph()
    g.add_nodes_from(ir.nodes)
    for e in ir.edges:
        if omit_bonds and e.kind==Kind.BOND: continue
        if e.guard is None or assignment[e.guard[0]] == e.guard[1]:
            g.add_edge(e.a,e.b,key=e.id,kind=e.kind.value)
    return g


def component_index(g):
    groups = sorted(tuple(sorted(c)) for c in nx.connected_components(g))
    return groups,{n:i for i,c in enumerate(groups) for n in c}


def conflict_ids(ir, full_groups, no_bond_groups):
    # Detect illegal mixing even through ANY pins and internal links.
    # Authorized N--PE bonds are removed only for this check, so a bypass still fails.
    conflicts=[]
    for comp in no_bond_groups:
        by_role=defaultdict(list)
        for p in comp:
            r=ir.nodes[p].role
            if r!=Role.ANY: by_role[r.value].append(p)
        roles=sorted(by_role)
        for i,r in enumerate(roles):
            for s in roles[i+1:]:
                # Stable identity on endpoint pair; prevents different conflicts from
                # being mistaken for one guaranteed conflict across assignments.
                for a in by_role[r]:
                    for b in by_role[s]:
                        conflicts.append(('ROLE_CONFLICT',a,b,r,s))
    for comp in full_groups:
        src=[(p,ir.sources[p]) for p in comp if p in ir.sources]
        for i,(a,d) in enumerate(src):
            for b,e in src[i+1:]:
                if d!=e: conflicts.append(('SOURCE_DOMAIN_CONFLICT',a,b,d,e))
    return sorted(conflicts)


def pe_switch_conflicts(ir: IR):
    g = nx.MultiGraph()
    g.add_nodes_from(ir.nodes)
    for e in ir.edges:
        if e.guard is None and e.kind != Kind.BOND:
            g.add_edge(e.a,e.b,key=e.id)
    _,index = component_index(g)
    pe_components={index[p] for p,n in ir.nodes.items() if n.role==Role.PE}
    return sorted(('PE_SWITCH',e.a,e.b,e.guard[0],str(e.guard[1]))
                  for e in ir.edges if e.kind==Kind.INTERNAL and e.guard
                  and (index[e.a] in pe_components or index[e.b] in pe_components))


def analyze(ir: IR, case_id: str | None=None, *, max_unknown=12, include_rows=False):
    if max_unknown<0 or max_unknown>16:
        raise EDLError('STATE_LIMIT: max_unknown must be in 0..16')
    if case_id is not None:
        if case_id not in ir.cases: raise EDLError(f'UNKNOWN_CASE: {case_id}')
        cases=[ir.cases[case_id]]
    else:
        cases=[Case('__all__'),*ir.cases.values()]
    result={'schema':'edl.analysis/0.1','declared_scope_complete':ir.complete,
            'scope_note':'Results concern only declared model; incomplete scope cannot establish actual isolation or safety.',
            'mocks':[m.id for m in ir.mocks], 'gaps':ir.gaps,'cases':[],
            'state_coverage':'selected_case' if case_id is not None else 'all_boolean_completions_of_declared_guards'}
    static_conflicts=pe_switch_conflicts(ir)
    for c in cases:
        relevant={e.guard[0] for e in ir.edges if e.guard}
        known={k:v for k,v in c.states.items() if v is not None}
        unknown=sorted(relevant-known.keys())
        if len(unknown)>max_unknown:
            raise EDLError(f'STATE_LIMIT: case {c.id}: {len(unknown)} unknown guards > {max_unknown}; split cases, do not assume states')
        n=2**len(unknown); hit_counts=defaultdict(int); witnesses={}
        expectation_counts=[0]*len(c.expectations); fail_examples={}
        conflict_rows=0; rows=[]
        for bits in product((False,True),repeat=len(unknown)):
            assignment={**known,**dict(zip(unknown,bits))}
            assignment=dict(sorted(assignment.items()))
            full,index=component_index(active_graph(ir,assignment))
            stripped,_=component_index(active_graph(ir,assignment,omit_bonds=True))
            conflicts=sorted(set(conflict_ids(ir,full,stripped)+static_conflicts))
            if conflicts: conflict_rows+=1
            for key in conflicts:
                hit_counts[key]+=1; witnesses.setdefault(key,assignment)
            checks=[]
            for i,e in enumerate(c.expectations):
                passed=(index[e.a]==index[e.b])==e.connected
                expectation_counts[i]+=int(passed)
                if not passed: fail_examples.setdefault(i,assignment)
                checks.append(passed)
            if include_rows:
                rows.append({'states':assignment,'conflicts':[{'code':k[0],'endpoints':k[1:3],'values':k[3:]} for k in conflicts], 'expectations':checks,
                             'components':[{'members':list(comp),
                                            'roles':sorted({ir.nodes[p].role.value for p in comp if ir.nodes[p].role!=Role.ANY}),
                                            'source_domains':sorted({ir.sources[p] for p in comp if p in ir.sources})}
                                           for comp in full]})
        status=lambda hits: 'PASS' if hits==n else ('FAIL' if hits==0 else 'UNKNOWN')
        out={'case':c.id,'assignments':n,'unknown_guards':unknown,
             'conflict_status':'NONE' if conflict_rows==0 else ('DEFINITE' if conflict_rows==n else 'POSSIBLE'),
             'conflicts':[{'code':k[0],'endpoints':k[1:3],'values':k[3:],
                           'status':'DEFINITE' if hits==n else 'POSSIBLE','assignments':hits,
                           'witness':witnesses[k]} for k,hits in sorted(hit_counts.items())],
             'expectations':[{'predicate':'connected' if e.connected else 'disconnected','endpoints':[e.a,e.b],
                              'model_result':status(hits), 'passing_assignments':hits,
                              **({'counterexample':fail_examples[i]} if i in fail_examples else {})}
                             for i,(e,hits) in enumerate(zip(c.expectations,expectation_counts))]}
        if include_rows: out['rows']=rows
        result['cases'].append(out)
    result['model_checks_pass']=all(c['conflict_status']=='NONE' and all(e['model_result']=='PASS' for e in c['expectations']) for c in result['cases'])
    result['status']=('PASS_SELECTED_CASE' if case_id is not None else 'PASS_DECLARED_MODEL') if result['model_checks_pass'] and ir.complete else ('FAIL_MODEL_CHECKS' if not result['model_checks_pass'] else 'INCOMPLETE')
    return result
