import argparse, json, sys
from pathlib import Path
from .codec import parse, serialize
from .generator import generate
from .storage import write_db,read_db,connect
from .turtle import read_turtle, serialize_turtle
from .yarspg import parse_yarspg, serialize_yarspg

def read(p): return Path(p).read_text(encoding='utf8')
def write(p,s): Path(p).write_text(s,encoding='utf8')

def read_graph(path):
    extension = Path(path).suffix.lower()
    if extension == '.ttl':
        return read_turtle(path)
    if extension == '.yarspg':
        return parse_yarspg(read(path))
    return parse(read(path))

def write_graph(path, graph):
    extension = Path(path).suffix.lower()
    serializers = {'.ttl': serialize_turtle, '.yarspg': serialize_yarspg}
    write(path, serializers.get(extension, serialize)(graph))

def check_output_path(input_path, output_path):
    """Refuse replacing an input file, including through a link."""
    source = Path(input_path)
    target = Path(output_path)
    if source.resolve() == target.resolve() or (target.exists() and source.exists() and source.samefile(target)):
        raise ValueError(f'Output would overwrite the input file: {output_path}')

def main(argv=None):
    p=argparse.ArgumentParser(prog='lnpg'); sub=p.add_subparsers(dest='cmd',required=True)
    for cmd in ('import','export','validate','stats','roundtrip','rdf-import','rdf-export','query'):
        a=sub.add_parser(cmd); a.add_argument('input')
        if cmd in ('import','roundtrip'): a.add_argument('--database',required=True)
        if cmd in ('export','rdf-import','rdf-export'): a.add_argument('--output',required=True)
        if cmd=='query': a.add_argument('--file',required=True)
    a=sub.add_parser('generate'); a.add_argument('--nodes',type=int,required=True); a.add_argument('--edges',type=int,required=True)
    a.add_argument('--depth',type=int,default=5); a.add_argument('--nested-ratio',type=float,default=.3); a.add_argument('--unasserted-ratio',type=float,default=.2)
    a.add_argument('--seed',type=int,default=42); a.add_argument('--profile',choices=['lnpg','lpg'],default='lnpg'); a.add_argument('--output',required=True)
    args=p.parse_args(argv)
    try:
        c=args.cmd
        if c in ('export', 'rdf-import', 'rdf-export'):
            check_output_path(args.input, args.output)
        if c=='import': write_db(read_graph(args.input),args.database)
        elif c=='export': write_graph(args.output,read_db(args.input))
        elif c=='validate': print(json.dumps(read_graph(args.input).stats(),indent=2))
        elif c=='stats': print(json.dumps(read_db(args.input).stats(),indent=2))
        elif c=='roundtrip':
            g=read_graph(args.input); write_db(g,args.database); actual=parse(serialize(read_db(args.database)))
            if actual!=g: raise ValueError('Round-trip mismatch')
            print('Round-trip OK')
        elif c=='rdf-import': write(args.output,serialize(read_turtle(args.input)))
        elif c=='rdf-export': write(args.output,serialize_turtle(parse(read(args.input))))
        elif c=='generate':
            g=generate(args.nodes,args.edges,args.depth,args.nested_ratio,args.unasserted_ratio,args.seed,args.profile)
            write(args.output,serialize(g)); print(json.dumps(g.stats(),indent=2))
        elif c=='query':
            con=connect(args.input,read_only=True)
            try:
                cur=con.execute(read(args.file)); print(json.dumps({'columns':[x[0] for x in cur.description],'rows':cur.fetchall()},default=str,ensure_ascii=True))
            finally: con.close()
    except Exception as e:
        print(f'lnpg: {e}',file=sys.stderr); return 1
    return 0
if __name__=='__main__': raise SystemExit(main())
