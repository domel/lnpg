"""Read and write the directed Core data profile of YARS-PG."""

import json
import re
from pathlib import Path

from lark import Lark, Transformer
from lark.exceptions import LarkError

from .codec import unique
from .model import Edge, Graph, Node, Ref

# The Core grammar uses the same braces for sets and multisets.
_COLLECTION = '$yarspg:collection'
_STRUCT = '$yarspg:struct'
_RESERVED_IDS = set(
    'bool string bytes integer uinteger decimal float datetime localdatetime '
    'date time localtime duration multiset set list dlist struct default min max unique null optional'.split()
)
_ID = re.compile(r'[A-Za-z_][A-Za-z_0-9]*')
_UNESCAPE = dict(zip('tbnrf"\'\\', '\t\b\n\r\f"\'\\'))
_ESCAPE = str.maketrans({value: '\\' + key for key, value in _UNESCAPE.items() if key != "'"})


def _identifier(value):
    if not _ID.fullmatch(value) or value == 'S' or value.lower() in _RESERVED_IDS:
        raise ValueError(f'Invalid YARS-PG identifier: {value!r}')
    return value


class DecodePG(Transformer):
    def start(self, parts):
        return parts

    def id(self, parts):
        return _identifier(str(parts[0]))

    def string(self, parts):
        return re.sub(r'\\(.)', lambda match: _UNESCAPE[match[1]], parts[0][1:-1])

    def labels(self, parts):
        if len(parts) != len(set(parts)):
            raise ValueError('Duplicate label')
        return set(parts)

    def pair(self, parts):
        return tuple(parts)

    def primitive(self, parts):
        return parts[0]

    def list_value(self, parts):
        return parts

    def collection(self, parts):
        return {_COLLECTION: sorted(parts, key=_property_value)}

    def struct(self, parts):
        value = unique(parts)
        if set(value) in ({_COLLECTION}, {_STRUCT}):
            return {_STRUCT: value}
        return value

    def properties(self, parts):
        return {key: _property_value(value) for key, value in unique(parts).items()}

    def edge_body(self, parts):
        edge_id = parts[0] if parts and isinstance(parts[0], str) else None
        return edge_id, self._metadata(parts)

    def node(self, parts):
        return parts[0], self._metadata(parts[1:])

    def edge(self, parts):
        source, (edge_id, metadata), target = parts
        return edge_id, Edge(Ref('N', source), Ref('N', target), **vars(metadata))

    @staticmethod
    def _metadata(parts):
        return Node(
            next((x for x in parts if isinstance(x, set)), set()),
            next((x for x in parts if isinstance(x, dict)), {}),
        )


def _property_value(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(',', ':'))


_PARSER = Lark(
    Path(__file__).with_name('yarspg.lark').read_text(encoding='utf8'),
    parser='lalr', maybe_placeholders=False, transformer=DecodePG(),
)


def parse_yarspg(text):
    try:
        statements = _PARSER.parse(text)
    except LarkError as error:
        raise ValueError(f'Expected directed YARS-PG Core data: {error}') from error

    graph = Graph()
    reserved_edges = {key for key, value in statements if isinstance(value, Edge) and key is not None}
    next_edge = 1
    for key, element in statements:
        if isinstance(element, Node):
            if key in graph.nodes:
                raise ValueError(f'Duplicate YARS-PG node ID: {key}')
            graph.nodes[key] = element
        else:
            if key is None:
                while f'e{next_edge}' in reserved_edges:
                    next_edge += 1
                key = f'e{next_edge}'
                next_edge += 1
            if key in graph.edges:
                raise ValueError(f'Duplicate YARS-PG edge ID: {key}')
            graph.edges[key] = element

    for edge in graph.edges.values():
        graph.nodes.setdefault(edge.source.id, Node())
        graph.nodes.setdefault(edge.target.id, Node())
    return graph.validate()


def _string(value):
    return '"' + value.translate(_ESCAPE) + '"'


def _pairs(values):
    return ', '.join(f'{_string(key)}: {_value(val)}' for key, val in sorted(values.items()))


def _value(value):
    if isinstance(value, str):
        return _string(value)
    if isinstance(value, list) and value:
        return '[' + ', '.join(map(_value, value)) + ']'
    if isinstance(value, dict) and value:
        if set(value) == {_COLLECTION}:
            members = value[_COLLECTION]
            if not isinstance(members, list) or not members or members != sorted(members, key=_property_value):
                raise ValueError('Invalid YARS-PG collection encoding')
            return '{' + ', '.join(map(_value, members)) + '}'
        if set(value) == {_STRUCT}:
            value = value[_STRUCT]
            if not isinstance(value, dict) or set(value) not in ({_COLLECTION}, {_STRUCT}):
                raise ValueError('Invalid escaped YARS-PG struct')
        return '{' + _pairs(value) + '}'
    raise ValueError('YARS-PG Core requires quoted primitives and nonempty complex values')


def _element(key, element):
    labels = ' {' + ', '.join(map(_string, sorted(element.labels))) + '}' if element.labels else ''
    props = ' [' + _pairs({k: json.loads(v) for k, v in element.props.items()}) + ']' if element.props else ''
    return '(' + _identifier(key) + labels + props + ')'


def serialize_yarspg(graph):
    graph.validate()
    lines = [_element(key, node) for key, node in sorted(graph.nodes.items())]
    for key, edge in sorted(graph.edges.items()):
        if not edge.asserted or edge.source.kind != 'N' or edge.target.kind != 'N':
            raise ValueError('YARS-PG Core export requires asserted edges between vertices')
        lines.append(f'({_identifier(edge.source.id)})-{_element(key, edge)}->({_identifier(edge.target.id)})')
    return ''.join(line + '\n' for line in lines)
