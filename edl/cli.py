from pathlib import Path
import argparse
import json
import sys
from .parser import parse, EDLError
from .compiler import compile_documents
from .analyzer import analyze


def main(argv=None):
    p=argparse.ArgumentParser(prog='edl',description='EDL 0.1: parse and analyze conductive topology')
    p.add_argument('command', choices=['compile','check','truth'])
    p.add_argument('file',type=Path)
    p.add_argument('--library',type=Path,action='append',default=[])
    p.add_argument('--case')
    p.add_argument('--max-unknown',type=int,default=12)
    p.add_argument('-o','--output',type=Path)
    args=p.parse_args(argv)
    try:
        load=lambda path: parse(path.read_text(encoding='utf-8'),str(path))
        ir=compile_documents(load(args.file),*(load(f) for f in args.library))
        if args.command=='compile':
            if args.case is not None: raise EDLError('--case requires check or truth')
            data=ir.to_dict(); code=0 if ir.complete else 1
        else:
            data=analyze(ir,args.case,max_unknown=args.max_unknown,include_rows=args.command=='truth')
            code=0 if data['status'] in ('PASS_DECLARED_MODEL','PASS_SELECTED_CASE') else 1
        output=json.dumps(data,ensure_ascii=False,indent=2)+'\n'
        if args.output: args.output.write_text(output,encoding='utf-8')
        else: sys.stdout.write(output)
        return code
    except (EDLError,OSError) as exc:
        print(str(exc),file=sys.stderr);return 2
