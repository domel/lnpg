from dataclasses import dataclass, field
from collections import deque, Counter
import json
import re
from decimal import Decimal

_SURROGATE = re.compile(r'[\ud800-\udfff]')


def _check_unicode(value: str) -> None:
    if not value.isascii() and _SURROGATE.search(value):
        raise ValueError('Unpaired Unicode surrogate')


class _IntegerToken(str):
    """Keep a decimal integer as a JSON token without constructing a Python int."""


# Property values are canonical JSON tokens stored as text, never IEEE floats.
def quote(s: str) -> str:
    _check_unicode(s)
    return json.dumps(s, ensure_ascii=True)

def canonical_json(text: str) -> str:
    def unique(pairs):
        result = {}
        for k, v in pairs:
            if k in result:
                raise ValueError(f"Duplicate JSON key: {k}")
            result[k] = v
        return result
    def bad(s):
        raise ValueError(f"Non-JSON number: {s}")
    def emit(x):
        if isinstance(x, _IntegerToken):
            return '0' if x == '-0' else x
        if isinstance(x, str):
            return quote(x)
        if isinstance(x, Decimal):
            # Preserve arbitrary precision, including integer/decimal distinction.
            s = str(x).lower()
            return s if '.' in s or 'e' in s else s + '.0'
        if isinstance(x, dict):
            return '{' + ','.join(quote(k)+':'+emit(v) for k,v in sorted(x.items()))+'}'
        if isinstance(x, list):
            return '['+','.join(map(emit,x))+']'
        return json.dumps(x, ensure_ascii=True, allow_nan=False)
    return emit(json.loads(text, parse_int=_IntegerToken, parse_float=Decimal,
                           object_pairs_hook=unique, parse_constant=bad))

@dataclass(frozen=True, order=True)
class Ref:
    kind: str
    id: str

@dataclass
class Node:
    labels: set[str] = field(default_factory=set)
    props: dict[str, str] = field(default_factory=dict)

@dataclass
class Edge:
    source: Ref
    target: Ref
    labels: set[str] = field(default_factory=set)
    props: dict[str, str] = field(default_factory=dict)
    asserted: bool = True

@dataclass
class Graph:
    nodes: dict[str, Node] = field(default_factory=dict)
    edges: dict[str, Edge] = field(default_factory=dict)

    def depths(self) -> dict[str, int]:
        """Kahn's algorithm; dependency graph, not ordinary graph cycles."""
        deps = {i: set() for i in self.edges}
        parents = {i: [] for i in self.edges}
        for i, e in self.edges.items():
            for ref in (e.source, e.target):
                if ref.kind not in ('N','E') or ref.id not in (self.nodes if ref.kind == 'N' else self.edges):
                    raise ValueError(f"Dangling endpoint {ref} in {i}")
                if ref.kind == 'E':
                    deps[i].add(ref.id)
            for d in deps[i]:
                parents[d].append(i)
        pending = {i:len(ds) for i,ds in deps.items()}
        q = deque(i for i,n in pending.items() if n == 0)
        depth = {i:0 for i in self.edges}
        visited = 0
        while q:
            i = q.popleft(); visited += 1
            for p in parents[i]:
                depth[p] = max(depth[p], depth[i]+1)
                pending[p] -= 1
                if pending[p] == 0: q.append(p)
        if visited != len(self.edges):
            raise ValueError('Cyclic edge nesting')
        return depth

    def validate(self):
        for mapping in (self.nodes, self.edges):
            for i, element in mapping.items():
                if not isinstance(i,str) or not i: raise ValueError('Empty or invalid ID')
                _check_unicode(i)
                for label in element.labels:
                    if not isinstance(label, str):
                        raise ValueError('Invalid label')
                    _check_unicode(label)
                for k,v in element.props.items():
                    if not isinstance(k,str) or canonical_json(v) != v:
                        raise ValueError(f'Invalid or noncanonical property {k!r}')
                    _check_unicode(k)
        for e in self.edges.values():
            if type(e.asserted) is not bool: raise ValueError('Invalid assertion flag')
        self.depths()
        return self

    def stats(self):
        d = self.depths()
        kinds = Counter(e.source.kind+e.target.kind for e in self.edges.values())
        return dict(nodes=len(self.nodes), edges=len(self.edges), asserted=sum(e.asserted for e in self.edges.values()),
                    unasserted=sum(not e.asserted for e in self.edges.values()), max_depth=max(d.values(), default=0),
                    **{k:kinds[k] for k in ('NN','NE','EN','EE')})
