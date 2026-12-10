from itertools import product
import pytest
from edl.parser import parse, EDLError
from edl.compiler import compile_documents
from edl.analyzer import analyze, physical_graph
from edl.model import Kind,Role


HEADER='edl "0.1";\n'
SW='type Switch { pin a,b:L; state on; link a--b when on; }\n'
ATS=SW+'''port A:L; port B:L; port BUS:L;
source A as DOMAIN_A; source B as DOMAIN_B;
device K1,K2:Switch;
wire W1:A--K1.a; wire W2:B--K2.a;
wire W3:K1.b--BUS; wire W4:K2.b--BUS;
'''


def build(body): return compile_documents(parse(HEADER+body))
def case(body, name=None): return analyze(build(body), name, include_rows=True)['cases'][0]


def possibilities(v): return [False,True] if v=='?' else [v=='1']


# Independent expected truth tables: ternary input -> every Boolean completion.
@pytest.mark.parametrize('a,b', list(product('01?',repeat=2)))
def test_ats_truth_table(a,b):
    ir=build(ATS+f'''case test {{ set K1.on={a}; set K2.on={b};
        expect connected A--BUS; expect disconnected A--B; }}''')
    r=analyze(ir,'test',include_rows=True)['cases'][0]
    expected={(x,y):(x,x and y) for x,y in product(possibilities(a),possibilities(b))}
    assert r['assignments']==len(expected)
    for row in r['rows']:
        key=(row['states']['K1.on'],row['states']['K2.on'])
        fed,short=expected[key]
        assert row['expectations']==[fed,not short]
        assert bool(row['conflicts'])==short
    h=sum(short for _,short in expected.values()); n=len(expected)
    assert r['conflict_status']==('NONE' if h==0 else 'DEFINITE' if h==n else 'POSSIBLE')


# Exhaustive conductor-role compatibility matrix, including ANY via an internal link.
ROLES=[r.value for r in Role]
@pytest.mark.parametrize('a,b', list(product(ROLES,repeat=2)))
def test_role_matrix(a,b):
    r=case(f'''type Dry {{pin a,b:ANY;link a--b;}}
       device D:Dry; port X:{a};port Y:{b};
       wire W1:X--D.a;wire W2:D.b--Y;''')
    expected=(a!=b and 'ANY' not in (a,b))
    assert bool(r['conflicts'])==expected
    assert r['conflict_status']==('DEFINITE' if expected else 'NONE')


@pytest.mark.parametrize('bond,bypass,expected',[(False,False,False),(False,True,True),(True,False,False),(True,True,True)])
def test_bond_bypass_matrix(bond,bypass,expected):
    body='port N:N;port E:PE;'
    if bond: body+='bond B:N--E;'
    if bypass: body+='wire W:N--E;'
    if not (bond or bypass): body+='unused N,E;'
    assert bool(case(body)['conflicts'])==expected


@pytest.mark.parametrize('state,expected', [('0','PASS'),('1','PASS'),('?','PASS')])
def test_spdt_correlated_nc_no(state,expected):
    body=f'''type SPDT {{pin 11,12,14:ANY;state on;link 11--12 when !on;link 11--14 when on;}}
    device K:SPDT; port A:ANY;port B:ANY;port C:ANY;
    wire W1:A--K.12;wire W2:B--K.14;wire W3:C--K.11;
    case test {{set K.on={state};expect disconnected A--B;}}'''
    r=case(body,'test')
    assert r['expectations'][0]['model_result']==expected
    assert all(row['expectations']==[True] for row in r['rows'])


@pytest.mark.parametrize('same,expected',[(True,'NONE'),(False,'DEFINITE')])
def test_source_domain_alias(same,expected):
    r=case(f'port A:L;port B:L;source A as D;source B as {"D" if same else "E"};wire W:A--B;')
    assert r['conflict_status']==expected


def test_unknown_link_enumerated_and_not_physical():
    ir=build('port A:L;port B:N;mock X:A--B "unreadable";case c{expect disconnected A--B;}')
    assert not ir.complete and not ir.gaps
    assert physical_graph(ir).number_of_edges()==0
    r=analyze(ir,'c',include_rows=True)
    assert r['cases'][0]['conflict_status']=='POSSIBLE'
    assert r['cases'][0]['expectations'][0]['model_result']=='UNKNOWN'
    assert r['cases'][0]['unknown_guards']==['?X']
    assert r['status']=='FAIL_MODEL_CHECKS'


def test_unlocalized_mock_never_certifies_scope():
    ir=build('port A:L;port B:L;unused A,B;mock X:"missing sheet";case c{expect disconnected A--B;}')
    r=analyze(ir,'c')
    assert r['cases'][0]['expectations'][0]['model_result']=='PASS'
    assert r['status']=='INCOMPLETE' and not r['declared_scope_complete']


def test_all_state_coverage_not_bypassed_by_safe_named_case():
    ir=build(ATS+'case good {set K1.on=0;set K2.on=1;expect connected B--BUS;}')
    r=analyze(ir)
    assert r['cases'][0]['case']=='__all__' and r['cases'][0]['assignments']==4
    assert r['cases'][0]['conflict_status']=='POSSIBLE'
    assert r['cases'][1]['conflict_status']=='NONE'
    assert r['status']=='FAIL_MODEL_CHECKS'
    assert analyze(ir,'good')['status']=='PASS_SELECTED_CASE'


def test_state_budget_never_passes_silently():
    with pytest.raises(EDLError,match='STATE_LIMIT'):
        analyze(build(ATS),max_unknown=1)


def test_pe_switch_rejected_even_if_open():
    ir=build('''type Dry {pin 1,2:ANY;state on;link 1--2 when on;}
    device K:Dry;port E1:PE;port E2:PE;
    wire A:E1--K.1;wire B:E2--K.2;case c {set K.on=0;}''')
    r=analyze(ir,'c')['cases'][0]
    assert r['conflict_status']=='DEFINITE' and r['conflicts'][0]['code']=='PE_SWITCH'


def test_terminal_bridges_preserve_markings_and_connectivity():
    ir=build('''type T{pin 1a,1b,2a,2b:N bridgeable;link 1a--1b;link 2a--2b;}
    device XT:T;port A:N;port B:N;port C:N;
    wire 1N1:A--XT.1a;wire 2N1:B--XT.2a;bridge J:XT.1b--XT.2b;
    wire N1:XT.2b--C;case c{expect connected A--B;expect connected B--C;}''')
    r=analyze(ir,'c',include_rows=True)
    assert r['status']=='PASS_SELECTED_CASE'
    assert len(r['cases'][0]['rows'][0]['components'])==1
    assert {e.attrs['label'] for e in ir.edges if e.kind==Kind.WIRE}=={'1N1','2N1','N1'}


def test_duplicate_labels_do_not_connect_distinct_wires():
    ir=build('''port A:L;port B:L;port C:L;port D:L;
    wire W1:A--B{label="L1";}wire W2:C--D{label="L1";}
    case c{expect disconnected A--C;}''')
    assert analyze(ir,'c')['status']=='PASS_SELECTED_CASE'
    assert len(physical_graph(ir).edges)==2


def test_parallel_wires_have_distinct_ids_and_cable_membership():
    ir=build('''port A:L;port B:L;
    wire W1:A--B{label="L";}wire W2:A--B{label="L";}
    cable C{core 1:W1;core 2:W2;}''')
    assert physical_graph(ir).number_of_edges('A','B')==2
    assert ir.cables=={'C':{'1':'W1','2':'W2'}}


def test_path_expands_and_keeps_label():
    ir=build('port A:N;port B:N;junction J:N;wire W:A--J--B{label="N1";}')
    assert ir.complete
    assert [e.id for e in ir.edges]==['W#1','W#2']
    assert [e.attrs['label'] for e in ir.edges]==['N1','N1']


def test_attribute_unknown_and_missing_terminal_distinct():
    ir=build('type T{pin 1,2:ANY;}device X:T{article=?;}port A:ANY;wire W:A--X.1;')
    assert {(g['code']) for g in ir.gaps}=={'UNKNOWN_ATTRIBUTE','UNWIRED_ENDPOINT'}
    assert not ir.complete


def test_unused_is_explicit_external_not_internal_disconnect():
    ir=build('type T{pin 1,2:ANY;link 1--2;}device X:T;port A:ANY;wire W:A--X.1;unused X.2;case c{expect connected A--X.2;}')
    assert analyze(ir,'c')['status']=='PASS_SELECTED_CASE'


@pytest.mark.parametrize('body,code', [
    ('port A:L;port A:N;', 'DUPLICATE_OBJECT'),
    ('port A:L;wire W:A--B;', 'UNKNOWN_ENDPOINT'),
    ('port A:L;wire W:A--A;', 'SELF_LINK'),
    ('port A:L;port B:L;wire W:A--B;wire W:A--B;', 'DUPLICATE_LINK_ID'),
    ('port A:L;port B:N;wire W:A--B;unused B;', 'CONNECTED_UNUSED'),
    ('port A:L;port B:L;bridge J:A--B;', 'NOT_BRIDGEABLE'),
    ('port A:L;port B:PE;bond J:A--B;', 'INVALID_BOND'),
    ('port A:N;source A as D;', 'SOURCE_ROLE'),
    ('port A:L;source A as D;source A as E;', 'DUPLICATE_SOURCE'),
    ('port A:L;unused A;mock M:A "?";', 'MOCK_UNUSED'),
    ('port A:L;mock M:"";', 'EMPTY_MOCK_REASON'),
    ('port A:L;port B:L;mock M:"a";mock M:"b";', 'DUPLICATE_MOCK'),
    ('port A:L;port B:L;junction J:L;wire W:A--J--B;cable C{core 1:W;}', 'CORE_REQUIRES_SINGLE_WIRE'),
    ('port A:L;port B:L;wire W:A--B;cable C{core 1:W;core 2:W;}', 'WIRE_ALREADY_IN_CABLE'),
    ('port A:L;port B:L;wire W:A--B;cable C{core 1:W;core 1:W;}', 'DUPLICATE_CORE'),
    ('type T{pin 1:L;pin 1:N;}port A:L;', 'DUPLICATE_PIN'),
    ('type T{pin 1,2:L;link 1--2 when on;}port A:L;', 'UNKNOWN_TYPE_STATE'),
    ('type T{pin 1:L;link 1--2;}port A:L;', 'UNKNOWN_TYPE_PIN'),
    ('type T{pin 1,2:L;link 1--2;link 2--1;}port A:L;', 'DUPLICATE_INTERNAL_LINK'),
    ('port A:bad;', 'ROLE'),
    ('device A:Nonexistent;', 'UNKNOWN_TYPE'),
    ('port A:L;case c{set X.on=1;}', 'UNKNOWN_STATE'),
    (ATS+'case c{set K1.on=1;set K1.on=0;}', 'DUPLICATE_ASSIGNMENT'),
    ('port A:L;case __all__{}', 'RESERVED_CASE'),
    ('port A:L{tag="x";tag="y";}', 'DUPLICATE_ATTRIBUTE'),
    ('port A:L;unused A;unused A;', 'DUPLICATE_UNUSED'),
    ('','EMPTY_PROJECT'),
])
def test_invalid_models(body,code):
    with pytest.raises(EDLError,match=code): build(body)


def test_distinct_faults_each_row_aggregate_definite():
    ir=build('''type S{pin 11,12,14:ANY;state on;link 11--12 when !on;link 11--14 when on;}
    port A:L;port B:N;port C:DC_NEG;device K:S;
    wire W1:A--K.11;wire W2:B--K.12;wire W3:C--K.14;''')
    r=analyze(ir)['cases'][0]
    assert r['conflict_status']=='DEFINITE'
    assert all(c['status']=='POSSIBLE' for c in r['conflicts'])


def test_syntax_error_location_and_version():
    with pytest.raises(EDLError,match='f.edl:2:'):
        parse('edl "0.1";\nport A L;', 'f.edl')
    with pytest.raises(EDLError,match='unsupported EDL version'):
        parse('edl "1.0";')


def test_numeric_and_plus_identifiers_no_spaces_required():
    ir=build('port +1U106:DC_POS;port 3E011:DC_POS;wire 1W:+1U106--3E011;')
    assert ir.complete


# Three independent inputs. 27 ternary combinations, each expanded to Boolean rows.
@pytest.mark.parametrize('a,b,c', list(product('01?',repeat=3)))
def test_three_source_truth_table(a,b,c):
    body=SW+'port BUS:L;'+''.join(f'port S{i}:L;source S{i} as D{i};device K{i}:Switch;wire A{i}:S{i}--K{i}.a;wire B{i}:K{i}.b--BUS;' for i in range(1,4))
    body+='case c{'+''.join(f'set K{i}.on={v};expect connected S{i}--BUS;' for i,v in enumerate((a,b,c),1))+'}'
    r=analyze(build(body),'c',include_rows=True)['cases'][0]
    expected=list(product(*map(possibilities,(a,b,c))))
    assert r['assignments']==len(expected)
    for row in r['rows']:
        bits=tuple(row['states'][f'K{i}.on'] for i in range(1,4))
        assert bits in expected
        assert row['expectations']==list(bits)
        n=sum(bits)
        assert len(row['conflicts'])==n*(n-1)//2
    hits=sum(sum(bits)>=2 for bits in expected)
    assert r['conflict_status']==('NONE' if hits==0 else 'DEFINITE' if hits==len(expected) else 'POSSIBLE')


@pytest.mark.parametrize('body,code', [
    ('type T{}port A:L;', 'EMPTY_TYPE'),
    ('type T{pin 1:L;link 1--1;}port A:L;', 'SELF_LINK'),
    ('type T{pin 1:L;state on;state on;}port A:L;', 'DUPLICATE_STATE'),
    ('type T{pin 1:L;}type T{pin 1:N;}port A:L;', 'DUPLICATE_TYPE'),
    ('junction A:L;unused A;', 'UNUSED_JUNCTION'),
])
def test_extra_structure_errors(body,code):
    with pytest.raises(EDLError,match=code):build(body)


def test_dangling_junction_is_incomplete():
    ir=build('port A:L;junction J:L;wire W:A--J;')
    assert ir.gaps==[{'code':'DANGLING_JUNCTION','endpoint':'J'}]


def test_analysis_invalid_limit_and_case():
    ir=build(ATS)
    with pytest.raises(EDLError,match='STATE_LIMIT'):analyze(ir,max_unknown=17)
    with pytest.raises(EDLError,match='UNKNOWN_CASE'):analyze(ir,'bad')


def test_invalid_string_escape():
    with pytest.raises(EDLError,match='invalid literal'):
        parse(HEADER+r'port A:L {tag="\q";}')
