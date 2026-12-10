from copy import deepcopy
from itertools import product
import pytest
from edl.parser import parse, EDLError
from edl.compiler import compile_documents
from edl.openecraft import UPSTREAM, preview, verify


def fixture(body=None):
    body = body or 'port A:L;port B:L;wire W:A--B;'
    ir = compile_documents(parse('edl "0.1";'+body))
    bindings = {name: {"page": "1", "symbol": i, "pin": 0, "key": "fixture", "tag": "", "designation": "1"}
                for i, name in enumerate(sorted(ir.nodes), 1)}
    snapshot = {"upstream": UPSTREAM, "pages": [{"full_name": "1", "kind": "schematic", "locked": False,
        "symbols": [{"id": b["symbol"], "symbol": "fixture", "tag": "", "pins": [{"pin": "1"}]} for b in bindings.values()]}],
        "bindings": bindings, "connections": [], "bridge_terminals": False,
        "nets": {"pins": [{"symbol": b["symbol"], "pin": 0, "net": b["symbol"]} for b in bindings.values()]}}
    return ir, snapshot


def connection(a=1,b=2):
    return {"from": {"symbol": a, "pin": 0}, "to": {"symbol": b, "pin": 0}}


@pytest.mark.parametrize('physical,net_join,external', product((False,True),repeat=3))
def test_readback_truth_table(physical,net_join,external):
    ir,s = fixture()
    if physical: s['connections'].append(connection())
    if net_join: s['nets']['pins'][1]['net'] = 1
    if external: s['connections'].append(connection(1,99))
    assert (verify(ir,s)['status']=='MATCH_DECLARED_WIRES') == (physical and net_join and not external)


@pytest.mark.parametrize('physical,net_join', product((False,True),repeat=2))
def test_unintended_merge_truth_table(physical,net_join):
    ir,s=fixture('port A:L;port B:L;port C:L;port D:L;wire W:A--B;wire V:C--D;')
    s['connections']=[connection(1,2),connection(3,4)]
    s['nets']['pins'][1]['net']=1
    s['nets']['pins'][3]['net']=3
    if physical:s['connections'].append(connection(2,3))
    if net_join:
        s['nets']['pins'][2]['net']=1;s['nets']['pins'][3]['net']=1
    assert (verify(ir,s)['status']=='MATCH_DECLARED_WIRES') == (not physical and not net_join)


def test_preview_uses_id_not_tag_and_is_nonmutating():
    ir,s=fixture();before=deepcopy(s)
    result=preview(ir,s)
    assert s==before and result['execute_automatically'] is False
    assert result['commands']==[{'wire':'W','tool':'route','arguments':{'page':'1','from':'#1:1','to':'#2:1','junction_policy':'explicit'},'edl_attributes':{'label':'W'}}]


@pytest.mark.parametrize('field,value,code', [('designation','2','PIN_DESIGNATION_MISMATCH'),('key','wrong','SYMBOL_IDENTITY_MISMATCH'),('pin',1,'PIN_INDEX'),('symbol',99,'UNKNOWN_SYMBOL'),('page','2','PAGE_MISMATCH'),('symbol',2,'ALIASED_ENDPOINT')])
def test_binding_fails_closed(field,value,code):
    ir,s=fixture();s['bindings']['A'][field]=value
    with pytest.raises(EDLError,match=code):preview(ir,s)


def test_missing_mapping_and_mock():
    ir,s=fixture();del s['bindings']['A']
    with pytest.raises(EDLError,match='BINDING_COVERAGE'):preview(ir,s)
    ir,s=fixture('port A:L;mock M:A "unknown";')
    with pytest.raises(EDLError,match='INCOMPLETE_EDL'):preview(ir,s)


def test_existing_wire_and_locked_page():
    ir,s=fixture();s['connections']=[connection()]
    with pytest.raises(EDLError,match='PREEXISTING_CONNECTION'):preview(ir,s)
    s['connections']=[];s['pages'][0]['locked']=True
    with pytest.raises(EDLError,match='LOCKED_PAGE'):preview(ir,s)


def test_parallel_wire_count_and_preview_refusal():
    ir,s=fixture('port A:L;port B:L;wire W:A--B;wire V:A--B;')
    with pytest.raises(EDLError,match='PARALLEL_WIRE_UNSUPPORTED'):preview(ir,s)
    s['connections']=[connection()];s['nets']['pins'][1]['net']=1
    assert verify(ir,s)['missing'][0]['count']==1
    s['connections'].append(connection(2,1))
    assert verify(ir,s)['status']=='MATCH_DECLARED_WIRES'


def test_native_hidden_external_net_member():
    ir,s=fixture();s['connections']=[connection()];s['nets']['pins'][1]['net']=1
    s['nets']['pins'].append({'symbol':99,'pin':0,'net':1})
    assert verify(ir,s)['external_net_members']==[(99,0)]


def test_netlist_mode_missing_native_pin_and_version():
    ir,s=fixture();s['bridge_terminals']=True
    with pytest.raises(EDLError,match='NETLIST_MODE'):verify(ir,s)
    s['bridge_terminals']=False;s['nets']['pins'].pop()
    with pytest.raises(EDLError,match='MISSING_NATIVE_NET_ENDPOINT'):verify(ir,s)
    s['upstream']='other'
    with pytest.raises(EDLError,match='UPSTREAM_CONTRACT_MISMATCH'):preview(ir,s)


def test_cross_page_route_refused():
    ir,s=fixture();second=s['pages'][0]['symbols'].pop()
    s['pages'].append({'full_name':'2','kind':'schematic','locked':False,'symbols':[second]})
    s['bindings']['B']['page']='2'
    with pytest.raises(EDLError,match='CROSS_PAGE_ROUTE_UNSUPPORTED'):preview(ir,s)


@pytest.mark.parametrize('joined,outside', product((False,True),repeat=2))
def test_preview_requires_isolated_netlist(joined,outside):
    ir,s=fixture()
    if joined: s['nets']['pins'][1]['net']=1
    if outside:s['nets']['pins'].append({'symbol':99,'pin':0,'net':1})
    if joined or outside:
        with pytest.raises(EDLError,match='PREEXISTING_NET'):preview(ir,s)
    else:
        assert preview(ir,s)['status']=='PREVIEW_ONLY'


def test_same_symbol_duplicate_designation_refused():
    ir,s=fixture();s['pages'][0]['symbols'][0]['pins'].append({'pin':'1'})
    with pytest.raises(EDLError,match='AMBIGUOUS_PIN'):preview(ir,s)


def test_multiple_device_functions_need_one_tag():
    ir,s=fixture('type K{pin a,b:L;}device D:K;port A:L;port B:L;wire W:A--D.a;wire V:B--D.b;')
    for i,tag in enumerate(('-D','-D'),3):
        s['pages'][0]['symbols'][i-1]['tag']=tag
    for name in ('D.a','D.b'):s['bindings'][name]['tag']='-D'
    assert preview(ir,s)['status']=='PREVIEW_ONLY'
    s['bindings']['D.b']['tag']='-E';s['pages'][0]['symbols'][3]['tag']='-E'
    with pytest.raises(EDLError,match='SPLIT_DEVICE_IDENTITY'):preview(ir,s)
