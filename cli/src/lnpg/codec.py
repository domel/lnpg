import json
import re
from pathlib import Path
from lark import Lark, Transformer
from lark.exceptions import LarkError, VisitError
from .model import Graph, Node, Edge, Ref, quote, canonical_json

def unique(pairs):
    result = {}
    for k,v in pairs:
        if k in result: raise ValueError(f'Duplicate key {k}')
        result[k] = v
    return result

class Decode(Transformer):
    def bare_id(self, x): return str(x[0])
    def quoted_id(self, x): return json.loads(x[0])
    def edge_ref(self, x): return Ref('E',x[0])
    def node_ref(self, x): return Ref('N',x[0])
    def labels(self,x):
        labels = [json.loads(s) for s in x]
        if len(labels) != len(set(labels)): raise ValueError('Duplicate label')
        return set(labels)
    def properties(self,x): return unique(x)
    def pair(self,x): return json.loads(x[0]),x[1]
    def string_value(self,x): return quote(json.loads(x[0]))
    def number_value(self,x): return canonical_json(str(x[0]))
    def true_value(self,x): return 'true'
    def false_value(self,x): return 'false'
    def null_value(self,x): return 'null'
    def array_value(self,x): return '['+','.join(x)+']'
    def object_value(self,x): return '{'+','.join(quote(k)+':'+v for k,v in sorted(unique(x).items()))+'}'
    def unasserted(self,x): return False
    def item(self,x):
        ref, *annotations = x
        return ref, annotations
    def statement(self,x):
        asserted = x[0] is not False
        return asserted, x if asserted else x[1:]
    def start(self,x): return x

_PARSER = Lark(
    Path(__file__).with_name('grammar.lark').read_text(encoding='utf8'),
    parser='lalr', maybe_placeholders=False, transformer=Decode(),
)

def parse(text: str) -> Graph:
    try: statements = _PARSER.parse(text)
    except VisitError as e: raise ValueError(str(e.orig_exc)) from e
    except LarkError as e: raise ValueError(str(e)) from e
    g = Graph()
    for asserted, parts in statements:
        if len(parts)==1:
            r, annotations = parts[0]
            if not asserted or r.kind!='N': raise ValueError('Invalid node declaration')
            if r.id in g.nodes: raise ValueError(f'Duplicate node declaration: {r.id}')
            l, p = _annotations(annotations)
            g.nodes[r.id]=Node(l,p)
        else:
            (s, source_annotations), (r, annotations), (t, target_annotations) = parts
            if r.kind!='N' or source_annotations or target_annotations:
                raise ValueError('Use bare endpoints and an edge ID in the middle')
            if r.id in g.edges: raise ValueError(f'Duplicate edge declaration: {r.id}')
            l, p = _annotations(annotations)
            g.edges[r.id]=Edge(s,t,l,p,asserted)
    # Node endpoints may be implicit; edge endpoints must resolve to explicit edges.
    for e in g.edges.values():
        for r in (e.source,e.target):
            if r.kind=='N': g.nodes.setdefault(r.id,Node())
    return g.validate()

def _annotations(parts):
    labels = next((part for part in parts if isinstance(part, set)), set())
    props = next((part for part in parts if isinstance(part, dict)), {})
    return labels, props

def identifier(i):
    return i if re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.:-]*', i) else quote(i)

def metadata(x):
    return (' {'+','.join(map(quote,sorted(x.labels)))+'}' if x.labels else '') + (' ['+','.join(quote(k)+':'+v for k,v in sorted(x.props.items()))+']' if x.props else '')

def endpoint(r): return '('+('&' if r.kind=='E' else '')+identifier(r.id)+')'

def serialize(g: Graph) -> str:
    g.validate()
    lines = ['('+identifier(i)+metadata(n)+')' for i,n in sorted(g.nodes.items())]
    # Forward references are legal; sorted IDs give deterministic text.
    lines += [('' if e.asserted else '~')+endpoint(e.source)+'-('+identifier(i)+metadata(e)+')->'+endpoint(e.target) for i,e in sorted(g.edges.items())]
    return '\n'.join(lines)+ ('\n' if lines else '')
