"""Multi-pass elaboration: catalog -> instances -> physical links -> checks."""
from collections import defaultdict, Counter
from .parser import EDLError, Statement, Document
from .model import Role, Kind, PinDef, LinkDef, TypeDef, Node, Edge, Device, Mock, Case, Expectation, IR


def fail(s: Statement, code: str, detail: str):
    raise EDLError(f'{s.loc}: {code}: {detail}')


def unique(s, key, collection, code='DUPLICATE'):
    if key in collection:
        fail(s, code, key)


def role(s, name):
    try:
        return Role(name)
    except ValueError:
        fail(s, 'ROLE', f'{name}; expected '+', '.join(r.value for r in Role))


def attrs(s, data):
    out = {}
    for key, value in data:
        unique(s, key, out, 'DUPLICATE_ATTRIBUTE')
        out[key] = value
    return out


def build_type(s):
    name, *items = s.values
    t = TypeDef(name)
    for item in items:
        v = item.values
        if item.kind == 'pin_def':
            names, r, *b = v
            for pin in names:
                unique(item, pin, t.pins, 'DUPLICATE_PIN')
                t.pins[pin] = PinDef(role(item, r), bool(b))
        elif item.kind == 'state_def':
            unique(item, v[0], t.states, 'DUPLICATE_STATE')
            t.states.add(v[0])
    if not t.pins:
        fail(s, 'EMPTY_TYPE', name)
    seen = set()
    for item in items:
        if item.kind != 'link_def': continue
        a, b, *g = item.values
        if a not in t.pins or b not in t.pins:
            fail(item, 'UNKNOWN_TYPE_PIN', f'{a} -- {b}')
        if a == b:
            fail(item, 'SELF_LINK', a)
        guard = g[0] if g else None
        if guard and guard[0] not in t.states:
            fail(item, 'UNKNOWN_TYPE_STATE', guard[0])
        k = (tuple(sorted((a,b))), guard)
        unique(item, k, seen, 'DUPLICATE_INTERNAL_LINK')
        seen.add(k)
        t.links.append(LinkDef(a,b,guard))
    return t


def compile_documents(main: Document, *libraries: Document) -> IR:
    ir = IR()
    for lib in libraries:
        for s in lib.statements:
            if s.kind != 'type_def': fail(s, 'LIBRARY_DECLARATION', s.kind)
    statements = [s for d in (*libraries,main) for s in d.statements]
    groups = defaultdict(list)
    for s in statements: groups[s.kind].append(s)
    for s in groups['type_def']:
        t = build_type(s)
        unique(s,t.name,ir.types,'DUPLICATE_TYPE')
        ir.types[t.name] = t
    names = set()
    for s in groups['device_def']:
        ids, typ, *data = s.values
        if typ not in ir.types: fail(s,'UNKNOWN_TYPE',typ)
        t = ir.types[typ]
        a = attrs(s,data[0]) if data else {}
        for id in ids:
            unique(s,id,names,'DUPLICATE_OBJECT'); names.add(id)
            ir.devices[id] = Device(id,typ,a.copy())
            for pin,p in t.pins.items():
                k = f'{id}.{pin}'; ir.nodes[k] = Node(k,p.role,'pin',p.bridgeable)
            ir.states.update(f'{id}.{x}' for x in t.states)
            for i,link in enumerate(t.links,1):
                guard = (f'{id}.{link.guard[0]}',link.guard[1]) if link.guard else None
                ir.edges.append(Edge(f'@{id}#{i}',Kind.INTERNAL,f'{id}.{link.a}',f'{id}.{link.b}',guard,loc=s.loc))
    for kind in ('junction_def','port_def'):
        for s in groups[kind]:
            id,r,*a = s.values
            unique(s,id,names,'DUPLICATE_OBJECT'); names.add(id)
            ir.nodes[id] = Node(id,role(s,r),'junction' if kind=='junction_def' else 'port',attrs=attrs(s,a[0]) if a else {})
    def endpoint(s,p):
        if p not in ir.nodes: fail(s,'UNKNOWN_ENDPOINT',p)
        return ir.nodes[p]
    ids = set()
    wire_edges = defaultdict(list)
    physical_degree = Counter()
    for key,kind in [('wire_def',Kind.WIRE),('bridge_def',Kind.BRIDGE),('bond_def',Kind.BOND)]:
        for s in groups[key]:
            if kind == Kind.BOND:
                id,p,q,*data = s.values; path = (p,q)
            else:
                id,path,*data = s.values
            unique(s,id,ids,'DUPLICATE_LINK_ID'); ids.add(id)
            a = attrs(s,data[0]) if data else {}
            for i,(p,q) in enumerate(zip(path,path[1:]),1):
                n1,n2 = endpoint(s,p),endpoint(s,q)
                if p == q: fail(s,'SELF_LINK',p)
                if kind == Kind.BRIDGE and not (n1.bridgeable and n2.bridgeable):
                    fail(s,'NOT_BRIDGEABLE',f'{p} -- {q}')
                if kind == Kind.BOND and {n1.role,n2.role} != {Role.N,Role.PE}:
                    fail(s,'INVALID_BOND','requires explicit N and PE endpoints')
                eid = id if len(path)==2 else f'{id}#{i}'
                edge_attrs = dict(a)
                if kind == Kind.WIRE:
                    edge_attrs.setdefault('label',id)
                    wire_edges[id].append(eid)
                ir.edges.append(Edge(eid,kind,p,q,attrs=edge_attrs,loc=s.loc))
                physical_degree.update((p,q))
    for s in groups['source_def']:
        p,d = s.values
        n = endpoint(s,p)
        if n.role not in (Role.L,Role.DC_POS): fail(s,'SOURCE_ROLE',p)
        unique(s,p,ir.sources,'DUPLICATE_SOURCE'); ir.sources[p]=d
    for s in groups['unused_def']:
        for p in s.values:
            n = endpoint(s,p)
            if n.kind == 'junction': fail(s,'UNUSED_JUNCTION',p)
            if physical_degree[p] or p in ir.sources: fail(s,'CONNECTED_UNUSED',p)
            unique(s,p,ir.unused,'DUPLICATE_UNUSED'); ir.unused.add(p)
    mock_ids=set(); mock_nodes=set()
    for key in ('mock_def','mock_pin','mock_link'):
        for s in groups[key]:
            id,*rest,reason=s.values
            if not reason.strip(): fail(s,'EMPTY_MOCK_REASON',id)
            unique(s,id,mock_ids,'DUPLICATE_MOCK'); mock_ids.add(id)
            for p in rest:
                endpoint(s,p)
                if p in ir.unused: fail(s,'MOCK_UNUSED',p)
                mock_nodes.add(p)
            ir.mocks.append(Mock(id,reason,tuple(rest),s.loc))
            if len(rest)==2:
                p,q=rest
                if p==q: fail(s,'SELF_LINK',p)
                state=f'?{id}'; ir.states.add(state)
                ir.edges.append(Edge(f'?{id}',Kind.CANDIDATE,p,q,(state,True),loc=s.loc))
    assigned=set()
    for s in groups['cable_def']:
        id,*items=s.values
        unique(s,id,ir.cables,'DUPLICATE_CABLE'); cores={}
        for item in items:
            core,w=item.values
            unique(item,core,cores,'DUPLICATE_CORE')
            if w not in wire_edges: fail(item,'UNKNOWN_WIRE',w)
            if len(wire_edges[w])!=1: fail(item,'CORE_REQUIRES_SINGLE_WIRE',w)
            unique(item,w,assigned,'WIRE_ALREADY_IN_CABLE'); assigned.add(w)
            cores[core]=w
        ir.cables[id]=cores
    for s in groups['case_def']:
        id,*items=s.values
        if id=='__all__': fail(s,'RESERVED_CASE',id)
        unique(s,id,ir.cases,'DUPLICATE_CASE'); c=Case(id)
        for item in items:
            if item.kind=='set_state':
                st,val=item.values
                if st not in ir.states or st.startswith('?'): fail(item,'UNKNOWN_STATE',st)
                unique(item,st,c.states,'DUPLICATE_ASSIGNMENT'); c.states[st]=val
            else:
                connected,a,b=item.values; endpoint(item,a);endpoint(item,b)
                c.expectations.append(Expectation(connected,a,b))
        ir.cases[id]=c
    if not ir.nodes:
        raise EDLError('EMPTY_PROJECT: no instantiated devices, ports or junctions')
    for p,n in sorted(ir.nodes.items()):
        if p in ir.unused or p in mock_nodes: continue
        if physical_degree[p] == 0:
            ir.gaps.append({'code':'UNWIRED_ENDPOINT','endpoint':p})
        elif n.kind=='junction' and physical_degree[p]<2:
            ir.gaps.append({'code':'DANGLING_JUNCTION','endpoint':p})
    for owner,a in [(d.id,d.attrs) for d in ir.devices.values()] + [(n.id,n.attrs) for n in ir.nodes.values()] + [(e.id,e.attrs) for e in ir.edges]:
        for k,v in a.items():
            if v is None: ir.gaps.append({'code':'UNKNOWN_ATTRIBUTE','owner':owner,'attribute':k})
    ir.gaps.sort(key=lambda g:(g['code'],g.get('endpoint',g.get('owner','')),g.get('attribute','')))
    return ir
