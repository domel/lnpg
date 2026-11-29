"""Map RDF 1.2 abstract syntax to and from LNPG.
Atomic terms: {'iri': ...}, {'blank': ...}, or {'lexical': ..., 'datatype': ...,
'language': ...?, 'direction': ...?}. Triple terms: {'triple': [s,p,o]}.
Predicate is an IRI string. Inputs must be valid RDF terms; lexical/datatype
semantics and full IRI/BCP47 validation are intentionally outside this POC.
"""
import json
from .model import Graph, Node, Edge, Ref, quote
RDF='http://www.w3.org/1999/02/22-rdf-syntax-ns#'
XSD='http://www.w3.org/2001/XMLSchema#'

def atom(x, subject=False):
    if not isinstance(x,dict): raise ValueError('Expected RDF term object')
    if set(x)=={'iri'} or set(x)=={'blank'}:
        if not isinstance(next(iter(x.values())),str) or not next(iter(x.values())): raise ValueError('Invalid IRI or blank node')
        return x
    if not subject and {'lexical','datatype'} <= set(x) <= {'lexical','datatype','language','direction'} and all(isinstance(v,str) for v in x.values()):
        if not x['datatype']: raise ValueError('Missing datatype IRI')
        x=dict(x)
        if 'language' in x:
            x['language']=x['language'].lower()
            if not x['language']: raise ValueError('Empty language')
            expected=RDF+('dirLangString' if 'direction' in x else 'langString')
            if x['datatype'] != expected: raise ValueError('Wrong language datatype')
        elif 'direction' in x or x['datatype'] in (RDF+'langString',RDF+'dirLangString'):
            raise ValueError('Language required')
        if 'direction' in x and x['direction'] not in ('ltr','rtl'): raise ValueError('Invalid direction')
        return x
    raise ValueError('Invalid RDF atomic term or subject')

def triple_chain(triple):
    """Yield a triple followed by the triples nested in its object position."""
    seen = set()
    while True:
        if not isinstance(triple, list) or len(triple) != 3 or not isinstance(triple[1], str) or not triple[1]:
            raise ValueError('Invalid RDF triple')
        if id(triple) in seen:
            raise ValueError('Cyclic RDF triple term')
        seen.add(id(triple))
        yield triple
        obj = triple[2]
        if not isinstance(obj, dict) or set(obj) != {'triple'}:
            return
        triple = obj['triple']


def _json_key(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(',', ':'))


def key(value):
    """Compare RDF terms by their components, with blank-node labels fixed."""
    if not (isinstance(value, list) and len(value) == 3 and isinstance(value[1], str)):
        return _json_key(value)

    # Emit the same sorted JSON as _json_key without recursing through triple terms.
    parts = []
    depth = 0
    for subject, predicate, obj in triple_chain(value):
        if depth:
            parts.append('{"triple":')
        parts.extend(('[', _json_key(subject), ',', _json_key(predicate), ','))
        depth += 1
    parts.extend((_json_key(obj), ']}' * (depth - 1), ']'))
    return ''.join(parts)

def encode(triples):
    g=Graph(); nodes={}; edges={}
    def node(x,subject=False):
        x=atom(x,subject); k=key(x)
        if k not in nodes:
            i='n'+str(len(nodes)+1); nodes[k]=i
            label='IRI' if 'iri' in x else 'BlankNode' if 'blank' in x else 'Literal'
            g.nodes[i]=Node({label},{k:quote(v) for k,v in x.items()})
        return Ref('N',nodes[k])
    def triple(t):
        frames = []
        for subject, predicate, obj in triple_chain(t):
            frames.append((node(subject, True), predicate))
        target = node(obj)
        for source, predicate in reversed(frames):
            signature = (source, predicate, target)
            if signature not in edges:
                edge_id = f'e{len(edges) + 1}'
                edges[signature] = edge_id
                g.edges[edge_id] = Edge(source, target, {predicate}, asserted=False)
            target = Ref('E', edges[signature])
        return target
    if not isinstance(triples,list): raise ValueError('Expected array of asserted triples')
    for t in triples: g.edges[triple(t).id].asserted=True
    return g.validate()

def decode(g):
    """Strict RDF profile, rejects any information that would be discarded."""
    g.validate()
    depths=g.depths(); atoms={}; seen=set()
    for i,n in g.nodes.items():
        raw={k:json.loads(v) for k,v in n.props.items()}
        x=atom(raw)
        expected={'IRI'} if 'iri' in x else {'BlankNode'} if 'blank' in x else {'Literal'}
        k=key(x)
        if n.labels!=expected or x!=raw or k in seen: raise ValueError('Not a canonical RDF-profile node')
        seen.add(k); atoms[i]=x
    terms={}; signatures=set(); used_nodes=set(); used_edges=set()
    for i in sorted(g.edges,key=depths.get):
        e=g.edges[i]
        if e.source.kind!='N' or len(e.labels)!=1 or e.props: raise ValueError('Not an RDF-profile edge')
        s=atom(atoms[e.source.id],True); p=next(iter(e.labels))
        if not p: raise ValueError('Empty predicate')
        used_nodes.add(e.source.id)
        if e.target.kind=='N':
            o=atoms[e.target.id]; used_nodes.add(e.target.id)
        else:
            o={'triple':terms[e.target.id]}; used_edges.add(e.target.id)
        signature=(e.source,p,e.target)
        if signature in signatures: raise ValueError('Duplicate RDF triple identity')
        signatures.add(signature); terms[i]=[s,p,o]
    if used_nodes!=set(g.nodes) or any(not e.asserted and i not in used_edges for i,e in g.edges.items()):
        raise ValueError('Unreachable RDF-profile elements')
    return [terms[i] for i in sorted(g.edges) if g.edges[i].asserted]
