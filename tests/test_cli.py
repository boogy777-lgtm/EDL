import json
from pathlib import Path
from edl.cli import main
from edl.parser import parse, EDLError
from edl.compiler import compile_documents
import pytest

ROOT=Path(__file__).resolve().parents[1]
CAT=ROOT/'examples/catalog.edl'
ATS=ROOT/'examples/ats.edl'
MNS=ROOT/'examples/mns_fragment.edl'


def test_cli_export_ir(tmp_path):
    out=tmp_path/'out.json'
    assert main(['compile',str(ATS),'--library',str(CAT),'-o',str(out)])==0
    d=json.loads(out.read_text());assert d['schema']=='edl.ir/0.1'
    assert len(d['devices'])==2 and len(d['edges'])==6


def test_cli_ats_fault_detected(tmp_path):
    out=tmp_path/'out.json'
    assert main(['truth',str(ATS),'--library',str(CAT),'-o',str(out)])==1
    d=json.loads(out.read_text())
    assert d['status']=='FAIL_MODEL_CHECKS'
    assert next(c for c in d['cases'] if c['case']=='fault')['conflict_status']=='DEFINITE'


def test_cli_safe_case_not_global_pass(tmp_path):
    out=tmp_path/'out.json'
    assert main(['check',str(ATS),'--library',str(CAT),'--case','ups','-o',str(out)])==0
    d=json.loads(out.read_text());assert d['status']=='PASS_SELECTED_CASE'
    assert d['state_coverage']=='selected_case'


def test_cli_fragment_is_incomplete(tmp_path):
    out=tmp_path/'out.json'
    assert main(['check',str(MNS),'--library',str(CAT),'-o',str(out)])==1
    d=json.loads(out.read_text())
    assert d['status']=='INCOMPLETE'
    assert len(d['mocks'])==16 and len(d['gaps'])==3


def test_cli_bad_input(capsys,tmp_path):
    f=tmp_path/'bad.edl';f.write_text('broken')
    assert main(['compile',str(f)])==2
    assert 'SYNTAX' in capsys.readouterr().err


def test_library_must_not_instantiate_objects():
    with pytest.raises(EDLError,match='LIBRARY_DECLARATION'):
        compile_documents(parse('edl "0.1"; port A:L;'),parse('edl "0.1"; port B:L;'))


def test_cli_stdout_and_compile_case_rejected(capsys):
    assert main(['compile',str(ATS),'--library',str(CAT)])==0
    assert json.loads(capsys.readouterr().out)['schema']=='edl.ir/0.1'
    assert main(['compile',str(ATS),'--library',str(CAT),'--case','ups'])==2
    assert '--case requires check or truth' in capsys.readouterr().err


def test_entrypoint(monkeypatch,capsys):
    import runpy,sys
    monkeypatch.setattr(sys,'argv',['edl','check',str(ATS),'--library',str(CAT),'--case','ups'])
    with pytest.raises(SystemExit) as exc:runpy.run_module('edl',run_name='__main__')
    assert exc.value.code==0
    assert json.loads(capsys.readouterr().out)['status']=='PASS_SELECTED_CASE'
